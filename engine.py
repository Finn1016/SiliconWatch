"""Bounded serial sampling and append-only history."""
import sqlite3
import time
from datetime import timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib import request, error
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from catalog import related
from sources import Issue, page, jobs, deals, fixed

CN = timezone(timedelta(hours=8))
AGENT = "SiliconWatch/1.0"
LIMIT = 3500000


def retry_seconds(value, now):
    try:
        if value.strip().isdigit():
            return min(int(value), 10**11)
        return max(0, int(parsedate_to_datetime(value).timestamp() - now) + 1)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return 0


def gate(code, headers, now):
    wait = retry_seconds(headers.get("Retry-After",""), now)
    if code == 429:
        raise Issue("RATE_LIMIT", max(wait, 6*3600))
    if code in (401,403):
        raise Issue("DENIED", wait)
    if code == 511:
        raise Issue("NETWORK_AUTH")
    if 300 <= code < 400:
        dest = headers.get("Location","").lower()
        raise Issue("NETWORK_AUTH" if "eportal" in dest else "REDIRECT")
    if code != 200:
        raise Issue("HTTP_"+str(code), wait)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Fetch:
    def __init__(self, delay):
        self.delay = max(2,delay)
        self.last, self.rules = {}, {}
        self.open = request.build_opener(NoRedirect).open

    def get(self,url):
        host = urlsplit(url).hostname
        if host in self.last:
            time.sleep(max(0, self.last[host]+self.delay-time.monotonic()))
        try:
            req = request.Request(url, headers={"User-Agent": AGENT})
            try:
                response = self.open(req,timeout=12)
            except error.HTTPError as e:
                response = e
            with response as r:
                gate(r.status, r.headers, time.time())
                body = r.read(LIMIT+1)
                if len(body)>LIMIT:
                    raise Issue("SIZE_LIMIT")
                return body.decode(r.headers.get_content_charset() or "utf-8","replace")
        except (OSError,error.URLError) as e:
            raise Issue("NETWORK_ERROR") from e
        finally:
            self.last[host] = time.monotonic()

    def document(self,w):
        host = w["scope"]
        if host not in self.rules:
            rules = RobotFileParser()
            try:
                data = self.get(f"https://{host}/robots.txt")
                if "<html" in data.lower():
                    raise Issue("ROBOTS_UNKNOWN")
                rules.parse(data.splitlines())
            except Issue as e:
                if e.state not in ("HTTP_404","HTTP_410"):
                    if e.state in STOP:
                        raise
                    raise Issue("ROBOTS_UNKNOWN",e.wait) from e
                rules.parse([])
            self.rules[host]=rules
        rules = self.rules[host]
        if not rules.can_fetch(AGENT,w["url"]):
            raise Issue("ROBOTS_DENIED")
        self.delay = max(self.delay, rules.crawl_delay(AGENT) or 0)
        rate = rules.request_rate(AGENT)
        if rate:
            self.delay=max(self.delay,rate.seconds/max(1,rate.requests))
        if self.delay>90:
            raise Issue("SLOW_POLICY")
        return page(self.get(w["url"]))

    def __call__(self,w):
        dom = self.document(w)
        if w.get("discover") and w["scope"]=="item.jd.com":
            w["related"] = list(related(dom))
        return (deals if w.get("search") else fixed)(dom,w)


