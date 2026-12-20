"""Combine issued station products by exact issue time and preserve each period."""

import csv
from datetime import datetime, timedelta, timezone
import io
import math
from pathlib import Path

from demo.station_map_nowcast import HOURLY, REPLAY, live_hourly, m5_station_ids, nowcast_replay
from demo.station_map_status import available_forecasts, forecast_payload


ALIGNED = (Path(__file__).resolve().parents[1] / "data/operational/station_map_unified_2026_11_24"
           / "station_map_hourly_private.json")
PERIODS = tuple((f"h{h}", h, 1) for h in range(1, 7)) + tuple((f"d{d}", d, 24) for d in range(1, 4))
HOURLY_FIELDS = {"LightGBM_R": "predicted_mm", "BiLSTM_R": "bilstm_mm", "Persistence": "persistence_mm"}
DAILY_FIELDS = ("predicted_mm", "gfs_mm", "probability_ge50")


def at(value):
    time = datetime.fromisoformat(value)
    if time.tzinfo is None:
        raise ValueError("An issue time must include a time zone")
    return time.astimezone(timezone.utc)


def number(value):
    return value if type(value) in (float, int) and math.isfinite(value) else None


def collect_replays(authenticated):
    archive = None
    for path in (ALIGNED, REPLAY):
        try:
            archive = nowcast_replay(path, authenticated)
        except (OSError, ValueError, KeyError):
            continue
        break
    return archive or {"stations": [], "issues": []}


def collect_hourly(authenticated, state):
    archive = collect_replays(authenticated)
    live = live_hourly(state, authenticated)
    stations = {s["id"]: s for s in archive["stations"] + live["stations"]}
    issues = {at(i["issue_time"]): i for i in archive["issues"] + live["issues"]}
    return dict(stations=list(stations.values()), issues=list(issues.values()))


def combine_forecasts(daily, hourly, authenticated):
    daily_stations = {row["station_id"]: row for row in daily["stations"]}
    hourly_stations = {row["id"]: row for row in hourly["stations"]}
    common = sorted(daily_stations.keys() & hourly_stations.keys())
    stations = []
    for sid in sorted(daily_stations.keys() | hourly_stations.keys()):
        h = hourly_stations.get(sid)
        d = daily_stations.get(sid)
        stations.append(dict(station_id=sid, name=(h or {}).get("name") or sid,
                             latitude=d["latitude"] if d else h["lat"],
                             longitude=d["longitude"] if d else h["lon"],
                             hourly=h is not None, daily=d is not None))

    daily_by_time = {}
    for case in daily["snapshots"]:
        # The daily loader yields a verified live issuance before a historical one.
        daily_by_time.setdefault(at(case["issue_utc"]), case)
    hourly_by_time = {}
    for case in hourly["issues"]:
        timestamp = at(case["issue_time"])
        if timestamp + timedelta(hours=6) != at(case["valid_until"]):
            raise ValueError("Hourly replay has an inconsistent validity interval")
        if timestamp in hourly_by_time:
            raise ValueError("Duplicate hourly replay issue time")
        hourly_by_time[timestamp] = case

    result = []
    for when in sorted(daily_by_time.keys() | hourly_by_time.keys(), reverse=True):
        d, h = daily_by_time.get(when), hourly_by_time.get(when)
        id_ = d["id"] if d else "hour-" + when.strftime("%Y%m%dT%H%M%S")
        windows = []
        for lead, n, hours in PERIODS:
            start = when + timedelta(hours=(n - 1) * hours)
            end = start + timedelta(hours=hours)
            points = []
            mode = "missing"
            recorded = None
            if hours == 1 and h is not None and (h.get("available_leads") is None or n in h["available_leads"]):
                for sid, sample in h["by_station"].items():
                    if sid not in hourly_stations:
                        raise ValueError("Hourly point is outside its roster")
                    series = sample["forecasts"]
                    point = {"station_id": sid}
                    for source, field in HOURLY_FIELDS.items():
                        values = series.get(source) or []
                        point[field] = number(values[n - 1]) if len(values) == 6 else None
                    m5 = series.get("M5_Vrain") or []
                    if n in (1, 3, 6) and len(m5) == 6:
                        point["m5_vrain_mm"] = number(m5[n - 1])
                    if authenticated:
                        truth = sample.get("observed") or []
                        point["observed_mm"] = number(truth[n - 1]) if len(truth) == 6 else None
                    points.append(point)
                mode = h.get("mode", "historical_replay")
                recorded = h.get("recorded_utc")
            if hours == 24 and d is not None:
                window = next((item for item in d["windows"] if item["horizon"] == n), None)
                if window is not None:
                    if (at(window["start_utc"]), at(window["end_utc"])) != (start, end):
                        raise ValueError("Daily forecast is associated with the wrong start or end")
                    fields = (*DAILY_FIELDS, "observed_mm") if authenticated else DAILY_FIELDS
                    for sample in window["points"]:
                        if sample["station_id"] not in daily_stations:
                            raise ValueError("Daily point is outside its roster")
                        points.append({"station_id": sample["station_id"],
                                       **{name: number(sample.get(name)) for name in fields}})
                    mode = d["mode"]
                    recorded = d.get("recorded_utc")
            if len({point["station_id"] for point in points}) != len(points):
                raise ValueError("Duplicate station in a forecast period")
            windows.append(dict(lead=lead, horizon=n, hours=hours, start_utc=start.isoformat(),
                                end_utc=end.isoformat(), mode=mode, points=points,
                                recorded_utc=recorded,
                                has_truth=any(point.get("observed_mm") is not None for point in points)))
            if hours == 1 and h and h.get("m5_recorded_utc") and any(p.get("m5_vrain_mm") is not None for p in points):
                windows[-1]["m5_recorded_utc"] = h["m5_recorded_utc"]
        modes = {w["mode"] for w in windows}
        live = "prospective" in modes
        mode = "prospective" if live else "supplemental" if "supplemental" in modes else "historical_replay"
        result.append(dict(id=id_, issue_utc=when.isoformat(), mode=mode,
                           label=d["label"] if d else "Dự báo theo giờ" if live else "Phát lại giờ",
                           gfs_init_utc=d.get("gfs_init_utc") if d else None,
                           windows=windows))
    return dict(schema_version=1, product="station_forecast", viewer="member" if authenticated else "guest",
                stations=stations, shared_stations=common, snapshots=result)


