import contextlib
import io
import json
import unittest
from datetime import datetime
from email.utils import formatdate
from unittest.mock import Mock

from engine import collect, connect, gate, retry_seconds, CN, Fetch
from sources import page, deals, fixed, classify, fen, Issue
from report import aggregate, render, safe


ITEM = dict(group="内存 32G", category="ram",sku="123",match="16GBx2",
            url="https://item.jd.com/product/example.html")
CFG = {"watch":[ITEM],"settings":{"history_days":30}}
HTML = """<div class="price">¥1</div>
<div class="sku-name-title">DDR4 3200 16GBx2</div>
<span class="J-follow" data-id="123"></span>
<div class="price-seo"><div class="price-box"><div class="value">1,099.90</div></div></div>"""
NOW=int(datetime(2026,12,12,8,tzinfo=CN).timestamp())


def promo(title,price,site):
    fields=dict(Title=title,SubTitle=price,Time="12-11 22:17",Mall=site)
    return '<div class="DiscountItemPC_itemContent__test">'+''.join(
        f'<div class="DiscountItemPC_item{k}__123"><a href="https://cu.manmanbuy.com/discuxiao_123.aspx">{v}</a></div>'
        for k,v in fields.items() if v)+'</div>'


def fetch(_):
    return fixed(page(HTML), ITEM)


class Checks(unittest.TestCase):
    def setUp(self):
        self.db=connect(":memory:")
        self.addCleanup(self.db.close)

    def run_batch(self, at=NOW, func=fetch, cfg=CFG):
        with contextlib.redirect_stdout(io.StringIO()):
            return collect(self.db,cfg,True,func,lambda:at)

    def test_main_sku_price_only(self):
        self.assertEqual(fetch(None)[0]["price"],109990)

    def test_no_ambiguous_prices(self):
        for p in ["4??9","100起","-9","32.000","NaN","0","1,23"]:
            with self.assertRaises(Issue):
                fen(p)

    def test_variant_change(self):
        for w in (dict(ITEM,sku="456"),dict(ITEM,match="3600")):
            self.assertEqual(fixed(page(HTML),w)[0]["kind"],"review")

    def test_structured(self):
        product={"@type":"Product","sku":"123","name":"16GBx2","offers":{
            "@type":"Offer","availability":"https://schema.org/InStock","priceCurrency":"CNY","price":299}}
        def sample():
            return fixed(page('<script type="application/ld+json">'+json.dumps(product)+'</script>'),
                         dict(ITEM,url="https://example.org/ram"))[0]
        self.assertEqual(sample()["price"],29900)
        product["offers"]["availability"]="OutOfStock"
        with self.assertRaises(Issue):
            sample()

    def test_no_cross_card(self):
        a=promo("套条","199元","")+promo("单条","399元起","天猫")
        rows=deals(page(a),ITEM)
        self.assertEqual([(x["price"],x["kind"]) for x in rows],[(39900,"lead")])

    def test_normalization(self):
        for title in ["DDR4 3200MHz 16GB×2 非ECC","DDR4 2×16GB 3200"]:
            self.assertEqual(classify("ram",title),"DDR4 3200 16G×2")
        for title in ["DDR4 3200 3600 16GBx2","DDR4 3200 32GB单条","DDR4 ECC 3200 16GBx2"]:
            self.assertNotEqual(classify("ram",title),"DDR4 3200 16G×2")

    def test_challenges(self):
        for t in ["京东验证","需要登录才能访问","eportal"]:
            with self.assertRaises(Issue):
                page(t+HTML)

    def test_empty_vs_template(self):
        self.assertEqual(deals(page("没有符合条件的爆料"),ITEM),[])
        with self.assertRaises(Issue):
            deals(page("导航"),ITEM)

    def test_headers(self):
        self.assertEqual(retry_seconds("35",NOW),35)
        self.assertEqual(retry_seconds(formatdate(NOW+50,usegmt=True),NOW),51)
        for code in [403,401,429,503,302]:
            with self.assertRaises(Issue):
                gate(code,{},NOW)

    def test_robots(self):
        f=Fetch(2)
        f.get=Mock(return_value="User-agent: *\nDisallow: /product/")
        with self.assertRaisesRegex(Issue,"ROBOTS_DENIED"):
            f(dict(ITEM,scope="item.jd.com"))
        self.assertEqual(f.get.call_count,1)

    def test_breaker_survives_next_run(self):
        bad=Mock(side_effect=Issue("RATE_LIMIT",72000))
        self.run_batch(NOW,bad,dict(CFG,watch=[ITEM,ITEM]))
        self.run_batch(NOW+30000,bad)
        self.assertEqual(bad.call_count,1)
        self.run_batch(NOW+74000,bad)
        self.assertEqual(bad.call_count,2)

    def test_network_auth_global(self):
        f=Mock(side_effect=Issue("NETWORK_AUTH"))
        self.run_batch(NOW,f,dict(CFG,search={"ram":["DDR4"]}))
        self.assertEqual(f.call_count,1)

    def test_per_domain(self):
        f=Mock(side_effect=[Issue("DENIED"),[]])
        rid,s=self.run_batch(NOW,f,dict(CFG,search={"ram":["DDR4"]}))
        self.assertEqual((f.call_count,s),(2,"partial"))

    def test_failed_and_empty(self):
        rid,s=self.run_batch(func=Mock(side_effect=Issue("VERIFY")))
        self.assertEqual(s,"failed")
        self.assertIn("暂无本轮标价",render(self.db,rid,CFG))

    def test_past_not_current(self):
        self.run_batch()
        rid,_=self.run_batch(NOW+86400,lambda w:[])
        doc=render(self.db,rid,CFG)
        self.assertIn("暂无本轮标价",doc)
        self.assertNotIn('class="title"',doc)
        self.assertIn("1,099.90",doc)

    def test_last_daily_observation_and_window(self):
        self.run_batch(NOW-30*86400)
        self.run_batch()
        rid,_=self.run_batch(NOW+240,lambda w:[dict(fetch(w)[0],price=120000)])
        self.assertEqual(list(aggregate(self.db,rid,30)[1].values()),[(120000,120000,1)])

    def test_repeated_hits(self):
        self.run_batch(cfg=dict(CFG,watch=[ITEM,dict(ITEM,group="别名")]))
        self.assertEqual(self.db.execute("SELECT count(*) FROM samples").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM hits").fetchone()[0],2)

    def test_conflicting_observations(self):
        self.run_batch(func=lambda w:[fetch(w)[0],dict(fetch(w)[0],price=199)])
        self.assertEqual(self.db.execute("SELECT kind FROM samples").fetchone()[0],"review")

    def test_untrusted_text(self):
        rid,_=self.run_batch(func=lambda w:[dict(fetch(w)[0],title="<script>evil</script>")])
        self.assertNotIn("<script>evil",render(self.db,rid,CFG))
        self.assertTrue(safe(" =1+2").startswith("'"))


if __name__=="__main__":
    unittest.main()
