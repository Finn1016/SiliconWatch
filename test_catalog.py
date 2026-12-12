import unittest
from unittest.mock import Mock
from catalog import related,category, inspect_product, candidates
from sources import page
from engine import connect
from test_watch import HTML, NOW, ITEM


class CatalogTests(unittest.TestCase):
    def test_filters(self):
        self.assertIsNone(category("RTX 4090 显卡支架"))
        self.assertIsNone(category("SSD硬盘盒"))
        self.assertEqual(category("华硕 B760M DDR4 主板 适用i5-12400"),"board")
        self.assertEqual(category("AMD 锐龙 R5 9600X"),"cpu")

    def test_candidates(self):
        node = page('<a class="youLikeItem" href="//item.jd.com/product/key.html"><h5>SSD 1TB</h5></a>')
        url,cat,title = next(related(node))
        self.assertEqual(cat,"ssd")
        db=connect(":memory:")
        self.addCleanup(db.close)
        db.execute("INSERT INTO candidates VALUES(?,?,?,?)",(url,cat,title,NOW))
        self.assertEqual(len(candidates(db,{})),1)
        self.assertFalse(candidates(db,dict(watch=[dict(url=url)])))

    def test_inspect(self):
        db=connect(":memory:")
        self.addCleanup(db.close)
        fetch=Mock()
        fetch.document.return_value=page(HTML)
        self.assertEqual(inspect_product(db,{},ITEM["url"],fetch,NOW)[1],"123")
        with self.assertRaises(ValueError):
            inspect_product(db,dict(watch=[ITEM]),ITEM["url"],fetch,NOW)
