
import time
import os
import requests
import feedparser
import hashlib
import html
import re
from collections import OrderedDict, deque, defaultdict

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
    raise SystemExit("❌ Missing TELEGRAM_TOKEN or TELEGRAM_CHAT_ID")

SUBREDDITS = [
    "CryptoCurrency","Bitcoin","ethereum","binance","CryptoMarkets",
    "CoinBase","Kraken","CoinbaseSupport","kucoin","Gemini",
    "Metamask","ledgerwallet","Trezor","trustwallet","cardano",
    "solana","dogecoin","Ripple","polkadot","UniSwap"
]

KEYWORDS = [
    "problem","issue","error","bug","glitch","crash","not working",
    "failed","lost","scammed","hacked","stolen","fraud",
    "phishing","locked","banned","kyc","login",
    "withdrawal","deposit","balance","urgent","wallet",
    "seed phrase","private key","network","outage","downtime",
    "exploit","attack","lawsuit","regulation"
]

# REALTIME SETTINGS
CHECK_INTERVAL = 30        # checks every 30 seconds (near realtime)
SUB_DELAY = 1
MAX_SEEN = 5000

# REPORT SETTINGS
REPORT_INTERVAL = 3600     # hourly report

SEND_INTERVAL = 1.1
BACKOFF_START = 5
BACKOFF_MAX = 120

USER_AGENT = "railway-reddit-telegram-bot"

session = requests.Session()
session.headers.update({"User-Agent": USER_AGENT})

keyword_regex = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in KEYWORDS) + r")\b",
    re.IGNORECASE
)

seen = OrderedDict()
queue = deque()
last_send = 0
backoff = 0
last_report = time.time()
report_data = defaultdict(list)

def rss_url(sub):
    return f"https://www.reddit.com/r/{sub}/new/.rss"

def post_id(entry):
    return hashlib.sha256(
        (entry.get("id","") + entry.get("link","")).encode()
    ).hexdigest()

def clean_html(text):
    return re.sub(r"<[^>]+>", "", html.unescape(text or "")).strip()

def enqueue(msg):
    queue.append(msg)

def prune_seen():
    while len(seen) > MAX_SEEN:
        seen.popitem(last=False)

def send_worker():
    global last_send, backoff
    if not queue:
        return

    if backoff:
        time.sleep(backoff)

    wait = SEND_INTERVAL - (time.time() - last_send)
    if wait > 0:
        time.sleep(wait)

    msg = queue.popleft()
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"

    try:
        r = session.post(
            url,
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": msg[:4000],
                "parse_mode": "HTML",
                "disable_web_page_preview": False
            },
            timeout=10
        )
        if r.status_code == 429:
            backoff = min(backoff * 2 if backoff else BACKOFF_START, BACKOFF_MAX)
            queue.appendleft(msg)
        else:
            backoff = 0
            last_send = time.time()
    except Exception:
        queue.appendleft(msg)
        backoff = min(backoff * 2 if backoff else BACKOFF_START, BACKOFF_MAX)

enqueue("🚀 Reddit realtime crypto monitor started")

while True:
    now = time.time()

    # HOURLY REPORT
    if now - last_report >= REPORT_INTERVAL and report_data:
        lines = ["📊 <b>Hourly Reddit Report</b>"]
        for k, items in report_data.items():
            lines.append(f"<b>{k.upper()}</b>: {len(items)} posts")
        enqueue("\n".join(lines))
        report_data.clear()
        last_report = now

    for sub in SUBREDDITS:
        try:
            feed = feedparser.parse(rss_url(sub))
            for e in feed.entries[:10]:
                pid = post_id(e)
                if pid in seen:
                    continue

                title = clean_html(e.get("title",""))
                summary = clean_html(e.get("summary",""))
                text = f"{title} {summary}"

                match = keyword_regex.search(text)
                if not match:
                    continue

                author = e.get("author","unknown")
                profile_url = f"https://www.reddit.com/user/{author}"

                snippet = summary[:240] + ("..." if len(summary) > 240 else "")

                msg = (
                    f"🚨 <b>{match.group(1).upper()}</b> detected\n"
                    f"<b>Sub:</b> r/{sub}\n"
                    f"<b>Author:</b> <a href=\"{profile_url}\">u/{author}</a>\n"
                    f"<b>Post:</b> {title}\n"
                    f"<b>Context:</b> {snippet}"
                )

                enqueue(msg)
                report_data[match.group(1)].append(pid)
                seen[pid] = now
                prune_seen()

        except Exception as e:
            print("Error:", e)

        send_worker()
        time.sleep(SUB_DELAY)

    while queue:
        send_worker()

    time.sleep(CHECK_INTERVAL)
