"""Discover candidate links from pages already fetched. Only approved SKUs enter price history."""
import json
import re
from urllib.parse import urlsplit

from sources import CATEGORIES, norm

PATTERNS = {
    "gpu": r"(?:RTX|GTX|RX)\s*\d{4}|ARC\s*[AB]\d{3}",
    "board": r"[BHZXA]\d{3}[IM-]?\b|[BHZXA]\d{3}M",
    "ssd": r"SSD|固态硬盘|NVME",
    "ram": r"DDR[345]|内存条",
    "cpu": r"i[3579][ -]?\d{4,5}|锐龙|Ryzen|Ultra\s*[579]",
}
EXCLUDE = r"主机|整机|笔记本电脑|准系统|板U|主板套装|转接|风扇|供电线|支架|硬盘盒|散热器|维修|水冷|硅脂|空盒|背板|主板.*\+|\+.*主板|工控机|机箱|显卡坞|延长线"


def category(title):
    if re.search(EXCLUDE, title, re.I):
        return None
    if "主板" in title and re.search(PATTERNS["board"],title,re.I):
        return "board"
    if "显卡" in title and re.search(PATTERNS["gpu"],title,re.I):
        return "gpu"
    for cat in ("ssd","ram","cpu"):
        if re.search(PATTERNS[cat],title,re.I):
            return cat


def related(dom):
    for node in dom.nodes("youLikeItem"):
        url = node.attr.get("href") or ""
        if not re.fullmatch(r"//item\.jd\.com/product/[\w-]+\.html",url):
            continue
        title = next((norm(n.attr.get("title") or n.text()) for n in node.nodes() if n.tag=="h5"),"")
        cat = category(title)
        if cat:
            yield ("https:"+url,cat,title)


def candidates(db,cfg):
    watched = {w["url"] for w in cfg.get("watch",[])}
    return [r for r in db.execute("SELECT * FROM candidates ORDER BY seen DESC, url")
            if r["url"] not in watched]


def local_items(path):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(path.glob("*.json"))]


def subscribe(data, url, cat, group, name, sku):
    """A normalized title match rejects silent changes until the owner reviews them."""
    if not group.strip() or cat not in CATEGORIES or not sku.isdigit():
        raise ValueError("需要品类、可比组和数字 SKU")
    path = data/"subscriptions"
    path.mkdir(exist_ok=True)
    item = dict(url=url,category=cat,group=group,sku=sku,match=re.escape(name))
    dest = path/(sku+".json")
    with dest.open("x",encoding="utf-8") as out:
        json.dump(item,out,ensure_ascii=False,indent=2)
    return dest


def inspect_product(db, cfg, url, fetch, now):
    from sources import jd
    if not re.fullmatch(r"https://item\.jd\.com/product/[\w-]+\.html",url):
        raise ValueError("请输入京东公开商品详情页 https://item.jd.com/product/….html")
    host = urlsplit(url).hostname
    block = db.execute("SELECT state FROM health WHERE scope IN (?, '*') AND until>?",(host,now)).fetchone()
    if block:
        raise ValueError("来源冷却中 "+block[0])
    title,sku,price = jd(fetch.document(dict(scope=host,url=url)))
    if any(str(w["sku"])==sku and urlsplit(w["url"]).hostname==host for w in cfg.get("watch",[])):
        raise ValueError("已在追踪清单中")
    return title,sku,price


def rotation(cfg, base, mode, hour, urls=None):
    """Distribute whole comparison groups across four slots, not individual offers."""
    import csv
    if mode == "core":
        return cfg
    current = list(cfg.get("watch",[]))
    pinned = {(w["category"],w["group"]) for w in current}
    seen = {(urlsplit(w["url"]).hostname,str(w["sku"])) for w in current}
    groups = {}
    with (base/"catalog.tsv").open(encoding="utf-8",newline="") as src:
        for rec in csv.DictReader(src,delimiter="\t"):
            if ("item.jd.com",rec["sku"]) in seen:
                continue
            seen.add(("item.jd.com",rec["sku"]))
            rec["match"] = re.escape(rec.pop("anchor").strip())
            groups.setdefault((rec["category"],rec["group"]),[]).append(rec)
    bins = [0]*4
    slot = sum(hour >= t for t in (14,20,23))
    for key,items in sorted(groups.items(),key=lambda kv:-len(kv[1])):
        chosen = bins.index(min(bins))
        if key not in pinned:
            bins[chosen]+=len(items)
        if urls is not None:
            current.extend(w for w in items if w["url"] in urls)
        elif mode=="full" or key in pinned or slot==chosen:
            current.extend(items)
    if urls is not None:
        current=[w for w in current if w["url"] in urls]
    return dict(cfg,watch=current)
