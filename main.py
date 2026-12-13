"""SiliconWatch CLI, Python 3.11+."""
import argparse
import atexit
from bisect import bisect_right
import contextlib
import os
from pathlib import Path
import re
import sys
import tomllib
from datetime import datetime, time
from urllib.parse import urlsplit

from engine import CN, connect, collect, Fetch
from sources import CATEGORIES, jobs
from report import export
from offers import ingest
from alerts import notify
from delivery import bundle
from catalog import rotation, candidates, inspect_product, local_items, subscribe
from sources import Issue

ROOT = Path(__file__).resolve().parent
DEFAULT_TIMES = (time(8,10), time(14,10), time(20,10), time(23,10))


def planned_slot(settings, now, slot=None):
    times = settings.get("slot_times", DEFAULT_TIMES)
    if not isinstance(times,(list,tuple)) or len(times)!=4 or not all(isinstance(t,time) for t in times) or sorted(set(times))!=list(times):
        raise ValueError("slot_times 需按升序填写四个不同的 TOML 时间")
    # Before the first trigger the latest scheduled run was yesterday's last one.
    if slot is None:
        slot = bisect_right(times, now.time()) or len(times)
    return slot, times[slot-1]


def log_peak():
    import resource
    print(f"peak_rss_kib={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}", file=sys.stderr)


def config(path, data=None):
    with path.open("rb") as f:
        cfg = tomllib.load(f)
    if data:
        cfg.setdefault("watch",[]).extend(local_items(data/"subscriptions"))
    if not 1 <= cfg["settings"]["history_days"] <= 365:
        raise ValueError("history_days 1–365")
    for value in cfg.get("targets",{}).values():
        if not isinstance(value,(float,int)) or not 0<value<10**7:
            raise ValueError("目标价应为正数，单位元")
    seen = set()
    for w in jobs(cfg, True):
        u = urlsplit(w["url"])
        if (u.scheme != "https" or not u.hostname or u.username is not None or
                u.port not in (None,443) or w["category"] not in CATEGORIES):
            raise ValueError("需配置可信的公开 HTTPS 商品页及正确品类")
        if not w.get("search"):
            if not w["match"] or not w["group"] or not w["sku"]:
                raise ValueError("需填写 group / match / sku")
            re.compile(w["match"])
            key = (u.hostname,str(w["sku"]))
            if key in seen:
                raise ValueError("重复 SKU "+str(key))
            seen.add(key)
    return cfg


@contextlib.contextmanager
def lock(path):
    with path.open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("已有任务运行，或无法锁定目录")
        yield


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["import","run","check","report","candidates","inspect","subscribe"])
    p.add_argument("--config",type=Path,default=ROOT/"watch.toml")
    p.add_argument("--data",type=Path,default=ROOT/"data")
    p.add_argument("--discover",choices=["auto","yes","no"],default="auto")
    p.add_argument("--url")
    p.add_argument("--group")
    p.add_argument("--category",choices=CATEGORIES)
    p.add_argument("--sku",help="确认订阅的 SKU，须与商品页一致")
    p.add_argument("--universe",choices=["core","rotate","full"])
    p.add_argument("--slot",type=int,choices=range(1,5),help="指定轮次及对应搜索计划，供 run / check 补跑")
    p.add_argument("--csv",type=Path)
    p.add_argument("--bundle",action="store_true",help="额外生成报表 ZIP")
    args = p.parse_args()
    cfg = config(args.config,args.data)
    settings = cfg["settings"]
    mode = args.universe or settings.get("universe","core")
    if args.action=="run" and sys.platform.startswith("linux"):
        atexit.register(log_peak)
    if args.action in ("check","run"):
        try:
            slot, planned = planned_slot(settings, datetime.now(CN), args.slot)
        except ValueError as exc:
            p.error(str(exc))
        cfg=rotation(cfg,ROOT,mode,slot)
        discover = args.discover=="yes" or (args.discover=="auto" and planned.hour in settings.get("discover_hours",[]))
        print(f"计划 {planned:%H:%M} 北京时间 · 第 {slot} 轮 · {mode} · 搜索 {'开' if discover else '关'}")
    elif args.slot is not None:
        p.error("--slot 仅适用于 run / check")
    if args.action=="check":
        print(f"配置有效 · {len(cfg.get('watch',[]))} 个固定商品 · "
              f"{sum(map(len,cfg.get('search',{}).values()))} 组可用搜索")
        return 0
    args.data.mkdir(parents=True,exist_ok=True)
    with lock(args.data/"run.lock"), contextlib.closing(connect(args.data/"prices.sqlite3")) as db:
        if args.action=="import":
            if not args.csv:
                p.error("需要 --csv 文件路径")
            try:
                with args.csv.open(encoding="utf-8-sig",newline="") as src:
                    print("新增报价",ingest(db,src))
            except ValueError as exc:
                p.error(str(exc))
            return 0
        if args.action=="candidates":
            for row in candidates(db,rotation(cfg,ROOT,"full")):
                if not args.category or row["category"]==args.category:
                    print(row["category"],row["title"],row["url"])
            return 0
        if args.action in ("inspect","subscribe"):
            if not args.url:
                p.error("需要 --url")
            try:
                title,sku,price=inspect_product(db,cfg,args.url,Fetch(settings["delay_seconds"]),datetime.now().timestamp())
                print(title,sku,f"¥{price/100:.2f}")
                if args.action=="subscribe":
                    if (not args.group or not args.category or args.sku!=sku):
                        p.error("需要 --category、--group 和与实物一致的 --sku")
                    print(subscribe(args.data,args.url,args.category,args.group,title,sku))
            except (Issue,ValueError) as exc:
                p.error(str(exc))
            return 0
        if args.action == "run":
            rid,status = collect(db,cfg,discover,Fetch(settings["delay_seconds"]))
        else:
            r = db.execute("SELECT id,status FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            if r is None:
                raise SystemExit("没有已完成批次")
            rid,status = r
            urls={s[0] for s in db.execute("SELECT url FROM attempts WHERE run=?",(rid,))}
            cfg=rotation(cfg,ROOT,"full",urls=urls)
        path = export(args.data,db,rid,cfg)
        if args.action=="run":
            notify(db,rid,cfg)
        if args.bundle:
            print("ZIP",bundle(path))
        print(status,path)
        return int(status=="failed")


if __name__=="__main__":
    sys.exit(main())
