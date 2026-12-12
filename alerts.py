"""A short local digest; Telegram is explicitly opt-in at run time."""
import json
import os
from urllib import parse, request

from engine import NoRedirect
from market import analyse


def digest(rows):
    items = [r for r in rows if r["signal"]]
    if not items:
        return ""
    lines = [f"SiliconWatch · {len(items)} 条价格提醒"]
    for item in items[:10]:
        lines.append(f"{item['signal']} · {item['label'][:48]} · ¥{item['price']/100:.2f}\n"
                     f"{item['platform'][:30]} {item['sku'][:36]} {item['url'][:140]}")
    if len(items)>10:
        lines.append("其余记录见本期看板。")
    return "\n".join(lines)


def telegram(text):
    token = os.environ["SILICONWATCH_BOT_TOKEN"]
    payload = parse.urlencode({"chat_id":os.environ["SILICONWATCH_CHAT_ID"],"text":text}).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with request.build_opener(NoRedirect).open(url, data=payload, timeout=10) as response:
        if not json.load(response).get("ok"):
            raise ValueError("未送达")


def notify(db,rid,cfg,send=telegram):
    text = digest(analyse(db,rid,cfg))
    if not text:
        return
    print(text)
    if not cfg.get("settings",{}).get("telegram",False):
        return
    db.execute("CREATE TABLE IF NOT EXISTS sent(run INTEGER PRIMARY KEY)")
    if db.execute("SELECT 1 FROM sent WHERE run=?",(rid,)).fetchone():
        return
    try:
        send(text)
    except (OSError,ValueError,KeyError) as e:
        # Avoid logging the bot URL, which contains the token.
        print("未发送提醒，已保留本地记录",type(e).__name__)
        return
    db.execute("INSERT INTO sent VALUES(?)",(rid,))
    db.commit()
