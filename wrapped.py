#!/usr/bin/env python3
"""
couples-imessage-wrapped
========================
Spotify-Wrapped, but for your text messages with one person.

Run it, type in their phone number, and it reads your Mac's local Messages
database to build a beautiful full-screen "wrapped" slideshow of your year.

    python3 wrapped.py

Nothing leaves your computer: it reads ~/Library/Messages/chat.db locally and
writes the aggregated stats to web/data.js. Your messages are never uploaded.

NOTE (macOS): reading the Messages database requires your terminal app to have
"Full Disk Access" (System Settings -> Privacy & Security -> Full Disk Access).
The script will tell you if that's the missing piece.
"""

import argparse
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.expanduser("~/Library/Messages/chat.db")
WEB_DATA_PATH = os.path.join(HERE, "web", "data.js")

APPLE_EPOCH = 978307200          # 2001-01-01 in Unix time
OBJ_REPLACEMENT = "￼"       # marks an attachment inside message text
MIN_RESP_SECONDS = 120           # replies faster than this = live back-and-forth

EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF"
    "\U00002700-\U000027BF"
    "\U0001F000-\U0001F0FF"
    "]",
    flags=re.UNICODE,
)
WORD_RE = re.compile(r"[a-z0-9']+")

STOPWORDS = set("""
a an the and or but if then else when while of to in on at by for with about as
into through after over between out against during without before under around
among up down off above below from than too very can will just dont should now
i me my myself we our ours ourselves you youre youve youll your yours he him his
she her hers it its they them their theirs what which who whom this that these
those am is are was were be been being have has had having do does did doing would
could shall might must im ive id ill youd hes shes theyre weve werent wasnt isnt
arent havent hasnt hadnt wont wouldnt couldnt cant dont doesnt didnt aint lets
so not no yes yeah yea ya ok okay oh um uh hmm well also still only ever never
always again here there where why how all any some such own same other more most
get got getting go going went gone going gonna wanna gotta kinda sorta lol haha
hahaha hahahaha lmao lmfao omg idk ikr tbh btw imo rn fr ong bc cuz cause because
since though although however thing things stuff like really actually basically
literally even maybe probably definitely u ur ya yk yep nope nah yup hey hi hello
bye okok ohh ohhh yk wait know think want see make made say said tell told come
came back one two three good bad ya gonna im na ill thats theres whats lemme gimme
""".split())


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def decode_attributed_body(data):
    """Pull plain text out of an NSAttributedString typedstream blob."""
    if not data or b"NSString" not in data:
        return None
    try:
        t = data.split(b"NSString", 1)[1][5:]
        if t[0] == 0x81:
            length = int.from_bytes(t[1:3], "little")
            t = t[3:3 + length]
        else:
            length = t[0]
            t = t[1:1 + length]
        return t.decode("utf-8", errors="replace")
    except Exception:
        return None


def make_dt_converter(unit_is_ns):
    div = 1e9 if unit_is_ns else 1.0
    def to_dt(raw):
        return datetime.fromtimestamp(raw / div + APPLE_EPOCH)
    return to_dt


def fmt_dur(sec):
    sec = int(round(sec))
    if sec < 60:
        return f"{sec}s"
    m = round(sec / 60)
    if m < 60:
        return f"{m} min"
    h, mm = divmod(m, 60)
    return f"{h}h {mm}m" if mm else f"{h}h"


def fmt_bytes(b):
    gb = b / 1024 / 1024 / 1024
    return f"{gb:.2f} GB" if gb >= 1 else f"{round(b / 1024 / 1024)} MB"


def connect_db(path):
    if not os.path.exists(path):
        sys.exit(f"\n✗ Couldn't find a Messages database at:\n    {path}\n"
                 f"  Pass a path with --db if yours lives elsewhere.\n")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.execute("SELECT 1 FROM message LIMIT 1")  # force a real read
        return conn
    except sqlite3.OperationalError as e:
        sys.exit(
            f"\n✗ Could not read the Messages database ({e}).\n\n"
            "  On macOS this almost always means your terminal needs FULL DISK ACCESS:\n"
            "    1. System Settings → Privacy & Security → Full Disk Access\n"
            "    2. Enable your terminal app (Terminal, iTerm, VS Code, etc.)\n"
            "    3. Fully quit and reopen the terminal, then run this again.\n"
        )


def resolve_handles(cur, phone):
    """Find every handle ROWID for a phone number, tolerant of formatting."""
    digits = re.sub(r"\D", "", phone)
    if not digits:
        sys.exit("✗ That doesn't look like a phone number.")
    tail = digits[-10:]  # match on the national number, ignoring country code/+
    cur.execute("SELECT ROWID, id FROM handle")
    ids = [rowid for rowid, hid in cur.fetchall()
           if re.sub(r"\D", "", hid or "").endswith(tail)]
    return ids


