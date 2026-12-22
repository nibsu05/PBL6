"""Synthetic checks. No private input required."""
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from scripts.run_gfs_cluster_pilot import add_context, other_members


class ClusterPilotTests(unittest.TestCase):
    def test_leave_one_out_ignores_missing_and_other_groups(self):
        x = np.array([[8., 2., 4., 100., np.nan], [0., np.nan, np.nan, 1., 2.]])
        means, peaks = other_members(x, np.array([1, 1, 1, 2, 2]))
        np.testing.assert_allclose(means[0], [3., 6., 5., np.nan, 100.])
        np.testing.assert_allclose(peaks[0], [4., 8., 8., np.nan, 100.])
        np.testing.assert_allclose(means[1], [np.nan, 0., 0., 2., 1.])

    def test_cutoff_channel_and_unlabelled_neighbor(self):
        # Only one target is scored. Its neighbour has no row in the scoring table.
        import io
        rain = np.zeros((2, 2, 24, 2))
        rain[:, 1, 22, 1] = [1., 7.]
        rain[:, 1, 23, 1] = 500.  # 19:00 at issue, outside the allowed window
        rain[:, 0, 23, 1] = 3.    # previous 19:00, inside 24 h
        valid = np.ones_like(rain, dtype=bool)
        valid[1, 1, 18, 1] = False
        payload = io.BytesIO()
        np.savez(payload, raw=rain, valid=valid, conflict=np.zeros_like(rain[0], dtype=bool),
                 station_ids=["A", "B"], marked_day=pd.date_range("2021-01-01", periods=2).values)
        payload.seek(0)
        t = pd.Timestamp("2021-01-02 12:00", tz="UTC")
        f = pd.DataFrame(dict(station_id=["A", "A"], gauge_namespace=["legacy", "modern"],
                              issue_utc=t, gfs_init_utc=t - pd.Timedelta(hours=12),
                              observation_cutoff_utc=t - pd.Timedelta(hours=1),
                              rain_recent1h_mm=0., rain_recent6h_mm=0., rain_recent24h_mm=0.))
        with patch("scripts.run_gfs_cluster_pilot.GAUGES", payload):
            add_context(f, {"A": "one", "B": "one"})
        np.testing.assert_allclose(f.other_mean_1h, [1., 7.])
        np.testing.assert_allclose(f.other_max_6h, [1., np.nan])
        np.testing.assert_allclose(f.other_mean_24h, [4., np.nan])
        f["observation_cutoff_utc"] = t
        with self.assertRaisesRegex(ValueError, "cutoff"):
            add_context(f, {"A": "one", "B": "one"})


if __name__ == "__main__":
    unittest.main()
