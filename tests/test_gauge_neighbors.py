"""Synthetic checks for the spatial ablation. No station data needed."""
import sys
from pathlib import Path
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import run_gauge_neighbors as g
from score_gauge_neighbors import blocks,interval,event_summary


class GaugeNeighbors(unittest.TestCase):
    def setUp(self):
        self.x=np.arange(160,dtype='f4').reshape(40,4)
        self.t=np.array([25])
        self.d=g.distances([[16,108],[16.05,108],[16.14,108],[16.18,108]])[0]
        self.ids=np.array([1,2,3])

    def spatial(self,x):
        return g.local_features(x,self.t,self.ids,self.d)

    def test_self_and_future_excluded(self):
        b=self.x.copy()
        b[:,0]=1e5
        b[26:]=np.nan
        np.testing.assert_array_equal(self.spatial(self.x),self.spatial(b))
        np.testing.assert_array_equal(g.regional_features(self.x,self.t,0),g.regional_features(b,self.t,0))
        self.assertTrue(np.isinf(self.d[0]))

    def test_late_arrival(self):
        b=self.x.copy()
        b[25:]=12345
        f=lambda x:g.local_features(x,self.t-1,self.ids,self.d)
        np.testing.assert_array_equal(f(b),f(self.x))
        self.assertFalse(np.array_equal(self.spatial(b),self.spatial(self.x)))

    def test_missing_neighbors(self):
        x=self.x.copy()
        x[25,1:]=np.nan
        v=self.spatial(x)[0]
        self.assertEqual(v[0],0)
        self.assertTrue(np.isnan(v[1:5]).all())
        self.assertTrue(np.isnan(v[6:8]).all())
        x[25,2]=0.
        self.assertEqual(self.spatial(x)[0,0],1)
        self.assertEqual(self.spatial(x)[0,1],0.)

    def test_three_hour_complete_only(self):
        self.x[24,1]=np.nan
        v=self.spatial(self.x)[0]
        self.assertEqual(v[0],3)
        self.assertEqual(v[6],self.x[23:26,2:].sum(0).mean())
        self.assertEqual(v[7],self.x[23:26,2:].sum(0).max())

    def test_original_24_hour_window(self):
        v=g.core_features(self.x[:,0],self.t,np.full(40,10),5)[0]
        self.assertEqual(len(v),31)
        np.testing.assert_array_equal(v[:24],self.x[2:26,0])
        self.assertEqual(v[24],self.x[23:26,0].sum())
        self.assertEqual(v[26],self.x[2:26,0].sum())
        np.testing.assert_array_equal(v[-2:],[10,5])

    def test_budgets_ties_and_events(self):
        x=np.array([.1,.2,.2,.7],dtype='f8')
        self.assertEqual((x>=g.cutoff(x,2)).sum(),1)
        r=event_summary(np.array([1,1,0,0],bool),np.array([1,0,1,0],bool))
        self.assertEqual(r['CSI'],1/3)
        self.assertEqual(r['POD'],.5)
        self.assertEqual(r['FAR'],.5)

    def test_paired_blocks(self):
        d=np.repeat(np.arange(31),4)
        pools={w:blocks(31,w,80) for w in (7,14)}
        for p in pools.values():
            np.testing.assert_array_equal(p.sum(1),np.full(80,31))
        scores=interval(d,pools,np.full(len(d),9.),np.full(len(d),4.))
        self.assertTrue(all(v==-1 for v in scores.values()))
