"""Public HTML adapters. One request per watch, no browser or credentials."""
import json
import re
import unicodedata
from decimal import Decimal
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlencode

CATEGORIES = dict(ram="内存", cpu="处理器", gpu="显卡", board="主板", ssd="固态")
SEARCH = "https://s.manmanbuy.com/pc/search/result?"
BLOCK = r"验证码验证|请完成验证|安全验证后|请先通过验证|京东验证|滑动滑块|访问过于频繁|访问被拒绝"
BAD = r"定金|订金|租赁|故障|维修服务|仅包装|空盒|散热器|以旧换新|二手|翻新|拆机|预售|补差价|以选择型号为准"


class Issue(Exception):
    def __init__(self, state, wait=0):
        self.state, self.wait = state, wait
        super().__init__(state)


def norm(s):
    return ' '.join(unicodedata.normalize("NFKC", s).split())


def fen(s):
    s = str(s).strip()
    if not re.fullmatch(r"(?:\d{1,7}|\d{1,3}(?:,\d{3}){1,2})(?:\.\d{1,2})?", s):
        raise Issue("PRICE_HIDDEN")
    value = int(Decimal(s.replace(",", "")) * 100)
    if value < 1:
        raise Issue("PRICE_HIDDEN")
    return value


class Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attr, self.content = tag, dict(attrs), []

    def nodes(self, cls=""):
        for n in self.content:
            if isinstance(n, Node):
                if not cls or any(c == cls or c.startswith(cls+"__")
                                  for c in (n.attr.get("class") or "").split()):
                    yield n
                yield from n.nodes(cls)

    def text(self, raw=False):
        if self.tag in ("script","style") and not raw:
            return ""
        return "".join(n.text(raw) if isinstance(n, Node) else n for n in self.content)

    def one(self, cls):
        nodes = list(self.nodes(cls))
        if len(nodes) != 1:
            raise Issue("PARSE_CHANGED")
        return nodes[0]


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.root = Node("root")
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs)
        self.stack[-1].content.append(n)
        if tag not in "area base br col embed hr img input link meta param source track wbr".split():
            if len(self.stack) > 160:
                raise Issue("PARSE_CHANGED")
            self.stack.append(n)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].content.append(Node(tag, attrs))

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag:
                self.stack = self.stack[:i]
                break

    def handle_data(self, data):
        self.stack[-1].content.append(data)


def page(html):
    dom = Page(html).root
    text = norm(dom.text())
    if re.search(r"eportal|校园网认证|上网认证系统", text[:600], re.I):
        raise Issue("NETWORK_AUTH")
    if re.search(BLOCK, text[:800], re.I):
        raise Issue("VERIFY")
    if re.search("需要登录才能访问|请先登录后查看|登录后才可访问", text):
        raise Issue("LOGIN")
    return dom


def jd(dom):
    name = norm(dom.one("sku-name-title").text())
    sku = dom.one("J-follow").attr.get("data-id", "")
    if not sku or not sku.isdigit():
        raise Issue("PARSE_CHANGED")
    price = dom.one("price-seo").one("price-box").one("value").text()
    return name, sku, fen(price)


def linked(dom):
    """Only one unambiguous Product and one plain CNY Offer, no aggregate ranges."""
    products = []
    for n in dom.nodes():
        if n.tag == "script" and n.attr.get("type") == "application/ld+json":
            obj = json.loads(n.text(True))
            for x in obj if isinstance(obj, list) else [obj]:
                if isinstance(x, dict):
                    products.extend(p for p in x.get("@graph", [x])
                                    if isinstance(p, dict) and p.get("@type") == "Product")
    if len(products) != 1:
        raise Issue("PARSE_CHANGED")
    p = products[0]
    o = p.get("offers")
    if isinstance(o, list) and len(o) == 1:
        o = o[0]
    if not isinstance(o, dict) or o.get("@type") != "Offer" or o.get("priceCurrency") != "CNY":
        raise Issue("NO_OFFER")
    if str(o.get("availability","")).split("/")[-1] != "InStock":
        raise Issue("NO_STOCK_CONFIRMATION")
    if not p.get("sku") or not p.get("name"):
        raise Issue("PARSE_CHANGED")
    return norm(p["name"]), str(p["sku"]), fen(o.get("price"))


def fixed(dom, w):
    host = urlsplit(w["url"]).hostname
    name, sku, price = jd(dom) if host == "item.jd.com" else linked(dom)
    ok = re.search(w["match"], name, re.I) and not re.search(BAD, name)
    if w.get("sku") and str(w["sku"]) != sku:
        ok = False
    return [dict(category=w["category"], label=w["group"], platform="京东" if host=="item.jd.com" else host,
                 sku=sku, title=name, price=price, url=w["url"], published="",
                 kind="direct" if ok else "review", note="公开标价" if ok else "规格或 SKU 需复核")]


