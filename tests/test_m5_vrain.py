import unittest

import numpy as np
import pandas as pd

from scripts.predict_m5_vrain import inputs
from scripts.run_station_nowcast_hourly import score_forecast


class M5VrainTests(unittest.TestCase):
    def setUp(self):
        self.origin = pd.Timestamp("2026-11-01T00:00:00+07:00")
        hours = pd.date_range(end=self.origin.tz_convert("UTC") + pd.Timedelta(hours=1), periods=14, freq="h")
        self.matrix = pd.DataFrame({"B": np.arange(14.), "A": np.arange(14.) * 2}, index=hours)
        self.group = dict(stations=["A","B"], mean=[0,0,0], std=[1,1,1])

    def test_order_history_and_vietnam_month(self):
        a = inputs(self.matrix, self.origin, self.group)
        self.assertEqual(a.shape, (2,12,3))
        np.testing.assert_array_equal(a[0,0], [2,2,10])
        np.testing.assert_array_equal(a[1,-1], [12,1,11])
        self.matrix.iloc[-1,:] = 1000.
        np.testing.assert_array_equal(inputs(self.matrix, self.origin, self.group), a)

    def test_missing_first_rain_or_station_excludes_cluster(self):
        for matrix in (self.matrix.iloc[1:], self.matrix[["B"]], self.matrix.mask(self.matrix == 6)):
            self.assertIsNone(inputs(matrix, self.origin, self.group))
        with self.assertRaises(ValueError):
            inputs(pd.concat([self.matrix,self.matrix]), self.origin, self.group)
        with self.assertRaises(ValueError):
            inputs(self.matrix, self.origin.tz_localize(None), self.group)

    def test_score_only_true_m5_leads_and_covered_stations(self):
        frame = pd.DataFrame({"A": [1.,2.,3.,4.,5.,6.], "B": [0.]*6})
        rows = {s: dict(forecasts={k:[0.]*6 for k in ("LightGBM_R","BiLSTM_R","Persistence")})
                for s in frame.columns}
        rows["A"]["forecasts"]["M5_Vrain"] = [1.,None,3.,None,None,6.]
        scores = [r for r in score_forecast(frame, rows) if r["model"] == "M5_Vrain"]
        self.assertEqual({r["lead"] for r in scores}, {1,3,6})
        self.assertTrue(all(r["RMSE"] == 0 and r["n"] == 1 for r in scores))
