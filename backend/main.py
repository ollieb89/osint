import os
import json
import httpx
import feedparser
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://osint:osintpass@db:5432/crimedesk")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

app = FastAPI(title="Nederlandse CrimeDesk API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_conn():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

def send_alert(message: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    try:
        httpx.post(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT_ID, "text": message},
            timeout=10,
        )
    except Exception:
        pass

def cron_fetch_news():
    queries = [
        "Jos Leijdekkers",
        "Bolle Jos Sierra Leone",
        "Maada Bio Leijdekkers",
        "Arconian cocaine"
    ]
    conn = get_conn()
    cur = conn.cursor()
    new_hits = 0

    for q in queries:
        rss_url = f"https://news.google.com/rss/search?q={q.replace(' ', '+')}&hl=nl&gl=NL&ceid=NL:nl"
        feed = feedparser.parse(rss_url)
        for entry in feed.entries[:5]:
            cur.execute("SELECT 1 FROM osint_events WHERE url = %s", (entry.link,))
            if not cur.fetchone():
                severity = "ORANJE" if any(k in entry.title.lower() for k in ["arrest", "gearresteerd", "vlucht", "uitlevering", "liberia", "ghana", "bissau"]) else "GROEN"
                cur.execute(
                    """INSERT INTO osint_events (source, category, title, url, severity)
                       VALUES (%s, %s, %s, %s, %s)""",
                    ("RSS", "NEWS", entry.title, entry.link, severity),
                )
                new_hits += 1
                if severity in ("ORANJE", "ROOD"):
                    send_alert(f"[{severity}] Nieuwe OSINT-hit:\n{entry.title}\n{entry.link}")

    cur.execute(
        "INSERT INTO check_runs (trigger_type, stoplicht_status, summary) VALUES (%s, %s, %s)",
        ("CRON", "GROEN", f"RSS-ronde voltooid: {new_hits} nieuwe berichten."),
    )
    conn.commit()
    cur.close()
    conn.close()

def cron_fetch_aviation():
    url = "https://opensky-network.org/api/states/all?lamin=4.5&lomin=-18.0&lamax=15.5&lomax=1.0"
    try:
        r = httpx.get(url, timeout=15)
        if r.status_code == 200:
            data = r.json()
            states = data.get("states") or []
            conn = get_conn()
            cur = conn.cursor()
            cur.execute(
                """INSERT INTO osint_events (source, category, title, raw_payload, severity)
                   VALUES (%s, %s, %s, %s, %s)""",
                ("OPENSKY", "AVIATION", f"Corridor scan: {len(states)} toestellen actief", json.dumps({"count": len(states)}), "GROEN"),
            )
            conn.commit()
            cur.close()
            conn.close()
    except Exception:
        pass

scheduler = BackgroundScheduler()
scheduler.add_job(cron_fetch_news, "interval", minutes=30, id="news_cron")
scheduler.add_job(cron_fetch_aviation, "interval", minutes=15, id="aviation_cron")

@app.on_event("startup")
def startup_event():
    scheduler.start()

@app.get("/api/health")
def health():
    return {"status": "online"}

@app.get("/api/vessels")
def get_vessels():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM watchlist_vessels ORDER BY name")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

@app.get("/api/events")
def get_events(limit: int = 50):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM osint_events ORDER BY created_at DESC LIMIT %s", (limit,))
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

@app.post("/api/run-check")
def manual_check():
    cron_fetch_news()
    cron_fetch_aviation()
    return {"status": "check_completed"}