def ambiguous_offer(cat, title):
    if re.search(r"整机|主机|笔记本电脑|游戏本|板U|主板套装|主板\s*CPU|CPU\s*主板|主板\+|\+.*主板",title,re.I):
        return True
    if cat=="cpu":
        return bool(re.search(r"\d{4,5}[A-Z]{0,3}\s*[/、]\s*(?:I[3579][ -]?)?\d{4,5}",title,re.I))
    return False


def classify(cat, title):
    """Search results stay leads even when the title appears unambiguous."""
    t = norm(title).upper()
    if re.search(BAD,t) or ambiguous_offer(cat,t):
        return "条件或品相待查"
    if cat == "ram":
        if re.search(r"笔记本|SO-?DIMM|RDIMM|服务器|ECC|REG", re.sub(r"非ECC|NON[- ]?ECC","",t)):
            return "非普通台式条"
        clocks = set(re.findall(r"(?<!\d)(2133|2400|2666|2933|3000|3200|3600|4000)(?!\d)",t))
        sizes = re.findall(r"(?<!\d)(\d{1,3})\s*GB?\s*[X×*]\s*2(?!\d)|(?<!\d)2\s*[X×*]\s*(\d{1,3})\s*GB?",t)
        if len(clocks)==len(sizes)==1 and re.search(r"DDR\s*4", t) and "DDR5" not in t:
            return f"DDR4 {clocks.pop()} {''.join(sizes[0])}G×2"
        return "根数或频率待查"
    pattern = {
        "gpu": r"(?:RTX|RX)\s*\d{4}\s*(?:TI|XT|SUPER)?(?:\s+SUPER)?",
        "cpu": r"I[3579][ -]?\d{4,5}[A-Z]{0,3}|(?:RYZEN|锐龙)\s*[3579]?\s*\d{4}[A-Z0-9]*",
        "board": r"[BHZXA]\d{3}[A-Z]*[- ]?[A-Z]*",
        "ssd": r"(?:SN|PM|P|KC|NM|GM)\d{3,4}[A-Z]*|\d{3,4}\s*(?:PRO|EVO)",
    }[cat]
    found = set(x.strip() for x in re.findall(pattern,t))
    extra = {"gpu":r"(?<!\d)(?:6|8|10|12|16|20|24|32)\s*GB?",
             "ssd":r"(?<!\d)\d{1,4}\s*(?:TB|GB|T(?![A-Z]))",
             "cpu":r"盒装|散片","board":r"DDR[45]|D[45]"}[cat]
    variants = set(re.findall(extra,t))
    if len(found)==1 and len(variants)==1:
        return found.pop()+" "+variants.pop()
    return "规格待查"


def deals(dom, w):
    cards = list(dom.nodes("DiscountItemPC_itemContent"))
    if not cards:
        if re.search("没有找到相关的内容|没有符合条件的爆料",dom.text()):
            return []
        raise Issue("PARSE_CHANGED")
    rows = []
    for c in cards:
        def field(k):
            return c.one("DiscountItemPC_item"+k)
        try:
            title = norm(field("Title").text())
            offer = norm(field("SubTitle").text())
            mall = norm(field("Mall").text())
            issued = norm(field("Time").text())
            urls = {a.attr.get("href","") for k in ("Title","SubTitle")
                    for a in field(k).nodes() if a.tag=="a"}
            if len(urls)!=1:
                continue
            url = urls.pop()
            ident = re.fullmatch(r"https://cu\.manmanbuy\.com/discuxiao_(\d+)\.aspx",url)
            amount = re.match(r"^([\d,.]+)元", offer)
            if not ident or not amount or not title or not mall or not issued:
                continue
            rows.append(dict(category=w["category"], label=classify(w["category"],title),
                             sku=ident[1], platform=mall, price=fen(amount[1]), title=title,
                             kind="lead", note=offer, published=issued, url=url))
        except Issue:
            continue
    if not rows:
        raise Issue("PARSE_CHANGED")
    return rows


def jobs(cfg, discover):
    for w in cfg.get("watch",[]):
        yield dict(w, scope=urlsplit(w["url"]).hostname, key=w["group"])
    if discover:
        for cat, terms in cfg.get("search",{}).items():
            for term in terms:
                yield dict(category=cat, key=term, scope="s.manmanbuy.com", search=True,
                           url=SEARCH+urlencode(dict(keyword=term,c="discount",orderby="new")))