def connect(path):
    db = sqlite3.connect(path,timeout=2)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=PERSIST;
    CREATE TABLE IF NOT EXISTS runs(
      id INTEGER PRIMARY KEY, started INTEGER, finished INTEGER, status TEXT);
    CREATE TABLE IF NOT EXISTS attempts(
      run INTEGER, scope TEXT, task TEXT, state TEXT, n INTEGER, checked INTEGER, url TEXT);
    CREATE TABLE IF NOT EXISTS health(
      scope TEXT PRIMARY KEY, state TEXT, until INTEGER, failures INTEGER);
    CREATE TABLE IF NOT EXISTS samples(
      run INTEGER, scope TEXT, category TEXT, label TEXT, sku TEXT, platform TEXT,
      title TEXT, price INTEGER CHECK(price>0), url TEXT, kind TEXT, note TEXT,
      published TEXT, observed INTEGER, PRIMARY KEY(run,scope,sku));
    CREATE TABLE IF NOT EXISTS candidates(
      url TEXT PRIMARY KEY, category TEXT, title TEXT, seen INTEGER);
    CREATE INDEX IF NOT EXISTS attempts_ix ON attempts(run);
    CREATE TABLE IF NOT EXISTS hits(
      run INTEGER,scope TEXT,sku TEXT,task TEXT,PRIMARY KEY(run,scope,sku,task));
    CREATE INDEX IF NOT EXISTS time_ix ON samples(kind,observed,label,price);
    CREATE INDEX IF NOT EXISTS sku_ix ON samples(scope,sku,run);
    """)
    return db


def record(db, rid, job, row, ts):
    scope = job["scope"]
    old = db.execute("SELECT * FROM samples WHERE run=? AND scope=? AND sku=?",
                     (rid,scope,row["sku"])).fetchone()
    if old and old["kind"]==row["kind"]=="lead" and old["price"]==row["price"] and old["title"]==row["title"]:
        pass  # A bundle can appear under CPU and motherboard searches.
    elif old and any(old[k]!=row[k] for k in ("price","label","category","kind")):
        db.execute("""UPDATE samples SET kind='review',note='批内冲突'
                      WHERE run=? AND scope=? AND sku=?""",(rid,scope,row["sku"]))
    elif not old:
        db.execute("""INSERT INTO samples VALUES(:run,:scope,:category,:label,:sku,:platform,
                   :title,:price,:url,:kind,:note,:published,:observed)""",
                   dict(row,run=rid,scope=scope,observed=ts))
    db.execute("INSERT OR IGNORE INTO hits VALUES(?,?,?,?)",(rid,scope,row["sku"],job["key"]))


STOP = {"NETWORK_AUTH","DENIED","LOGIN","VERIFY","RATE_LIMIT","NETWORK_ERROR",
        "HTTP_503","ROBOTS_UNKNOWN","HTTP_502","HTTP_500","SLOW_POLICY","HTTP_504"}


def collect(db,cfg,discover,fetch,clock=time.time):
    start = int(clock())
    rid = db.execute("INSERT INTO runs(started,status) VALUES(?,'running')",(start,)).lastrowid
    db.commit()
    problems = ok = 0
    for job in jobs(cfg,discover):
        scope = job["scope"]
        ts = int(clock())
        health = db.execute("""SELECT * FROM health WHERE scope IN (?, '*') AND until>?
                               ORDER BY until DESC LIMIT 1""",(scope,ts)).fetchone()
        rows = []
        if health:
            state = "WAIT_"+health["state"]
        else:
            try:
                job["discover"] = discover
                rows = fetch(job)
                state = "OK" if rows else "EMPTY"
                db.execute("INSERT INTO health VALUES(?,?,0,0) ON CONFLICT(scope) DO UPDATE SET state=excluded.state,until=0,failures=0",(scope,state))
            except Issue as ex:
                state = ex.state
                if state in STOP or ex.wait:
                    key = "*" if state=="NETWORK_AUTH" else scope
                    prev = db.execute("SELECT failures FROM health WHERE scope=?",(key,)).fetchone()
                    count = prev[0]+1 if prev else 1
                    delay = 86400 if state in {"DENIED","LOGIN","VERIFY"} else 3600
                    if state=="RATE_LIMIT":
                        delay=21600
                    until = int(clock())+max(ex.wait,min(86400,delay*2**min(6,count-1)))
                    db.execute("INSERT INTO health VALUES(?,?,?,?) ON CONFLICT(scope) DO UPDATE SET state=excluded.state,until=excluded.until,failures=excluded.failures",(key,state,until,count))
            except Exception as ex:
                state = "ERROR_"+type(ex).__name__
        ts = int(clock())
        if job.get("related"):
            db.executemany("""INSERT INTO candidates VALUES(?,?,?,?)
              ON CONFLICT(url) DO UPDATE SET title=excluded.title, category=excluded.category,
              seen=excluded.seen""", [(*item,ts) for item in job["related"]])
        for row in rows:
            record(db,rid,job,row,ts)
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,?)",
                   (rid,scope,job["key"],state,len(rows),ts,job["url"]))
        db.commit()
        print(scope,job["key"],state,len(rows),flush=True)
        if state in ("OK","EMPTY"):
            ok+=1
        else:
            problems+=1
    valid = db.execute("SELECT COUNT(*) FROM samples WHERE run=? AND kind='direct'",(rid,)).fetchone()[0]
    if db.execute("SELECT 1 FROM samples WHERE run=? AND kind='review'",(rid,)).fetchone():
        problems += 1
    if cfg.get("watch") and not valid:
        problems += 1
    status = "failed" if not ok else "partial" if problems else "ok"
    for label, target in cfg.get("targets",{}).items():
        for hit in db.execute("""SELECT price,url FROM samples WHERE run=? AND label=?
                              AND kind='direct' AND price<=? ORDER BY price""",(rid,label,target*100)):
            print(f"TARGET {label} ¥{hit['price']/100:.2f} {hit['url']}",flush=True)
    db.execute("UPDATE runs SET finished=?,status=? WHERE id=?",(int(clock()),status,rid))
    db.commit()
    return rid,status
