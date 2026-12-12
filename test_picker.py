import unittest
from picker import build
from test_watch import NOW, fetch


class Picker(unittest.TestCase):
    def test_candidate(self):
        doc=build("搜索",[dict(fetch(None)[0],seen=NOW)],True)
        self.assertIn("待核验",doc)
        self.assertNotIn('aria-label="数量"',doc)

    def test_budget(self):
        item=dict(fetch(None)[0],observed=NOW,title="<b>报价</b>")
        doc=build("预算",[item])
        self.assertIn('data-price="109990"',doc)
        self.assertIn('&lt;b&gt;报价&lt;/b&gt;',doc)
        self.assertNotIn('<b>报价</b>',doc)
