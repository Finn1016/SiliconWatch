"""SiliconWatch CLI, Python 3.11+."""
import argparse
import contextlib
import os
from pathlib import Path
import re
import sys
import tomllib
from datetime import datetime
from urllib.parse import urlsplit

from engine import CN, connect, collect, Fetch
from sources import CATEGORIES, jobs
from report import export

ROOT = Path(__file__).resolve().parent


def config(path):
    with path.open("rb") as f:
        cfg = tomllib.load(f)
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
    p.add_argument("action", choices=["run","check","report"])
    p.add_argument("--config",type=Path,default=ROOT/"watch.toml")
    p.add_argument("--data",type=Path,default=ROOT/"data")
    p.add_argument("--discover",choices=["auto","yes","no"],default="auto")
    args = p.parse_args()
    cfg = config(args.config)
    settings = cfg["settings"]
    if args.action=="check":
        print(f"配置有效 · {len(cfg.get('watch',[]))} 个固定商品 · "
              f"{sum(map(len,cfg.get('search',{}).values()))} 组搜索")
        return 0
    args.data.mkdir(parents=True,exist_ok=True)
    with lock(args.data/"run.lock"), contextlib.closing(connect(args.data/"prices.sqlite3")) as db:
        if args.action == "run":
            discover = args.discover=="yes" or (args.discover=="auto" and
                                                datetime.now(CN).hour in settings["discover_hours"])
            rid,status = collect(db,cfg,discover,Fetch(settings["delay_seconds"]))
        else:
            r = db.execute("SELECT id,status FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
            if r is None:
                raise SystemExit("没有已完成批次")
            rid,status = r
        print(status,export(args.data,db,rid,cfg))
        return int(status=="failed")


if __name__=="__main__":
    sys.exit(main())
