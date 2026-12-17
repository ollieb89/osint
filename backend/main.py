import os
import json
import httpx
import feedparser
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://osint:osintpass@db:5432/crimedesk")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

DEFAULT_CORS_ORIGINS = ["http://localhost:8088", "http://127.0.0.1:8088"]


def parse_cors_origins(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return list(DEFAULT_CORS_ORIGINS)
    origins = [origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip().rstrip("/")]
    return origins or list(DEFAULT_CORS_ORIGINS)


app = FastAPI(title="Nederlandse CrimeDesk API v4.5")
app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_cors_origins(os.getenv("CORS_ORIGINS")),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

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

ORANJE_KEYWORDS = ["arrest", "gearresteerd", "aanhouding", "arrested", "vlucht", "uitlevering",
                   "liberia", "ghana", "bissau", "tema", "duazon"]

def classify(title: str) -> str:
    t = (title or "").lower()
    return "ORANJE" if any(k in t for k in ORANJE_KEYWORDS) else "GROEN"

def insert_event(cur, source: str, title, url, alerts: list) -> bool:
    """Insert a NEWS event; returns True if new. Alerts are queued and sent after commit."""
    if not url or not title:
        return False
    severity = classify(title)
    cur.execute(
        """INSERT INTO osint_events (source, category, title, url, severity)
           SELECT %s, %s, %s, %s, %s
           WHERE NOT EXISTS (SELECT 1 FROM osint_events WHERE url = %s)
           ON CONFLICT DO NOTHING
           RETURNING id""",
        (source, "NEWS", title, url, severity, url),
    )
    if cur.fetchone() is None:
        return False
    if severity in ("ORANJE", "ROOD"):
        alerts.append(f"[{severity}] Nieuwe OSINT-hit:\n{title}\n{url}")
    return True

def cron_fetch_news():
    queries = [
        "Jos Leijdekkers",
        "Bolle Jos Sierra Leone",
        "Maada Bio Leijdekkers",
        "Arconian cocaine",
        "Tema Port cocaine",
        "Duazon Liberia",
        "Sierra Leone Bio Adebayor",
    ]
    new_hits = 0
    alerts = []
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            for q in queries:
                rss_url = f"https://news.google.com/rss/search?q={q.replace(' ', '+')}&hl=nl&gl=NL&ceid=NL:nl"
                feed = feedparser.parse(rss_url)
                for entry in feed.entries[:5]:
                    if insert_event(cur, "RSS", getattr(entry, "title", None), getattr(entry, "link", None), alerts):
                        new_hits += 1
            cur.execute(
                "INSERT INTO check_runs (trigger_type, stoplicht_status, summary) VALUES (%s, %s, %s)",
                ("CRON", "GROEN", f"RSS-ronde voltooid: {new_hits} nieuwe berichten."),
            )
            conn.commit()
        finally:
            cur.close()
    finally:
        conn.close()
    for a in alerts:
        send_alert(a)

GDELT_QUERY = '("Jos Leijdekkers" OR "Tema Port" cocaine OR "Sierra Leone" Bio OR "Duazon" Liberia)'

def cron_fetch_gdelt():
    try:
        r = httpx.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": GDELT_QUERY, "mode": "artlist", "maxrecords": 10, "format": "json"},
            timeout=15,
        )
        if r.status_code != 200:
            return
        articles = r.json().get("articles") or []
        alerts = []
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                for a in articles:
                    insert_event(cur, "GDELT", a.get("title"), a.get("url"), alerts)
                conn.commit()
            finally:
                cur.close()
        finally:
            conn.close()
        for a in alerts:
            send_alert(a)
    except Exception:
        pass

def cron_fetch_aviation():
    url = "https://opensky-network.org/api/states/all?lamin=4.5&lomin=-18.0&lamax=15.5&lomax=1.0"
    try:
        r = httpx.get(url, timeout=15)
        if r.status_code == 200:
            data = r.json()
            states = data.get("states") or []
            conn = get_conn()
            try:
                cur = conn.cursor()
                try:
                    cur.execute(
                        """INSERT INTO osint_events (source, category, title, raw_payload, severity)
                           VALUES (%s, %s, %s, %s, %s)""",
                        ("OPENSKY", "AVIATION", f"Corridor scan: {len(states)} toestellen actief", json.dumps({"count": len(states)}), "GROEN"),
                    )
                    conn.commit()
                finally:
                    cur.close()
            finally:
                conn.close()
    except Exception:
        pass

scheduler = BackgroundScheduler()
scheduler.add_job(cron_fetch_news, "interval", minutes=30, id="news_cron")
scheduler.add_job(cron_fetch_gdelt, "interval", minutes=30, id="gdelt_cron")
scheduler.add_job(cron_fetch_aviation, "interval", minutes=15, id="aviation_cron")

@app.on_event("startup")
def startup_event():
    try:
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS osint_events_url_uniq ON osint_events(url) WHERE url IS NOT NULL")
                conn.commit()
            finally:
                cur.close()
        finally:
            conn.close()
    except Exception:
        pass  # existing duplicates or DB not ready: fall back to NOT EXISTS dedupe
    scheduler.start()

@app.get("/api/health")
def health():
    return {"status": "online"}

@app.get("/api/vessels")
def get_vessels():
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM watchlist_vessels ORDER BY name")
            return cur.fetchall()
        finally:
            cur.close()
    finally:
        conn.close()

@app.get("/api/events")
def get_events(limit: int = Query(50, ge=1, le=200)):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM osint_events ORDER BY created_at DESC LIMIT %s", (limit,))
            return cur.fetchall()
        finally:
            cur.close()
    finally:
        conn.close()

@app.post("/api/run-check")
def manual_check():
    for job in (cron_fetch_news, cron_fetch_gdelt, cron_fetch_aviation):
        try:
            job()
        except Exception:
            pass
    return {"status": "check_completed"}
