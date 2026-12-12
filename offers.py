"""Independent price book for user-supplied marketplace exports, including used items."""
import csv
import re
import time
from datetime import datetime
from html import escape
from urllib.parse import urlsplit

from engine import CN
from sources import CATEGORIES, Issue, fen

FIELDS = "observed,platform,id,category,group,condition,price,shipping,title,url".split(",")
FLAGS = {
    "需调参":r"加压|偏移电压|固定电压|关C|缩缸|降频才|关核",
    "故障或缺件":r"故障|点不亮|不通电|坏道|掉电容|掉件|断扣|断针|蓝屏|花屏|维修过|修过|缺件|卡扣断",
    "交易条件":r"不退不换|不包好|运费到付|仅自提|无售后|不包退|定金|租赁",
    "特殊版本":r"工程样品|工程版|矿卡|(?<![a-z])(es|qs)版",
}


def risks(title):
    return "、".join(k for k,regex in FLAGS.items() if re.search(regex,title,re.I))


def prepare(db):
    db.execute("""CREATE TABLE IF NOT EXISTS offers(
      observed INTEGER, platform TEXT, listing TEXT, category TEXT, label TEXT,
      condition TEXT, price INTEGER, shipping INTEGER, title TEXT, url TEXT,
      PRIMARY KEY(platform,listing,observed))""")
    db.execute("CREATE INDEX IF NOT EXISTS offers_time ON offers(observed)")


def ingest(db, src, now=None):
    now = int(time.time()) if now is None else now
    prepare(db)
    reader=csv.DictReader(src)
    if reader.fieldnames!=FIELDS:
        raise ValueError("请使用 offers-template.csv 的表头")
    count=0
    with db:
        for r in reader:
            try:
                when,platform,ident,cat,label,cond,price,ship,title,url=[r[k].strip() for k in FIELDS]
                ts=int(datetime.strptime(when,"%Y-%m-%d %H:%M").replace(tzinfo=CN).timestamp())
                if ts>now or cat not in CATEGORIES or cond not in ("new","used","defect","sold","off"):
                    raise ValueError("时间、品类或成色不正确")
                if not all((platform,ident,label,title)) or urlsplit(url).scheme!="https" or not urlsplit(url).hostname:
                    raise ValueError("缺少商品信息或 HTTPS 链接")
                shipping = None if not ship else (0 if ship in ("0","0.00","0.0") else fen(ship))
                values=(ts,platform,ident,cat,label,cond,fen(price),shipping,title,url)
            except (Issue,ValueError,AttributeError) as exc:
                raise ValueError(f"CSV 第 {reader.line_num} 行无效 · {exc}") from exc
            added=db.execute("INSERT OR IGNORE INTO offers VALUES(?,?,?,?,?,?,?,?,?,?)",values).rowcount
            if not added:
                old=db.execute("SELECT * FROM offers WHERE platform=? AND listing=? AND observed=?",
                               (platform,ident,ts)).fetchone()
                if tuple(old)!=values:
                    raise ValueError(f"CSV 第 {reader.line_num} 行同一时间的报价冲突")
            count+=added
    return count


def latest(db,now):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='offers'").fetchone():
        return []
    rows=db.execute("""WITH recent AS (
        SELECT *,ROW_NUMBER() OVER(PARTITION BY platform,listing ORDER BY observed DESC) AS rn
        FROM offers WHERE observed BETWEEN ? AND ?)
        SELECT * FROM recent WHERE rn=1 AND condition NOT IN ('off','sold')
        ORDER BY price+coalesce(shipping,0)""",(now-86400,now))
    return list(rows)


def panel(db,direct,now):
    rows=latest(db,now)
    if not rows:
        return ""
    lows={}
    for r in direct:
        key=r["category"],r["label"]
        lows[key]=min(lows.get(key,r["price"]),r["price"])
    html=["<h2>我的报价簿 · 近 24 小时</h2><p>导入记录与直采分开。差额 = 同组直采最低标价 − 导入含运价，不含新品运费。风险标签仅按描述提示。</p>",
          "<section><table><tr><th>来源</th><th>商品</th><th>含运价</th><th>差额</th><th>记录时间</th></tr>"]
    for r in rows:
        notes=risks(r["title"])
        total=None if r["shipping"] is None else r["price"]+r["shipping"]
        low=lows.get((r["category"],r["label"]))
        diff="—" if not low or notes or not total or r["condition"]=="defect" else f"{(low-total)/100:+.2f}"
        value=f"¥{total/100:,.2f}" if total else f"¥{r['price']/100:.2f} + 运费待查"
        condition={"new":"新品","used":"二手","defect":"瑕疵"}[r["condition"]]
        html.append(f"""<tr data-cat="{r['category']}"><td>{escape(r['platform'])} · {condition}</td>
        <td><a href="{escape(r['url'])}" target="_blank" rel="noreferrer">{escape(r['title'])}</a>
        <small>{escape(r['label'])}</small><span class="bad">{notes}</span></td><td>{value}</td><td>{diff}</td>
        <td>{datetime.fromtimestamp(r['observed'],CN):%m-%d %H:%M}</td></tr>""")
    return "".join(html)+"</table></section>"
