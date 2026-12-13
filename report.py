"""Local snapshot. No remote assets or writable latest pointer."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from html import escape as esc
from statistics import median
from uuid import uuid4
from engine import CN
import time
from offers import panel
from market import analyse, intraday
from picker import build
from catalog import candidates, rotation
from pathlib import Path
from sources import CATEGORIES, ambiguous_offer

CSS="""
*{box-sizing:border-box}body{margin:0;background:#10151c;color:#e5e9f2;font:14px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1200px;margin:auto;padding:32px 22px}header,nav,.line{display:flex;gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap}
h1,h2,h3,p{margin:0}h1{font-size:30px;letter-spacing:-1px}h2{font-size:19px;margin:30px 0 10px}
h3{font-size:15px}small,p,th{color:#a5b4c7;font-size:13px;font-weight:400}
a{color:#accef9;text-decoration:none}a:hover{text-decoration:underline}
strong,.yes{color:#58dcc0}b{font-size:25px;font-weight:600;letter-spacing:-.6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:12px}
article,section,details{border:1px solid #2b3542;background:#171f29;border-radius:12px;overflow:auto}
article,details{padding:16px}.bad{color:#ffc57d}.cost{color:#7defcf;white-space:nowrap;font-weight:600}
nav{justify-content:flex-start;margin:22px 0 10px}button,input{background:#1d2734;color:inherit;border:1px solid #3b4759;padding:8px 14px;border-radius:8px}
button,summary{cursor:pointer}button.active{background:#74e6cd;color:#101922}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #2b3542;text-align:left;padding:11px 13px}
td:first-child{min-width:82px}td.title{min-width:240px}td:last-child{min-width:104px}svg{width:100%;display:block}
details{margin-top:16px}small{display:block}header{border-bottom:1px solid #2b3542;padding-bottom:18px}
[hidden]{display:none}footer{margin:30px 0;color:#8899ae}input{max-width:100%}
"""
JS="""
let category='';
function filter(){
 const q=document.querySelector('input').value.toLowerCase();
 document.querySelectorAll('[data-cat]').forEach(x=>{
 x.hidden=(category && x.dataset.cat!==category)||(x.tagName==='TR'&&!x.textContent.toLowerCase().includes(q));
 });
}
document.querySelector('input').oninput=filter;
document.querySelectorAll('button').forEach(b=>b.onclick=()=>{
 category=b.value;document.querySelectorAll('button').forEach(x=>x.classList.toggle('active',x===b));filter();
});
"""


def date(ts):
    return datetime.fromtimestamp(ts,CN)


def money(v):
    return "—" if v is None else f"¥{v/100:,.2f}"


def aggregate(db,rid,days):
    """One last quote per distinct listing per local date. Keep gaps."""
    end = date(db.execute("SELECT started FROM runs WHERE id=?",(rid,)).fetchone()[0]).date()
    first = end-timedelta(days=days-1)
    since = int(datetime.combine(first,datetime.min.time(),CN).timestamp())
    latest = {}
    for r in db.execute("""SELECT s.*,runs.started FROM samples s JOIN runs ON s.run=runs.id
                         WHERE s.kind='direct' AND s.observed>=? AND s.run<=?
                         AND runs.finished IS NOT NULL ORDER BY s.run""",(since,rid)):
        day = (date(r["started"]).date()-first).days
        if 0<=day<days:
            latest[r["category"],r["label"],day,r["scope"],r["sku"]] = r["price"]
    grouped = defaultdict(list)
    for (cat,group,day,_,_),price in latest.items():
        grouped[cat,group,day].append(price)
    return first,{k:(min(v),median(v),len(v)) for k,v in grouped.items()}


def graph(points, first):
    values = [n for p in points if p for n in p[:2]]
    if not values:
        return '<p>暂无有效样本</p>'
    lo,hi = min(values),max(values)
    span = max(hi-lo,1)
    out=['<svg viewBox="0 0 320 106" role="img" aria-label="每日低价和中位数">']
    for y in [14,45,76]:
        out.append(f'<path d="M8 {y} H312" stroke="#304052"/>')
    for j,color in [(1,"#85aaff"),(0,"#58dcc0")]:
        prev=None
        for i,p in enumerate(points):
            if not p:
                prev=None
                continue
            x=9+302*i/max(1,len(points)-1)
            y=46 if hi==lo else 76-62*(p[j]-lo)/span
            if prev:
                out.append(f'<path d="M{prev} L{x:.1f} {y:.1f}" stroke="{color}" stroke-width="2"/>')
            prev=f"{x:.1f} {y:.1f}"
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"><title>'
                       f'{first+timedelta(days=i)} · 低 {money(p[0])} · 中 {money(p[1])} · {p[2]} 样本</title></circle>')
    last=first+timedelta(days=len(points)-1)
    return "".join(out)+f'<g fill="#a5b4c7" font-size="11"><text x="8" y="99">{first:%m/%d}</text><text x="277" y="99">{last:%m/%d}</text></g></svg>'


def table(rows,lead=False):
    if not rows:
        return '<p>暂无样本</p>'
    heading = "发布原文" if lead else "采样时间"
    out=[f'<section><table><thead><tr><th>分类</th><th>渠道</th><th>金额</th><th>商品与来源 ↗</th><th>{heading}</th></tr></thead><tbody>']
    for r in rows:
        t=r["published"] or date(r["observed"]).strftime("%m-%d %H:%M")
        out.append(f"""<tr data-cat="{r['category']}"><td>{CATEGORIES[r['category']]}</td>
        <td>{esc(r['platform'])}</td><td class="cost">{money(r['price'])}</td>
        <td class="title"><a rel="noreferrer" target="_blank" href="{esc(r['url'])}">{esc(r['title'])}</a>
        <small>{esc(r['label'])} · {esc(r['note'])} · {esc(r['sku'])}</small></td><td>{esc(t)}</td></tr>""")
    return "".join(out)+"</tbody></table></section>"


def compare(rows):
    if not rows:
        return "<p>暂无可比标价</p>"
    out=['<section><table><tr><th>型号 / SKU</th><th>标价</th><th>较上次</th><th>7日均价</th><th>30日中位</th><th>90日最低</th><th>价格分位</th><th>有效天数</th></tr>']
    for r in rows:
        delta = "—" if r["change"] is None else f"{r['change']:+.1f}%"
        rank = "—" if r["percentile"] is None else f"{r['percentile']:.0f}%"
        desc = r["signal"] or ("已达标" if r["reached"] else "")
        out.append(f"""<tr data-cat="{r['category']}"><td><a title="{esc(r['title'])}" href="{esc(r['url'])}" target="_blank" rel="noreferrer">{esc(r['label'])}</a>
        <small>{esc(r['platform'])} · {esc(r['sku'])}</small><strong>{desc}</strong></td>
        <td class="cost">{money(r['price'])}</td><td>{delta}</td><td>{money(r['avg7'])}</td><td>{money(r['median30'])}</td>
        <td>{money(r['min90'])}</td><td>{rank}</td><td>{r['days90']}/90</td></tr>""")
    return "".join(out)+"</table></section>"


def group_summary(cfg, direct):
    expected=defaultdict(int)
    for w in cfg.get("watch",[]):
        expected[w["category"],w["group"]]+=1
    prices=defaultdict(list)
    for r in direct:
        prices[r["category"],r["label"]].append(r["price"])
    groups={}
    for key,count in expected.items():
        items=prices[key]
        groups[key]=(count,len(items),min(items,default=None),
                     median(items) if items else None,max(items,default=None))
    return groups


def lead_panel(leads):
    clear,uncertain=[],[]
    for r in leads:
        label=r["label"]
        # Old batches can have a model label even for a bundle or laptop.
        if (label and "待查" not in label and label!="非普通台式条"
                and not ambiguous_offer(r["category"],r["title"])):
            clear.append(r)
        else:
            uncertain.append(r)
    if not leads:
        return "<p>本轮暂无可统计的促销线索。</p>"
    summary=(f"<p>本轮 {len(leads)} 条线索，其中 <strong>{len(clear)} 条规格明确</strong>"
             f"（{len(clear)/len(leads):.1%}）。按标题识别，排除标记已结束的活动，价格和购买条件仍需核实。</p>")
    if clear:
        summary+=table(clear,True)
    if uncertain:
        summary+=f"<details><summary>规格或购买条件待核实 · {len(uncertain)}</summary>{table(uncertain,True)}</details>"
    return summary


def render(db,rid,cfg,stats=None,groups=None):
    if stats is None:
        stats=analyse(db,rid,cfg)
    if groups is None:
        groups=group_summary(cfg,stats)
    run=db.execute("SELECT * FROM runs WHERE id=?",(rid,)).fetchone()
    days=cfg["settings"]["history_days"]
    first,series=aggregate(db,rid,days)
    data=list(db.execute("SELECT * FROM samples WHERE run=? ORDER BY category,price",(rid,)))
    attempts=list(db.execute("SELECT * FROM attempts WHERE run=?",(rid,)))
    direct=[r for r in data if r["kind"]=="direct"]
    review=[r for r in data if r["kind"]=="review"]
    leads=[r for r in data if r["kind"]=="lead" and "已结束" not in r["title"]]
    ended=[r for r in data if r["kind"]=="lead" and "已结束" in r["title"]]
    state={"ok":"已完成","partial":"部分缺失","failed":"本轮失败"}[run["status"]]
    cards=[]
    for (cat,g),(count,n,low,mid,_) in groups.items():
        pts=[series.get((cat,g,i)) for i in range(days)]
        target=cfg.get("targets",{}).get(g)
        memo=f"目标 ¥{target}" if target else ""
        if target and low is not None and low<=target*100:
            memo+=" · 已达标，核对库存"
        note="暂无本轮标价" if low is None else money(low)
        cards.append(f"""<article data-cat="{cat}"><div class="line"><h3>{esc(g)}</h3><small>{n}/{count} SKU</small></div>
        <div class="line"><b>{note}</b><span style="color:#9dbaff">中位 {money(mid)}</span></div>
        {graph(pts,first)}<small>{CATEGORIES[cat]}　{esc(memo)}</small></article>""")
    health="".join(f"""<tr><td>{esc(r['scope'])}</td><td>{esc(r['task'])}</td>
        <td class="{'yes' if r['state'] in ('OK','EMPTY') else 'bad'}">{esc(r['state'])}</td><td>{r['n']}</td></tr>""" for r in attempts)
    delays="".join(f"<p>{esc(h['scope'])} · {esc(h['state'])} · 北京时间 {date(h['until']):%m-%d %H:%M} 后重试</p>"
                   for h in db.execute("SELECT * FROM health WHERE until>?",(run["finished"],)))
    controls="".join(f'<button value="{k}">{v}</button>' for k,v in CATEGORIES.items())
    stamp=date(run["started"]).strftime("%Y-%m-%d %H:%M")
    msg="" if direct else '<p class="bad">本轮没有有效直采标价，历史点仅供参考。</p>'
    plots=[]
    midnight=int(date(run['started']).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
    ticks, quotes=intraday(db,rid,midnight)
    for cat,label in groups:
        cells=""
        for ident,started in ticks:
            low,n=quotes.get((ident,cat,label),(None,0))
            cells+=f'<td><small>{date(started):%H:%M} · {n}件</small>{money(low)}</td>'
        plots.append(f'<tr data-cat="{cat}"><td>{esc(label)}</td>{cells}</tr>')
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>SiliconWatch · {stamp}</title><style>{CSS}</style><main><header>
    <div><strong>SILICON / WATCH</strong><h1>硬件报价观察</h1></div><div>{stamp} 北京时间 · #{rid} · {state}
    <p>本轮直采 {len(direct)}/{len(cfg.get('watch',[]))}　促销线索 {len(leads)}　待复核 {len(review)}</p></div></header>
    <nav><button class="active" value="">全部</button>{controls}<input type="search" placeholder="筛选明细 / 型号 / SKU" aria-label="搜索明细"></nav>
    {msg}<h2>本轮公开标价</h2><p>单品页样本，不含运费。库存、地区及结算价未确认。样本少时请直接核对商品。</p>
    <p>近 {days} 天 · 每个 SKU 每日末次观测　<strong>● 最低</strong>　<span style="color:#9dbaff">● 中位</span>　缺采断线，悬停看数值</p>
    <div class="grid" style="margin-top:14px">{''.join(cards)}</div>
    <details {'open' if state!='已完成' else ''}><summary>采集状态 · {len(attempts)} 项</summary>{delays}<table>{health}</table></details>
    <details open><summary>今日各批次最低标价 · 最近 8 次</summary><table>{''.join(plots)}</table></details>
    <h2>单品走势 · {sum(bool(r['signal']) for r in stats)} 条提醒</h2>
    <p>按同一 SKU 比较。历史指标使用此前完整自然日的每日末次采样，未采样日跳过。30 日中位至少需 3 天，90 日分位至少需 7 天，分位越低价格越靠近低位。</p>
    {compare(stats)}
    {panel(db,direct,int(time.time()))}
    <h2>固定商品</h2>{table(direct)}
    <h2>待复核</h2>{table(review)}
    <h2>慢慢买 · 本轮促销线索</h2><p>原文可能含会员、起价、限时或历史促销。未计入上方统计。仅发现批次更新。</p>
    {lead_panel(leads)}<details><summary>已结束的活动 · {len(ended)}</summary>{table(ended,True)}</details><footer>SiliconWatch　/　个人采购观察 · 点击标题回原页</footer></main><script>{JS}</script></html>"""


def safe(s):
    return "'"+s if isinstance(s,str) and s.lstrip().startswith(("=","+","-","@")) else s


def export(root,db,rid,cfg):
    out=root/"reports"
    out.mkdir(exist_ok=True)
    base=f"{rid:08d}-{uuid4().hex[:8]}"
    stats=analyse(db,rid,cfg)
    groups=group_summary(cfg,stats)
    content=render(db,rid,cfg,stats,groups)
    root_dir=Path(__file__).resolve().parent
    group_file=base+"-groups.csv"
    with (out/group_file).open("x",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f)
        writer.writerow(["run","category","label","expected_count","sample_count","min_fen","median_fen","max_fen"])
        for (cat,label),values in groups.items():
            writer.writerow([rid,safe(cat),safe(label),*values])
    links=[f'<a href="{group_file}" download>分组汇总 CSV ↓</a>']
    for suffix,title,items in [
        ("budget","选件与预算",stats),
        ("candidates","候选商品",candidates(db,rotation(cfg,root_dir,"full")))
    ]:
        if not items:
            continue
        filename=f"{base}-{suffix}.html"
        with (out/filename).open("x",encoding="utf-8") as f:
            f.write(build(title,items,suffix=="candidates"))
        links.append(f'<a href="{filename}">{title} ↗</a>')
    content=content.replace("<nav>","<nav>"+"".join(links),1)
    if stats:
        with (out/(base+"-trends.csv")).open("x",newline="",encoding="utf-8-sig") as f:
            writer=csv.writer(f)
            writer.writerow(["sku","platform","label","price_fen","previous_fen","change_pct","avg7_fen",
                             "median30_fen","min90_fen","percentile","days90","signal","url"])
            for r in stats:
                writer.writerow([safe(r[k]) for k in ("sku","platform","label","price","previous","change",
                                "avg7","median30","min90","percentile","days90","signal","url")])
    with (out/(base+".csv")).open("x",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f)
        rows=db.execute("SELECT * FROM samples WHERE run=? ORDER BY kind,category,price",(rid,))
        writer.writerow(["price_fen" if c[0]=="price" else c[0] for c in rows.description])
        writer.writerows([safe(v) for v in r] for r in rows)
    path=out/(base+".html")
    with path.open("x",encoding="utf-8") as f:
        f.write(content)
    return path
