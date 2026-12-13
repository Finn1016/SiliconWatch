from io import StringIO
from unittest import TestCase
from unittest.mock import patch, Mock

from sources import classify
from main import log_peak
from report import group_summary, lead_panel


class Reporting(TestCase):
    def test_prices_and_coverage(self):
        cfg={"watch":[dict(category=cat,group="A") for cat in ("ram","ram","ram","cpu")]}
        rows=[dict(category="ram",label="A",price=p) for p in (301,100)]
        groups=group_summary(cfg,rows)
        self.assertEqual(groups["ram","A"],(3,2,100,200.5,301))
        self.assertEqual(groups["cpu","A"],(1,0,None,None,None))

    @patch("report.table",return_value="")
    def test_lead_quality(self,table):
        rows=[dict(label=s,category="gpu",title="显卡") for s in ("规格待查","RTX 5060 8GB","非普通台式条",
                                      "条件或品相待查","根数或频率待查")]
        html=lead_panel(rows)
        self.assertIn("1 条规格明确",html)
        self.assertIn("20.0%",html)
        self.assertEqual(table.call_args_list[0].args[0],[rows[1]])
        self.assertNotIn("%",lead_panel([]))

    @patch("report.table",return_value="")
    def test_old_ambiguous_labels(self,table):
        for cat,title,label in [
            ("gpu","游戏本 RTX5070Ti 32G+2T","RTX5070TI 32G"),
            ("gpu","AMD主机 RTX5060 16G+512G","RTX5060 16G"),
            ("board","技嘉主板CPU套装 B760M DDR4 + i5-12600KF","B760M DDR4"),
            ("cpu","盒装CPU12600KF/14600KF/12400F i5 12600KF","I5 12600KF 盒装"),
        ]:
            self.assertEqual(classify(cat,title),"条件或品相待查")
            html=lead_panel([dict(category=cat,title=title,label=label)])
            self.assertIn("0 条规格明确",html)
        self.assertEqual(classify("gpu","RTX 5060 Ti 16GB 显卡"),"RTX 5060 TI 16GB")

    def test_linux_peak_log(self):
        resource=Mock()
        resource.getrusage.return_value.ru_maxrss=12345
        with patch.dict("sys.modules",resource=resource), patch("sys.stderr",new_callable=StringIO) as stderr:
            log_peak()
        resource.getrusage.assert_called_once_with(resource.RUSAGE_SELF)
        self.assertEqual(stderr.getvalue(),"peak_rss_kib=12345\n")
