import unittest
from unittest.mock import Mock, patch
import test_watch
from alerts import notify
from test_watch import CFG
from io import StringIO


class Alerts(unittest.TestCase):
    def setUp(self):
        self.t=test_watch.Checks()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
        self.rid,_=self.t.run_batch()
        self.cfg=dict(CFG,targets={"内存 32G":1100})

    @patch("sys.stdout",new_callable=StringIO)
    def test_disabled(self, stdout):
        send=Mock()
        notify(self.t.db,self.rid,self.cfg,send)
        self.assertIn("首次达标",stdout.getvalue())
        send.assert_not_called()

    @patch("sys.stdout",new_callable=StringIO)
    def test_opt_in(self, stdout):
        send=Mock(side_effect=[OSError("secret"),None])
        self.cfg["settings"]={"telegram":True}
        for _ in range(3):
            notify(self.t.db,self.rid,self.cfg,send)
        next_id,_=self.t.run_batch()
        notify(self.t.db,next_id,self.cfg,send)
        self.assertEqual(send.call_count,2)
        self.assertNotIn("secret",stdout.getvalue())
