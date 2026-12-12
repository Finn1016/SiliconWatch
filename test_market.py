import unittest
from market import analyse, metrics
import test_watch
from test_watch import CFG, NOW, fetch


class Statistics(unittest.TestCase):
    def test_no_peek(self):
        result=metrics(300,[(0,500),(1,600),(1,100),(3,650),(8,700),(90,600),(91,100)])
        self.assertEqual((result["days90"],result["avg7"],result["median30"],result["min90"]),(4,625,650,600))
        self.assertIsNone(result["percentile"])

    def test_target_crossing(self):
        self.assertEqual(metrics(100,[(0,125)],110)["signal"],"下穿目标")
        self.assertFalse(metrics(100,[(0,100)],110)["signal"])

    def test_percentile(self):
        a=[(i,1000) for i in range(1,8)]
        self.assertEqual(metrics(1000,a)["percentile"],50)
        self.assertEqual(metrics(850,a)["percentile"],0)
        self.assertIn("复核",metrics(250,a)["signal"])

    def test_db(self):
        case=test_watch.Checks()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.run_batch(NOW-86400)
        rid,_=case.run_batch(NOW,lambda w:[dict(fetch(w)[0],price=30000)])
        data=analyse(case.db,rid,CFG)[0]
        self.assertEqual(data["days90"],1)
        self.assertEqual(data["previous"],109990)
