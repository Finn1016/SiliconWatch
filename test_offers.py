import io
import unittest
from engine import connect
from offers import ingest, risks, latest, panel
from test_watch import NOW

HEADER="observed,platform,id,category,group,condition,price,shipping,title,url\n"
ROW="2026-12-12 08:00,闲鱼,1,cpu,12400,used,500,20,12400,https://example.org/a\n"


class Offers(unittest.TestCase):
    def setUp(self):
        self.db=connect(":memory:")
        self.addCleanup(self.db.close)

    def add(self,text):
        return ingest(self.db,io.StringIO(HEADER+text),NOW+120)

    def test_duplicates(self):
        self.assertEqual(self.add(ROW+ROW),1)
        self.assertFalse(latest(self.db,NOW+86401))
        self.assertRaises(ValueError,self.add,ROW.replace("500","700"))

    def test_rollback(self):
        with self.assertRaises(ValueError):
            self.add(ROW+ROW.replace("https:","javascript:"))
        self.assertFalse(latest(self.db,NOW))

    def test_sold(self):
        self.add(ROW+ROW.replace("08:00","08:01").replace(",used,",",sold,"))
        self.assertFalse(latest(self.db,NOW+60))

    def test_price(self):
        self.add(ROW)
        direct=[dict(category="cpu",label="12400",price=60000)]
        self.assertIn("+80.00",panel(self.db,direct,NOW))
        self.assertIn("需调参",risks("要固定电压关C"))
        self.assertFalse(risks("功能正常无拆无修"))