def station_forecasts(authenticated, state=HOURLY):
    try:
        daily = forecast_payload(available_forecasts(), authenticated)
    except FileNotFoundError:
        daily = {"stations": [], "snapshots": []}
    hourly = collect_hourly(authenticated, state)
    forecasts = combine_forecasts(daily, hourly, authenticated)
    m5_roster = m5_station_ids()
    if m5_roster and m5_roster <= set(forecasts["shared_stations"]):
        forecasts["shared_stations"] = sorted(m5_roster)
    return forecasts


def export_period(data, issue_id, lead, scope):
    period = next((p for p in PERIODS if p[0] == lead), None)
    case = next((s for s in data["snapshots"] if s["id"] == issue_id), None)
    if period is None or case is None or scope not in ("all", "common"):
        raise ValueError("Unknown forecast period")
    window = next(w for w in case["windows"] if w["lead"] == lead)
    if window["mode"] == "missing":
        raise ValueError("This forecast period is unavailable")
    fields = (*HOURLY_FIELDS.values(), "observed_mm") if period[2] == 1 else (*DAILY_FIELDS, "observed_mm")
    include_m5 = any("m5_vrain_mm" in p for p in window["points"])
    if include_m5:
        fields = (*fields, "m5_vrain_mm")
    shared = set(data["shared_stations"])
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    supplemental = window["mode"] == "supplemental"
    provenance = ("mode", "recorded_utc") if supplemental else ()
    source = (window["mode"], window["recorded_utc"]) if supplemental else ()
    if include_m5:
        provenance += ("m5_recorded_utc",)
        source += (window.get("m5_recorded_utc"),)
    writer.writerow(("issue_utc", "start_utc", "end_utc", "period_hours", "station_id", *fields, *provenance))
    for point in window["points"]:
        if scope == "all" or point["station_id"] in shared:
            writer.writerow((case["issue_utc"], window["start_utc"], window["end_utc"], window["hours"],
                             point["station_id"], *(point.get(name) for name in fields), *source))
    suffix = at(case["issue_utc"]).strftime("%Y%m%dT%H%M")
    prefix = "pbl6-tinh-bu" if supplemental else "pbl6"
    return output.getvalue().encode("utf-8-sig"), f"{prefix}-{suffix}-{lead}.csv"
