from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from demo.station_map_nowcast import hourly_slots
from demo.station_map_status import compare_window, prospective_comparison
from src.gfs_window import write_json
from src.station_nowcast_alerts import budget_cutoff, score


class StationForecastReviewTests(unittest.TestCase):
    def test_inclusive_threshold_does_not_overrun_budget_on_ties(self):
        values = np.array([.99, .7, .7, .1], dtype=np.float64)
        self.assertEqual(np.count_nonzero(values >= budget_cutoff(values, 2)), 1)
        self.assertEqual(np.count_nonzero(values >= budget_cutoff(values, 3)), 3)
        self.assertEqual(np.count_nonzero(values >= budget_cutoff(values, 0)), 0)

    def test_hourly_budget_scores_share_the_observed_rows(self):
        y = np.array([[np.nan] * 6, [5] * 6, [0] * 6])
        amount = np.array([[0] * 6, [4] * 6, [0] * 6])
        persistence = np.array([[10] * 6, [0] * 6, [6] * 6])
        probability = np.array([[.99] * 6, [.8] * 6, [.1] * 6])
        policy = {'rain_threshold_mm': 5, 'amount_cutoffs': [3] * 6, 'probability_cutoffs': [.5] * 6}
        scores = {row['method']: row for row in score(y, amount, persistence, probability, policy)
                  if row['lead_hour'] == 6}
        self.assertEqual({row['n'] for row in scores.values()}, {2})
        self.assertEqual(scores['amount_budget']['hits'], 1)
        self.assertEqual(scores['amount_5mm']['misses'], 1)
        self.assertEqual(scores['probability_budget']['false_alarms'], 0)
        self.assertEqual(scores['persistence_5mm']['false_alarms'], 1)

    def test_hourly_slots_count_missing_due_but_not_preinstallation(self):
        issue = datetime(2026, 11, 24, 16, tzinfo=timezone.utc)
        with TemporaryDirectory() as directory:
            state = Path(directory)
            schedule = {'registered_at': (issue + timedelta(minutes=8)).isoformat()}
            report = state / 'history' / '20261124T160900Z.json'
            write_json(report, {'issue_utc': issue.isoformat(), 'status': 'blocked', 'reason': 'late_source'})
            slots = hourly_slots(state, issue + timedelta(hours=2, minutes=3), schedule, [])
        self.assertEqual(len(slots), 24)
        self.assertEqual([s['status'] for s in slots[-4:]], ['unscheduled', 'blocked', 'missed', 'pending'])
        self.assertEqual(sum(s['due'] for s in slots), 2)

    def test_daily_comparison_requires_the_same_complete_three_day_pack(self):
        def point(station, observed):
            return dict(station_id=station, observed_mm=observed, predicted_mm=10, gfs_mm=5, mos_mm=7,
                        n0_mm=7, n1_mm=9)

        windows = [dict(horizon=h, points=[point('A', 10), point('B', 20 if h < 3 else None)])
                   for h in (1, 2, 3)]
        summary = prospective_comparison([dict(mode='prospective', windows=windows),
                                          dict(mode='historical_replay', windows=windows)])
        self.assertEqual(summary['recorded_issues'], 1)
        self.assertEqual(summary['paired_issues'], {'operations': 1, 'features': 1})
        self.assertEqual([row['pairs'] for row in summary['rows']], [1] * 6)
        self.assertEqual(summary['rows'][0]['rmse'], {'predicted_mm': 0, 'gfs_mm': 5, 'mos_mm': 3})
        self.assertEqual(summary['rows'][-1]['rmse'], {'n0_mm': 3, 'n1_mm': 1})

    def test_alert_diagnostics_use_probability_for_daily_forecasts(self):
        def point(sid, actual, amount, probability):
            return dict(station_id=sid, observed_mm=actual, predicted_mm=amount, probability_ge50=probability,
                        gfs_mm=0, mos_mm=1)
        window = dict(start_utc='start', end_utc='end', horizon=1, cutoff_ge50_probability=.35, points=[
            point('A', 50, 12, .35), point('B', 48, 0, .36), point('C', 50, 60, .34),
            point('D', 0, 0, 0), point('missing', None, 5, .55)])
        result = compare_window(window)
        self.assertEqual((result['stations'], result['hits'], result['misses'], result['false_alarms']), (4, 1, 1, 1))
        self.assertEqual([(p['station_id'], p['event']) for p in result['station_errors']],
                         [('B', 'false_alarm'), ('A', 'hit'), ('C', 'miss'), ('D', 'none')])
        self.assertEqual(result['scores'][0]['bias'], -19)
        self.assertEqual(result['scores'][0]['mae'], 24)

    def test_hourly_comparison_excludes_backfills_and_unpaired_stations(self):
        def window(h):
            rows = [dict(station_id='A', observed_mm=5, m5_vrain_mm=4, predicted_mm=6, persistence_mm=3),
                    dict(station_id='B', observed_mm=0, m5_vrain_mm=5, predicted_mm=None if h == 6 else 1, persistence_mm=0),
                    dict(station_id='C', observed_mm=2, m5_vrain_mm=float('nan'), predicted_mm=2, persistence_mm=0)]
            return dict(start_utc='start', end_utc='end', horizon=h, points=rows)
        windows = [window(h) for h in (1, 3, 6)]
        summary = prospective_comparison([dict(mode=mode, windows=windows)
                                           for mode in ('prospective', 'supplemental', 'historical_replay')], hourly=True)
        self.assertEqual(summary['recorded_issues'], 1)
        self.assertEqual([r['horizon'] for r in summary['rows']], [1, 3, 6])
        self.assertEqual([r['pairs'] for r in summary['rows']], [1, 1, 1])
        self.assertEqual(summary['rows'][0]['rmse'], {'m5_vrain_mm': 1, 'predicted_mm': 1, 'persistence_mm': 2})
        result = compare_window(windows[0], hourly=True)
        self.assertEqual((result['stations'], result['misses'], result['false_alarms']), (2, 1, 1))
        self.assertEqual(result['station_errors'][0]['predicted_mm'], 5)
        self.assertIsNone(result['cutoff'])

    def test_no_pairs_do_not_produce_zero_error(self):
        result = compare_window(dict(start_utc='start', end_utc='end', horizon=6, points=[]), hourly=True)
        self.assertEqual(result['station_errors'], [])
        self.assertTrue(all(score['rmse'] is None for score in result['scores']))
        self.assertEqual(prospective_comparison([], hourly=True)['rows'], [])


if __name__ == '__main__':
    unittest.main()
