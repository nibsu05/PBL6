"""Run one authenticated local data update and save its progress for the dashboard."""

from datetime import datetime, time, timedelta, timezone
import logging
from pathlib import Path
from tempfile import mkdtemp
from threading import Lock, Thread
from time import sleep

from demo.station_map_live import VIETNAM, read_optional, timestamp
from demo.station_map_nowcast import ISSUE_DELAY
from demo.station_map_rain_history import COLUMNS, UPDATED_OBSERVATIONS


STEPS = ("rain", "daily", "export", "hourly")
MESSAGES = {
    "vrain_session": "Phiên Vrain hết hạn. Đăng nhập lại Vrain trên máy dự báo.",
    "vrain_unavailable": "Chưa truy cập được Vrain. Kiểm tra mạng và phiên đăng nhập.",
    "vrain_18h_pending": "Vrain chưa trả số mưa đến 18h.",
    "gfs_unavailable": "Chưa lấy được chu kỳ GFS cần cho lượt phát.",
    "incomplete_24h_history": "Không có trạm nào đủ 24 giờ mưa liên tiếp.",
    "outside_hourly_window": "Đã hết khung giờ ghi dự báo.",
    "outside_forecast_window": "Ngoài khung thu cho lượt 19h.",
    "job_lock_or_storage_error": "Tác vụ khác đang chạy hoặc chưa ghi được nhật ký.",
    "issue_record_error": "Lỗi khi ghi lượt phát. Kiểm tra mô hình và nhật ký.",
}


def utcnow():
    return datetime.now(timezone.utc)


def refresh_observations(hourly):
    import pandas as pd

    from scripts.run_station_nowcast_hourly import Observations, hour_at, report_day
    from src.gfs_window import save_parquet, sha, write_json
    from src.vrain_download import process_lock

    now = utcnow()
    cutoff = hour_at(now)
    first = datetime.combine(now.astimezone(VIETNAM).date() - timedelta(days=8), time(20), VIETNAM)
    clocks = pd.date_range(first.astimezone(timezone.utc), cutoff, freq="h", tz="UTC")
    root = hourly / "observations"
    root.mkdir(parents=True, exist_ok=True)
    with process_lock(root / "refresh.lock"):
        folder = Path(mkdtemp(dir=root, prefix=now.strftime("%Y%m%dT%H%M%SZ_")))
        source = Observations(folder)
        try:
            matrix, records = source.matrix(clocks)
        finally:
            source.close()
        values = matrix.stack().dropna().rename("rain_mm").reset_index()
        values.columns = ["period_end_utc", "station_id", "rain_mm"]
        if values.empty:
            raise ValueError("No completed Vrain hours")
        latest = values.period_end_utc.max()
        expected = len(matrix.columns)
        stations = int(values.period_end_utc.eq(latest).sum())
        missing_hours = int(matrix.isna().all(axis=1).sum())
        archive = folder / UPDATED_OBSERVATIONS
        save_parquet(values[COLUMNS], archive)
        write_json(folder / "retrieval.json", dict(
            source="Vrain modern", refreshed_utc=utcnow().isoformat(), latest_observed_utc=latest.isoformat(),
            latest_station_count=stations, expected_stations=expected, total_station_hours=len(values),
            expected_reporting_days=len({report_day(tick) for tick in clocks}), missing_hours=missing_hours,
            sha256=sha(archive), sources=records,
        ))
        save_parquet(values[COLUMNS], hourly / UPDATED_OBSERVATIONS)
    count = f"{len(values):,}".replace(",", ".")
    detail = (f"Số đo mới nhất {latest.tz_convert(VIETNAM):%H:%M %d/%m}, {stations}/{expected} trạm. "
              f"Đã lưu {count} số đo theo giờ.")
    if missing_hours:
        detail += f" Có {missing_hours} giờ chưa có số ở bất kỳ trạm nào."
    return ("warning" if latest < cutoff or missing_hours else "done"), detail


def daily_forecast(state):
    from scripts.run_station_map_daily import LAST_ATTEMPT, START, run

    now = utcnow()
    local = now.astimezone(VIETNAM)
    if not START <= local.time() < LAST_ATTEMPT:
        return "skipped", "Chỉ thu đầu vào 18:40–18:56 để phát lúc 19:00. Giữ lượt đã lưu."
    return forecast_result(run(state / "daily", "forecast", now))


def forecast_result(result):
    status = result["status"]
    if status == "recorded":
        stations, expected = result.get("stations"), result.get("stations_expected")
        at = timestamp(result["issue_utc"]).astimezone(VIETNAM).strftime("%H:%M %d/%m")
        detail = f"Đã ghi lượt {at} cho {stations}/{expected} trạm."
        m5 = result.get("m5_vrain", {})
        if m5.get("status") == "recorded":
            detail += f" M5-Vrain có {m5['stations']}/56 trạm ở Giờ 1, 3 và 6."
        elif m5.get("status") in ("failed", "skipped"):
            detail += " Chưa có M5-Vrain. Bản đồ giờ dùng LightGBM R."
        if result.get("verification_error"):
            detail += " Chưa thu xong thực đo để đối chiếu."
            return "warning", detail
        partial = stations != expected or (m5 and m5.get("stations") != 56)
        return ("warning" if partial else "done"), detail
    if status == "already_recorded":
        return "done", "Đã có dự báo cho mốc này."
    reason = result.get("reason")
    message = MESSAGES.get(reason, "Chưa ghi được dự báo. Xem nhật ký vận hành trên máy.")
    error = result.get("error_type")
    return ("skipped" if status == "skipped" else "failed"), message + (f" ({error})" if error else "")


