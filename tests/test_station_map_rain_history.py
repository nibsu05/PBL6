from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import unittest
from unittest.mock import patch

import pandas as pd

from demo.station_map_rain_history import UPDATED_OBSERVATIONS, rain_history
from src.gfs_window import write_json


END = datetime(2026, 11, 24, 12, tzinfo=timezone.utc)
NOW = END + timedelta(hours=6)


class RainHistoryTests(unittest.TestCase):
    def test_replay_only_keeps_empty_periods_without_reading_parquet(self):
        with TemporaryDirectory() as directory, patch.object(pd, 'read_parquet') as reader:
            state = Path(directory)
            result = rain_history(state, NOW, recent=state / 'absent.parquet')
            reader.assert_not_called()
        self.assertEqual(len(result['days']), 7)
        self.assertTrue(all(day['points'] == [] for day in result['days']))
        self.assertEqual(result['hours'], [])

    def test_updated_observations_preserve_zero_and_skip_incomplete_hours(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            ticks = pd.date_range(start=NOW, periods=2, freq='h')
            pd.DataFrame({'station_id': ['A', 'A'], 'period_end_utc': ticks,
                          'rain_mm': [0., 2.]}).to_parquet(state / UPDATED_OBSERVATIONS, index=False)
            result = rain_history(state, NOW + timedelta(minutes=5), recent=state / 'absent.parquet')
        self.assertEqual(len(result['hours']), 1)
        self.assertEqual(result['hours'][0]['points'], [{'station_id': 'A', 'observed_mm': 0.}])

    def test_complete_reporting_days_keep_zero_and_reject_conflicts(self):
        clocks = pd.date_range(end=END, periods=24, freq='h')
        rows = []
        for station in ('A', 'B', 'C'):
            axis = clocks[1:] if station == 'B' else clocks
            for n, tick in enumerate(axis):
                rows.append(dict(station_id=station, period_end_utc=tick, rain_mm=0. if station == 'A' else 1.,
                                 gauge_source_code=1, cross_channel_conflict=station == 'C' and n == 8))
        with TemporaryDirectory() as directory:
            state = Path(directory)
            archive = state / 'gauges.parquet'
            pd.DataFrame(rows).to_parquet(archive, index=False)
            days = rain_history(state, NOW, recent=archive)['days']
        self.assertEqual(len(days), 7)
        self.assertEqual(days[0]['date'], '2026-11-18')
        self.assertEqual(days[-1]['date'], '2026-11-24')
        self.assertEqual(days[-1]['start_utc'], (END - timedelta(days=1)).isoformat())
        self.assertEqual(days[-1]['points'], [{'station_id': 'A', 'observed_mm': 0.0}])

    def test_verified_hourly_inputs_extend_the_archive(self):
        with TemporaryDirectory() as directory:
            state = Path(directory)
            issue = state / 'issuances' / END.strftime('%Y%m%dT%H%M%SZ')
            issue.mkdir(parents=True)
            path = issue / 'inputs_private.parquet'
            pd.DataFrame({'station_id': ['A'] * 24, 'period_end_utc': pd.date_range(end=END, periods=24, freq='h'),
                          'rain_mm': [1.] * 24}).to_parquet(path, index=False)
            record = dict(schema_version=1, status='recorded', source='modern', stations=1, stations_expected=1,
                          issue_utc=END.isoformat(), received_utc=(END + timedelta(minutes=5)).isoformat(),
                          recorded_utc=(END + timedelta(minutes=6)).isoformat(),
                          truth_due_utc=(END + timedelta(hours=6)).isoformat(),
                          input_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            write_json(issue / 'issuance.json', record)
            latest = rain_history(state, NOW, recent=state / 'absent.parquet')['days'][-1]
            self.assertEqual(latest['points'], [{'station_id': 'A', 'observed_mm': 24.0}])
            write_json(issue / 'issuance.json', {**record, 'input_sha256': 'changed'})
            latest = rain_history(state, NOW, recent=state / 'absent.parquet')['days'][-1]
            self.assertEqual(latest['points'], [])

    def test_same_day_hours_exclude_unfinished_hours(self):
        local_midnight = END + timedelta(hours=5)
        clocks = pd.date_range(start=local_midnight, periods=8, freq='h')
        rows = pd.DataFrame({'station_id': 'A', 'period_end_utc': clocks, 'rain_mm': 1.,
                             'gauge_source_code': 1, 'cross_channel_conflict': False})
        with TemporaryDirectory() as directory:
            archive = Path(directory) / 'gauges.parquet'
            rows.to_parquet(archive, index=False)
            now = local_midnight + timedelta(hours=6, minutes=25)
            hours = rain_history(Path(directory), now, recent=archive)['hours']
        self.assertEqual(len(hours), 6)
        self.assertEqual(hours[0]['start_utc'], local_midnight.isoformat())
        self.assertEqual(hours[-1]['end_utc'], (local_midnight + timedelta(hours=6)).isoformat())


if __name__ == '__main__':
    unittest.main()
