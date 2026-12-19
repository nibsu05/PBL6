from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from demo.station_map_public_snapshot import aggregate, build_snapshot, future_windows
from demo.station_map_nowcast import attach_m5
from demo.station_map_update import MapUpdate, hourly_window


class ManualUpdateTests(unittest.TestCase):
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

    def test_hour_runs_in_the_current_window_or_waits_for_next(self):
        for minute, hour in ((2, 9), (9, 9), (12, 10), (59, 10)):
            now = datetime(2026, 12, 17, 9, minute, tzinfo=timezone.utc)
            origin, start = hourly_window(now)
            self.assertEqual((origin.hour, origin.minute, start.minute), (hour, 0, 5))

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


if __name__ == "__main__":
    unittest.main()