def hourly_window(now):
    origin = now.replace(minute=0, second=0, microsecond=0)
    if now >= origin + ISSUE_DELAY - timedelta(minutes=3):
        origin += timedelta(hours=1)
    return origin, origin + timedelta(minutes=5)


class MapUpdate:
    def __init__(self, state):
        self.state = state
        self.path = state / "manual_update.json"
        self.lock = Lock()
        self.thread = None
        self.report = read_optional(self.path)
        if self.report and self.report.get("status") == "running":
            for step in self.report["steps"].values():
                if step["status"] in ("pending", "running", "waiting"):
                    step.update(status="skipped", message="Lượt cập nhật bị ngắt khi máy chủ web dừng.")
            self.report.update(status="interrupted", finished_utc=utcnow().isoformat())
            self.save()

    def save(self):
        from src.gfs_window import write_json

        write_json(self.path, self.report)

    def status(self):
        with self.lock:
            export_ready = (self.state / "public_update" / "pbl6-forecast.json").is_file()
            if self.report is None:
                return {"status": "idle", "steps": {}, "export_ready": export_ready}
            return dict(self.report, steps={key: dict(step) for key, step in self.report["steps"].items()},
                        export_ready=export_ready)

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return False
            self.report = dict(status="running", started_utc=utcnow().isoformat(),
                               steps={key: {"status": "pending", "message": ""} for key in STEPS})
            self.save()
            self.thread = Thread(target=self.run, name="pbl6-map-update", daemon=True)
            self.thread.start()
        return True

    def step(self, key, status, message):
        with self.lock:
            self.report["steps"][key].update(status=status, message=message)
            self.save()

    def attempt(self, key, message, callback):
        self.step(key, "running", message)
        try:
            status, detail = callback()
        except PermissionError as error:
            status, detail = "failed", f"Không có quyền truy cập nguồn hoặc ghi tệp ({type(error).__name__})."
        except Exception as error:
            logging.warning("Manual update failed in step %s (%s)", key, type(error).__name__)
            status, detail = "failed", f"Công đoạn gặp lỗi {type(error).__name__}. Xem nhật ký trên máy."
        self.step(key, status, detail)
        return status

    def export(self):
        from demo.station_map_public_snapshot import export_snapshot

        summary = export_snapshot(self.state)
        return "done", (f"Đã tạo tệp cho {summary['days']} ngày thực đo và {summary['periods']}/9 kỳ dự báo có số. "
                        "Tệp sẵn sàng tải về để đưa lên ChatGPT Sites.")

    def hourly(self, origin, start):
        from scripts.run_station_nowcast_hourly import issue_id

        folder = self.state / "hourly" / "issuances" / issue_id(origin)
        if (folder / "issuance.json").is_file():
            return "done", "Đã có dự báo cho mốc này."
        if start > utcnow():
            self.step("hourly", "waiting", f"Đợi đến {start.astimezone(VIETNAM):%H:%M %d/%m} để lấy đủ mưa.")
            while (seconds := (start - utcnow()).total_seconds()) > 0:
                sleep(min(seconds, 15))
        if utcnow() >= origin + ISSUE_DELAY or utcnow().replace(minute=0, second=0, microsecond=0) != origin:
            return "skipped", "Đã hết khung phát. Bấm cập nhật lại để chọn mốc hiện tại."
        self.step("hourly", "running", "Đang thu mưa Vrain và tính dự báo theo giờ cho bản đồ và thông báo.")
        from scripts.run_station_nowcast_hourly import run
        return forecast_result(run(self.state / "hourly"))

    def run(self):
        try:
            from scripts.run_station_map_daily import LAST_ATTEMPT, START

            # If the 19h collection is open, run it before downloading the historical archive.
            daily_open = START <= utcnow().astimezone(VIETNAM).time() < LAST_ATTEMPT
            if daily_open:
                self.attempt("daily", "Đang thu Vrain, GFS và chạy dự báo 1–3 ngày.", lambda: daily_forecast(self.state))
            rain = self.attempt("rain", "Đang tải và kiểm tra mưa Vrain.", lambda: refresh_observations(self.state / "hourly"))
            if not daily_open:
                self.attempt("daily", "Đang kiểm tra khung phát 19h.", lambda: daily_forecast(self.state))
            self.attempt("export", "Đang tổng hợp dữ liệu theo xã/phường.", self.export)
            if rain == "failed":
                self.step("hourly", "skipped", "Cần thu Vrain thành công trước khi chạy dự báo giờ.")
            else:
                origin, start = hourly_window(utcnow())
                outcome = self.attempt("hourly", "Đang kiểm tra mốc dự báo giờ.", lambda: self.hourly(origin, start))
                if outcome in ("done", "warning"):
                    self.attempt("export", "Đang bổ sung lượt dự báo giờ vào tệp công khai.", self.export)
        except Exception as error:
            logging.warning("Manual update stopped (%s)", type(error).__name__)
        finally:
            with self.lock:
                for step in self.report["steps"].values():
                    if step["status"] in ("pending", "running", "waiting"):
                        step.update(status="failed", message="Tác vụ bị gián đoạn.")
                issues = any(step["status"] in ("failed", "warning") for step in self.report["steps"].values())
                self.report.update(status="partial" if issues else "complete", finished_utc=utcnow().isoformat())
                self.save()