# --------------------------------------------------------------------------- #
# the analysis
# --------------------------------------------------------------------------- #
def build_stats(conn, handle_ids, days, name_me, name_her):
    cur = conn.cursor()

    # detect whether `date` is nanoseconds (modern) or seconds (old DBs)
    cur.execute("SELECT MAX(date) FROM message")
    maxdate = cur.fetchone()[0] or 0
    unit_is_ns = maxdate > 1e12
    to_dt = make_dt_converter(unit_is_ns)

    cutoff_unix = time.time() - days * 86400
    cutoff_raw = (cutoff_unix - APPLE_EPOCH) * (1e9 if unit_is_ns else 1)

    ph = ",".join("?" * len(handle_ids))
    params = handle_ids + [cutoff_raw]

    # real texts only (associated_message_type=0 drops tapback reactions)
    cur.execute(
        f"""SELECT text, attributedBody, is_from_me, date
            FROM message
            WHERE handle_id IN ({ph})
              AND associated_message_type = 0
              AND date >= ?
            ORDER BY date ASC""",
        params,
    )

    per_sender = {"me": 0, "her": 0}
    by_hour = Counter()
    love = {"me": 0, "her": 0}
    laughs = {"me": 0, "her": 0}
    chars = {"me": 0, "her": 0}
    texts = {"me": 0, "her": 0}
    emojis = Counter()
    per_day = Counter()
    phrases = Counter()
    word_freq = Counter()

    best_streak = {"me": {"length": 0, "date": None},
                   "her": {"length": 0, "date": None}}
    run_len = 0
    run_start_dt = None
    prev_sender = None
    prev_dt = None
    resp = {"me": [], "her": []}

    for text, ab, is_from_me, raw_date in cur:
        body = text if text is not None else decode_attributed_body(ab)
        sender = "me" if is_from_me else "her"
        dt = to_dt(raw_date)

        per_sender[sender] += 1
        by_hour[dt.hour] += 1
        per_day[dt.date().isoformat()] += 1

        if body:
            low = body.lower()
            if "i love you" in low:
                love[sender] += 1
            if ("haha" in low or "lol" in low or "lmao" in low
                    or "😭😭😭" in body or "💀💀💀" in body):
                laughs[sender] += 1
            visible = body.replace(OBJ_REPLACEMENT, "").strip()
            if visible:
                chars[sender] += len(visible)
                texts[sender] += 1
            for e in EMOJI_RE.findall(body):
                emojis[e] += 1
            clean = body.replace(OBJ_REPLACEMENT, " ").replace("’", "'")
            words = WORD_RE.findall(clean.lower())
            for i in range(len(words) - 2):
                phrases[" ".join(words[i:i + 3])] += 1
            for w in words:
                tok = w.replace("'", "")
                if (len(tok) >= 3 and not tok.isdigit()
                        and tok not in STOPWORDS and not tok.startswith("haha")):
                    word_freq[tok] += 1

        if sender != prev_sender and prev_dt is not None:
            resp[sender].append((dt - prev_dt).total_seconds())
        if sender == prev_sender:
            run_len += 1
        else:
            run_len = 1
            run_start_dt = dt
        if run_len > best_streak[sender]["length"]:
            best_streak[sender]["length"] = run_len
            best_streak[sender]["date"] = run_start_dt.date().isoformat()
        prev_sender = sender
        prev_dt = dt

    if per_sender["me"] + per_sender["her"] == 0:
        return None  # nothing in range

    # media (photos & videos) within the window
    cur.execute(
        f"""SELECT m.is_from_me,
                   SUM(a.mime_type LIKE 'image/%'),
                   SUM(a.mime_type LIKE 'video/%'),
                   SUM(a.total_bytes)
            FROM attachment a
            JOIN message_attachment_join j ON a.ROWID = j.attachment_id
            JOIN message m ON m.ROWID = j.message_id
            WHERE m.handle_id IN ({ph})
              AND m.date >= ?
              AND (a.mime_type LIKE 'image/%' OR a.mime_type LIKE 'video/%')
            GROUP BY m.is_from_me""",
        params,
    )
    media = {"photos": 0, "videos": 0, "totalBytes": 0, "yourCount": 0, "yourBytes": 0}
    for is_from_me, photos, videos, byts in cur.fetchall():
        media["photos"] += photos or 0
        media["videos"] += videos or 0
        media["totalBytes"] += byts or 0
        if is_from_me:
            media["yourCount"] += (photos or 0) + (videos or 0)
            media["yourBytes"] += byts or 0
    media["totalCount"] = media["photos"] + media["videos"]

    def avg(who):
        return round(chars[who] / texts[who], 1) if texts[who] else 0

    def avg_resp(who):
        vals = [x for x in resp[who] if x >= MIN_RESP_SECONDS]
        return round(sum(vals) / len(vals), 1) if vals else 0

    tot_c = chars["me"] + chars["her"]
    tot_t = texts["me"] + texts["her"]
    busiest_day, busiest_count = per_day.most_common(1)[0]

    return {
        "names": {"me": name_me, "her": name_her},
        "totalMessages": {"me": per_sender["me"], "her": per_sender["her"]},
        "iLoveYou": {"total": love["me"] + love["her"], "me": love["me"], "her": love["her"]},
        "messagesByHour": [by_hour.get(h, 0) for h in range(24)],
        "mostTextsInADay": {"count": busiest_count, "date": busiest_day},
        "longestStreak": best_streak,
        "responseTime": {"me": avg_resp("me"), "her": avg_resp("her")},
        "avgChars": {"overall": round(tot_c / tot_t, 1) if tot_t else 0,
                     "me": avg("me"), "her": avg("her")},
        "laughs": {"total": laughs["me"] + laughs["her"], "me": laughs["me"], "her": laughs["her"]},
        "media": media,
        "topEmojis": [{"emoji": e, "count": n} for e, n in emojis.most_common(5)],
        "topPhrases": [p for p, _ in phrases.most_common(5)],
        "wordCloud": [{"word": w, "count": n} for w, n in word_freq.most_common(120)],
    }


