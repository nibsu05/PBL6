from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from demo.station_map_public_snapshot import aggregate, future_windows
from demo.station_map_update import MapUpdate, hourly_window


class ManualUpdateTests(unittest.TestCase):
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
