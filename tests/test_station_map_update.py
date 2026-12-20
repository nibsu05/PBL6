from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from demo.station_map_public_snapshot import aggregate, build_snapshot, future_windows
from demo.station_map_nowcast import attach_m5, live_hourly, m5_station_ids
from demo.station_map_update import MapUpdate, daily_forecast


class ManualUpdateTests(unittest.TestCase):
    def test_shared_m5_roster_comes_from_enabled_model(self):
        from hashlib import sha256

        with TemporaryDirectory() as d:
            release = Path(d)
            (release / "bundle").mkdir()
            manifest = release / "bundle/manifest.json"
            ids = [f"ST{n:03d}" for n in range(1, 57)]
            bundle = {"name": "M5-Vrain", "groups": {"C1": {"stations": ids}}}
            source = json.dumps(bundle).encode()
            manifest.write_bytes(source)
            (release / "enabled.json").write_text(json.dumps({"bundle": sha256(source).hexdigest()}))
            self.assertEqual(m5_station_ids(release), set(ids))
            manifest.write_bytes(source + b" ")
            self.assertFalse(m5_station_ids(release))

    def test_daily_update_outside_the_collection_window_recovers_yesterdays_future_periods(self):
        origin = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
        now = origin + timedelta(hours=16)
        saved = dict(issue_utc=origin.isoformat(), station_count=55, horizons=[2, 3])
        with (
            patch("demo.station_map_update.utcnow", return_value=now),
            patch("scripts.run_station_map_daily.run") as run,
            patch("scripts.backfill_station_map_daily.compute_supplemental", return_value=saved) as recover,
        ):
            status, message = daily_forecast(Path("unused"))
        run.assert_not_called()
        recover.assert_called_once_with(origin.date())
        self.assertEqual(status, "warning")
        self.assertIn("55/57", message)
        self.assertIn("21/12, 22/12", message)

    def test_m5_must_match_issuance_and_be_recorded_in_time(self):
        origin = datetime(2026, 12, 19, 4, tzinfo=timezone.utc)
        at = lambda minute: (origin + timedelta(minutes=minute)).isoformat()
        index = dict(issue_utc=at(0), recorded_utc=at(5), input_sha256="input",forecast_sha256="forecast")
        original = dict(index, name="M5-Vrain", leads=[1,3,6], recorded_utc=at(7), by_station={"A":[0,3,6]})
        now = origin + timedelta(minutes=16)
        with TemporaryDirectory() as d:
            folder = Path(d) / "issuances" / "test"
            output = Path(d) / "m5_vrain/test.json"
            output.parent.mkdir()
            rows = {"A":{"forecasts":{}}, "B":{"forecasts":{}}}
            for change in (dict(input_sha256="wrong"),dict(recorded_utc=at(15)),dict(recorded_utc=at(3)),
                           dict(leads=[1,2,3]),dict(by_station={"A":[1,2,-1]})):
                output.write_text(json.dumps(dict(original, **change)))
                self.assertIsNone(attach_m5(folder,index,rows,now))
                self.assertNotIn("M5_Vrain", rows["A"]["forecasts"])
            output.write_text(json.dumps(original))
            self.assertEqual(attach_m5(folder,index,rows,now), at(7))
            self.assertEqual(rows["A"]["forecasts"]["M5_Vrain"],[0,None,3,None,None,6])
            self.assertNotIn("M5_Vrain",rows["B"]["forecasts"])
            m5_only = {"B": {"forecasts": {"LightGBM_R": [1] * 6}}}
            self.assertIsNone(attach_m5(folder, index, m5_only, now, {"B"}))
            self.assertEqual(attach_m5(folder, index, m5_only, now, {"A", "B"}), at(7))
            self.assertEqual(m5_only["A"]["forecasts"], {"M5_Vrain": [0, None, 3, None, None, 6]})
            self.assertEqual(m5_only["B"]["forecasts"], {"LightGBM_R": [1] * 6})

    def test_public_comparisons_preserve_the_notification_feed(self):
        origin = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
        at = lambda h: (origin + timedelta(hours=h)).isoformat()
        w = dict(mode="prospective",start_utc=at(0),recorded_utc=at(0))
        points = [dict(station_id="private_id", predicted_mm=2, m5_vrain_mm=0, gfs_mm=4)]
        windows = [dict(w, lead="h1", hours=1, end_utc=at(1),points=points, m5_recorded_utc=at(.1)),
                   dict(w, lead="d1", hours=24, end_utc=at(24), points=points)]
        forecast = dict(shared_stations=["private_id"],stations=[],snapshots=[dict(issue_utc=at(0),windows=windows)])
        with (
            TemporaryDirectory() as d,
            patch("demo.station_map_public_snapshot.station_forecasts", return_value=forecast),
            patch("demo.station_map_public_snapshot.rain_history",return_value=dict(days=[])),
            patch("demo.station_map_public_snapshot.ward_members",return_value={"ward":["private_id"]}),
        ):
            path = Path(d) / "boundaries"
            path.write_text("{}")
            result = build_snapshot(Path(d), origin + timedelta(minutes=7), path)
            self.assertNotIn("private_id",json.dumps(result))
            periods = result["periods"]
            self.assertEqual(len(periods),9)
            self.assertEqual(periods[0]["rows"][0]["rainfall_mm"],2)
            self.assertEqual(periods[0]["alternative"]["rows"][0]["rainfall_mm"],0)
            self.assertEqual(periods[6]["alternative"]["rows"][0]["rainfall_mm"],4)
            windows[0]["lead"] = "h3"
            rolled = build_snapshot(Path(d), origin + timedelta(minutes=7), path)
            self.assertNotIn("alternative", rolled["periods"][0])

    def test_manual_update_tries_current_hour_without_waiting_for_minute_five_or_next_hour(self):
        with TemporaryDirectory() as d:
            update = MapUpdate(Path(d))
            for minute in (2, 9, 12, 15, 59):
                now = datetime(2026, 12, 17, 9, minute, tzinfo=timezone.utc)
                with (
                    patch("demo.station_map_update.utcnow", return_value=now),
                    patch("scripts.run_station_nowcast_hourly.run",
                          return_value=dict(status="already_recorded")) as run,
                ):
                    status, _ = update.hourly()
                    self.assertEqual(status, "done" if minute < 15 else "skipped")
                    self.assertEqual(run.called, minute < 15)

    def test_progress_records_partial_result_and_prevents_double_start(self):
        waiting = Event()
        release = Event()

        def fetch(_):
            waiting.set()
            if not release.wait(5):
                raise RuntimeError("Test timed out")
            raise PermissionError("Test source denied")

        with TemporaryDirectory() as directory:
            update = MapUpdate(Path(directory))
            with (
                patch("demo.station_map_update.refresh_observations", fetch),
                patch("demo.station_map_update.daily_forecast", return_value=("skipped", "Ngoài khung")),
                patch.object(MapUpdate, "export", return_value=("done", "Đã tạo tệp")),
                patch.object(MapUpdate, "hourly", return_value=("skipped", "Ngoài khung")),
            ):
                self.assertTrue(update.start())
                try:
                    self.assertTrue(waiting.wait(5))
                    self.assertFalse(update.start())
                    self.assertEqual(update.status()["steps"]["rain"]["status"], "running")
                finally:
                    release.set()
                    update.thread.join(5)
                result = MapUpdate(Path(directory)).status()
                self.assertEqual(result["status"], "partial")
                self.assertEqual(result["steps"]["rain"]["status"], "failed")
                self.assertEqual(result["steps"]["hourly"]["status"], "skipped")

    def test_public_aggregate_keeps_zero_and_only_ward_fields(self):
        rows, available, covered = aggregate({"ward-a": ["secret-id"], "ward-b": ["missing"]},
                                             [{"station_id": "secret-id", "observed_mm": 0}], "observed_mm")
        self.assertEqual((available, covered), (1, 1))
        self.assertEqual(rows, [{"code": "ward-a", "rainfall_mm": 0, "available": 1, "expected": 1},
                                {"code": "ward-b", "rainfall_mm": None, "available": 0, "expected": 1}])

    def test_future_snapshot_prefers_real_issuance_and_skips_replay(self):
        origin = "2026-12-17T12:00:00+00:00"
        end = "2026-12-18T12:00:00+00:00"
        sample = {"hours": 24, "start_utc": origin, "end_utc": end, "recorded_utc": "2026-12-17T11:40:00+00:00"}
        replay = {"issue_utc": origin, "windows": [dict(sample, mode="historical_replay")]}
        live = {"issue_utc": origin, "windows": [dict(sample, mode="prospective")]}
        now = datetime(2026, 12, 17, 13, tzinfo=timezone.utc)
        self.assertFalse(future_windows([replay], now))
        self.assertEqual(next(iter(future_windows([replay, live], now).values()))[1], live)

    def test_public_snapshot_reuses_remaining_original_hour_and_day_periods(self):
        origin = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
        now = origin + timedelta(days=1, minutes=-10)

        def saved(issue, hours, count):
            duration = timedelta(hours=hours)
            return dict(issue_utc=issue.isoformat(), windows=[
                dict(mode="prospective", hours=hours, lead=("h" if hours == 1 else "d") + str(i + 1),
                     recorded_utc=issue.isoformat(), start_utc=(issue + i * duration).isoformat(),
                     end_utc=(issue + (i + 1) * duration).isoformat(),
                     points=[dict(station_id="A", predicted_mm=i + 1)])
                for i in range(count)
            ])

        previous_hour = now.replace(minute=0) - timedelta(hours=1)
        forecasts = dict(shared_stations=["A"], stations=[],
                         snapshots=[saved(origin, 24, 3), saved(previous_hour, 1, 6)])
        with (
            TemporaryDirectory() as d,
            patch("demo.station_map_public_snapshot.station_forecasts", return_value=forecasts),
            patch("demo.station_map_public_snapshot.rain_history", return_value=dict(days=[])),
            patch("demo.station_map_public_snapshot.ward_members", return_value={"ward": ["A"]}),
        ):
            path = Path(d) / "boundaries"
            path.write_text("{}")
            result = build_snapshot(Path(d), now, path)["periods"]
            self.assertEqual(result[0]["source_lead"], "h2")
            self.assertEqual(result[0]["rows"][0]["rainfall_mm"], 2)
            self.assertTrue(result[0]["fallback"])
            self.assertEqual(result[5]["mode"], "missing")
            self.assertEqual([p["source_lead"] for p in result[6:]], ["d1", "d2", "d3"])
            self.assertTrue(all(p["fallback"] for p in result[6:]))
            self.assertEqual(result[6]["end_utc"], (origin + timedelta(days=1)).isoformat())

            later = build_snapshot(Path(d), now + timedelta(minutes=11), path)["periods"]
            self.assertEqual([p["mode"] for p in later[6:]], ["prospective", "prospective", "missing"])
            self.assertEqual(later[6]["source_lead"], "d2")

    def test_current_m5_pair_preferred_for_display_only_at_the_original_lead(self):
        origin = datetime(2026, 12, 20, 3, tzinfo=timezone.utc)
        at = lambda minute: (origin + timedelta(minutes=minute)).isoformat()
        now = origin + timedelta(minutes=40)
        period = dict(hours=1, start_utc=at(120), end_utc=at(180))
        old = dict(issue_utc=at(-180), windows=[
            dict(period, lead="h6", mode="prospective", recorded_utc=at(-173))])
        new = dict(issue_utc=at(0), windows=[
            dict(period, lead="h3", mode="supplemental", recorded_utc=at(30), m5_recorded_utc=at(32))])
        key = (1, origin + timedelta(hours=3))
        self.assertIs(future_windows([old, new], now)[key][1], new)
        self.assertIs(future_windows([old, new], now, prefer_current_m5=False)[key][1], old)
        self.assertIs(future_windows([old, new], now + timedelta(hours=1))[key][1], old)

    def test_cached_hourly_output_is_supplemental_and_preserves_only_future_leads(self):
        origin = datetime(2026, 12, 20, 3, tzinfo=timezone.utc)
        recorded = origin + timedelta(hours=1, minutes=3)
        sample = dict(schema_version=1, issue_time=origin.isoformat(), recorded_utc=recorded.isoformat(),
                      valid_until=(origin + timedelta(hours=6)).isoformat(), leads=[3, 4, 5, 6],
                      stations=[dict(id="A", name="A", lat=15, lon=108)],
                      by_station={"A": {"forecasts": {"LightGBM_R": [0, 1, 2, 3, 4, 5]}}})
        with TemporaryDirectory() as d:
            path = Path(d)
            (path / "display.json").write_text('{"enabled":true}')
            target = path / "supplemental" / "20261220T030000Z.json"
            target.parent.mkdir()
            target.write_text(json.dumps(sample))
            issues = live_hourly(path, False, recorded + timedelta(minutes=1))["issues"]
            self.assertEqual(issues[0]["mode"], "supplemental")
            self.assertEqual(issues[0]["available_leads"], [3, 4, 5, 6])
            self.assertFalse((path / "issuances").exists())
            target.write_text(json.dumps(dict(sample, leads=[2, 3, 4, 5, 6])))
            self.assertFalse(live_hourly(path, False, recorded + timedelta(minutes=1))["issues"])

    def test_supplemental_m5_respects_its_own_timestamp_and_keeps_r_independent(self):
        from scripts.run_station_nowcast_hourly import supplement_m5
        from demo.station_map_forecast import combine_forecasts

        origin = datetime(2026, 12, 20, 3, tzinfo=timezone.utc)
        at = lambda minute: (origin + timedelta(minutes=minute)).isoformat()
        sample = dict(schema_version=1, issue_time=at(0), recorded_utc=at(20), valid_until=at(360),
                      leads=[2, 3, 4, 5, 6], input_sha256="data",
                      stations=[dict(id=sid, name=sid, lat=15, lon=108) for sid in ("A", "B")],
                      by_station={"A": {"forecasts": {"LightGBM_R": [0, 1, 2, 3, 4, 5]}}})
        with (TemporaryDirectory() as d,
              patch("scripts.run_station_nowcast_hourly.evaluated_m5") as model,
              patch("scripts.run_station_nowcast_hourly.utcnow", return_value=origin + timedelta(minutes=26))):
            state = Path(d)
            (state / "display.json").write_text('{"enabled":true}')
            target = state / "supplemental" / "20261220T030000Z.json"
            target.parent.mkdir()
            target.write_text(json.dumps(sample))
            model.return_value.predict.return_value = dict(version="test", by_station={"B": [1, 3, 6]},
                                                          missing_clusters=[], leads=[1, 3, 6])
            self.assertEqual(supplement_m5(target, sample, None, origin, "other"), sample)
            model.assert_not_called()
            updated = supplement_m5(target, sample, None, origin, "data")
            self.assertEqual(updated["m5"]["leads"], [3, 6])
            self.assertEqual(updated["m5"]["by_station"], {"B": [3, 6]})
            self.assertEqual(updated["recorded_utc"], at(20))
            before = live_hourly(state, False, origin + timedelta(minutes=25))["issues"][0]
            self.assertEqual(before["by_station"], sample["by_station"])
            now = origin + timedelta(minutes=29)
            live = live_hourly(state, False, now)
            windows = combine_forecasts({"stations": [], "snapshots": []}, live, False)["snapshots"][0]["windows"]
            self.assertEqual(windows[0]["mode"], "missing")
            self.assertEqual(windows[2]["mode"], "supplemental")
            self.assertEqual(windows[2]["m5_recorded_utc"], at(26))
            self.assertEqual(windows[2]["points"][0]["predicted_mm"], 2)
            self.assertIsNone(windows[2]["points"][1]["predicted_mm"])
            self.assertEqual(windows[2]["points"][1]["m5_vrain_mm"], 3)
            self.assertFalse((state / "issuances").exists())
            updated["m5"]["input_sha256"] = "wrong"
            target.write_text(json.dumps(updated))
            self.assertEqual(live_hourly(state, False, now)["issues"][0]["by_station"], sample["by_station"])


if __name__ == "__main__":
    unittest.main()