def write_data_js(stats):
    body = json.dumps(stats, indent=2, ensure_ascii=False)
    js = ("// Auto-generated by wrapped.py — your real stats live here.\n"
          "// This file is gitignored so your data is never committed.\n"
          "const STATS = " + body + ";\n")
    os.makedirs(os.path.dirname(WEB_DATA_PATH), exist_ok=True)
    with open(WEB_DATA_PATH, "w") as f:
        f.write(js)


def print_summary(s):
    bar = "═" * 52
    n = s["names"]
    print(f"\n{bar}\n  Your year with {n['her']} 💌\n{bar}")
    print(f"\n  Total messages : {s['totalMessages']['me'] + s['totalMessages']['her']:,}")
    print(f"    {n['me']:<14}: {s['totalMessages']['me']:,}")
    print(f"    {n['her']:<14}: {s['totalMessages']['her']:,}")
    print(f'\n  "I love you"   : {s["iLoveYou"]["total"]:,}')
    print(f"  Laughs shared  : {s['laughs']['total']:,}")
    peak = max(range(24), key=lambda h: s["messagesByHour"][h])
    print(f"  Peak texting   : {peak:02d}:00")
    print(f"  Busiest day    : {s['mostTextsInADay']['count']:,} on {s['mostTextsInADay']['date']}")
    print(f"  Avg reply      : {n['me']} {fmt_dur(s['responseTime']['me'])}, "
          f"{n['her']} {fmt_dur(s['responseTime']['her'])}")
    print(f"  Photos+videos  : {s['media']['totalCount']:,} ({fmt_bytes(s['media']['totalBytes'])})")
    print(f"  Top emojis     : {' '.join(e['emoji'] for e in s['topEmojis'])}")
    print(f"\n{bar}")


def serve(port):
    import http.server, socketserver, webbrowser, threading
    web_dir = os.path.join(HERE, "web")
    os.chdir(web_dir)
    handler = http.server.SimpleHTTPRequestHandler
    with socketserver.TCPServer(("", port), handler) as httpd:
        url = f"http://localhost:{port}/"
        print(f"\n  Serving your wrapped at {url}")
        print("  (press Ctrl+C to stop)\n")
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n  Bye! 💛")


# --------------------------------------------------------------------------- #
# entry
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Make a 'wrapped' slideshow of your texts with someone.")
    ap.add_argument("--phone", help="their phone number, e.g. +15551234567")
    ap.add_argument("--me", help="your name (shown in the slideshow)")
    ap.add_argument("--her", help="their name (shown in the slideshow)")
    ap.add_argument("--days", type=int, default=365, help="how many days back to include (default 365)")
    ap.add_argument("--db", default=DEFAULT_DB, help="path to chat.db (default: your Mac's Messages DB)")
    ap.add_argument("--no-serve", action="store_true", help="just write data.js, don't open the slideshow")
    ap.add_argument("--port", type=int, default=8000, help="local server port (default 8000)")
    args = ap.parse_args()

    print("\n  ❤  couples-imessage-wrapped  ❤")
    print("  Your last 365 days of texts, wrapped.\n")

    phone = args.phone or input("  Their phone number (e.g. +15551234567): ").strip()
    name_me = args.me or (input("  Your name [You]: ").strip() or "You")
    name_her = args.her or (input("  Their name [Them]: ").strip() or "Them")

    print("\n  Reading your Messages database…")
    conn = connect_db(args.db)
    cur = conn.cursor()

    handle_ids = resolve_handles(cur, phone)
    if not handle_ids:
        sys.exit(f"\n✗ No conversation found with {phone}.\n"
                 "  Check the number, or try with/without the country code.\n")

    stats = build_stats(conn, handle_ids, args.days, name_me, name_her)
    conn.close()
    if not stats:
        sys.exit(f"\n✗ No messages with {phone} in the last {args.days} days.\n")

    write_data_js(stats)
    print_summary(stats)
    print(f"\n  ✓ Wrote {os.path.relpath(WEB_DATA_PATH, HERE)}")

    if args.no_serve:
        print("  Open web/index.html (via a local server) to view it.\n")
    else:
        serve(args.port)


if __name__ == "__main__":
    main()
