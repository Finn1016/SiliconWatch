"""SKU-level price signals. One equally weighted closing price per previous local day."""
from collections import defaultdict
from statistics import mean, median


def metrics(current, history, target=None):
    # history is a sequence of (age in calendar days, observed price), newest first.
    days = {}
    low = current
    for age, value in history:
        low = min(low,value)
        if 1 <= age <= 90:
            days.setdefault(age, value)
    previous = history[0][1] if history else None
    week = [v for age,v in days.items() if age <= 7]
    month = [v for age,v in days.items() if age <= 30]
    baseline = median(month) if len(month)>=3 else None
    rank = None
    if len(days)>=7:
        rank = 100*sum((current>v)+0.5*(current==v) for v in days.values())/len(days)
    at_target = target is not None and current <= target
    alert = ""
    if at_target and (previous is None or previous>target):
        alert = "首次达标" if previous is None else "下穿目标"
    elif len(days)>=7 and current < min(days.values()) and (previous is None or current < previous):
        alert = "低于近90日收盘"
    if baseline and current < baseline*0.5:
        alert = "异常低价待复核"
    return dict(previous=previous, change=None if not previous else 100*(current/previous-1),
                avg7=mean(week) if week else None, median30=baseline, days90=len(days),
                min90=min(days.values(),default=None), percentile=rank, low=low,
                target=target, reached=at_target, signal=alert)


def analyse(db,rid,cfg):
    today = (db.execute("SELECT started FROM runs WHERE id=?",(rid,)).fetchone()[0]+28800)//86400
    rows = list(db.execute("SELECT * FROM samples WHERE run=? AND kind='direct'",(rid,)))
    hist = defaultdict(list)
    # A bounded lookup for each current SKU, including one older point for prior-price changes.
    for r in rows:
        key = r["scope"],r["sku"]
        points = db.execute("""SELECT r.started,s.price FROM samples s JOIN runs r ON r.id=s.run
            WHERE s.scope=? AND s.sku=? AND s.run<? AND s.kind='direct' AND r.finished IS NOT NULL
            ORDER BY s.run DESC""",(*key,rid))
        for started,price in points:
            age=today-(started+28800)//86400
            if age>90 and hist[key]:
                break
            hist[key].append((age,price))
    result=[]
    for r in rows:
        target=cfg.get("targets",{}).get(r["label"])
        stats=metrics(r["price"],hist[r["scope"],r["sku"]],round(target*100) if target else None)
        result.append(dict(r,**stats))
    return sorted(result,key=lambda r:(not r["signal"],not r["reached"],
                                       r["change"] or 0,r["category"],r["price"]))


def intraday(db,rid,midnight):
    ticks = list(db.execute("""SELECT id,started FROM runs WHERE id<=? AND finished IS NOT NULL
                                AND started>=? ORDER BY id DESC LIMIT 8""",(rid,midnight)))
    groups = {}
    if ticks:
        for r in db.execute("""SELECT run,category,label,MIN(price),COUNT(*) FROM samples
                              WHERE run BETWEEN ? AND ? AND kind='direct'
                              GROUP BY run,category,label""",(ticks[-1][0],rid)):
            groups[r[0],r[1],r[2]] = r[3],r[4]
    return ticks[::-1],groups
