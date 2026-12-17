import os
import json
import httpx
import feedparser
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from apscheduler.schedulers.background import BackgroundScheduler

import dossier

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
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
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
                try:
                    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS osint_events_url_uniq ON osint_events(url) WHERE url IS NOT NULL")
                    conn.commit()
                except Exception:
                    conn.rollback()  # existing duplicates or DB not ready: keep fallback dedupe
                cur.execute(
                    """CREATE TABLE IF NOT EXISTS dossier_items (
                        id SERIAL PRIMARY KEY,
                        category VARCHAR(40) NOT NULL,
                        title TEXT NOT NULL,
                        summary TEXT NOT NULL DEFAULT '',
                        body TEXT NOT NULL DEFAULT '',
                        source_name TEXT NOT NULL DEFAULT '',
                        source_url TEXT,
                        event_date VARCHAR(40) NOT NULL DEFAULT '',
                        confidence VARCHAR(20) NOT NULL DEFAULT 'B2',
                        tags JSONB NOT NULL DEFAULT '[]'::jsonb,
                        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
                        content_hash VARCHAR(64) NOT NULL UNIQUE,
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        updated_at TIMESTAMPTZ DEFAULT NOW()
                    )"""
                )
                cur.execute("CREATE INDEX IF NOT EXISTS dossier_items_category_idx ON dossier_items(category)")
                conn.commit()
            finally:
                cur.close()
        finally:
            conn.close()
    except Exception:
        pass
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


class DossierImportRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=500000)
    format: str = Field("auto", pattern="^(auto|json|markdown)$")
    source_label: str = Field("NotebookLM", max_length=120)
    replace_all: bool = False


def _first_col(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return next(iter(row.values()))
    return row[0]


@app.get("/api/dossier")
def get_dossier(
    category: str | None = None,
    q: str | None = None,
    limit: int = Query(200, ge=1, le=500),
):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT category, COUNT(*) AS cnt FROM dossier_items GROUP BY category")
            counts_rows = cur.fetchall()
            counts = {r["category"]: int(r["cnt"]) for r in counts_rows}
            total = sum(counts.values())

            clauses = []
            params = []
            if category and category.strip() and category.strip().upper() != "ALL":
                clauses.append("category = %s")
                params.append(dossier.normalize_category(category))
            if q and q.strip():
                pattern = f"%{q.strip()}%"
                clauses.append("(title ILIKE %s OR summary ILIKE %s OR body ILIKE %s OR source_name ILIKE %s)")
                params.extend([pattern, pattern, pattern, pattern])

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(limit)
            cur.execute(
                f"""SELECT id, category, title, summary, body, source_name, source_url,
                           event_date, confidence, tags, metadata, content_hash, created_at, updated_at
                    FROM dossier_items
                    {where_sql}
                    ORDER BY updated_at DESC, id DESC
                    LIMIT %s""",
                tuple(params),
            )
            items = cur.fetchall()
            return {"total": total, "counts": counts, "items": items}
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/dossier/import")
def import_dossier(req: DossierImportRequest):
    try:
        parsed_items = dossier.parse_notebook_payload(
            req.content, fmt=req.format, default_source=req.source_label
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not parsed_items:
        raise HTTPException(status_code=422, detail="Geen geldige dossier-items gevonden.")

    inserted = 0
    updated = 0
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            if req.replace_all:
                cur.execute("DELETE FROM dossier_items")
            for item in parsed_items:
                cur.execute(
                    """INSERT INTO dossier_items
                           (category, title, summary, body, source_name, source_url,
                            event_date, confidence, tags, metadata, content_hash)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                       ON CONFLICT (content_hash) DO UPDATE SET
                           summary = EXCLUDED.summary,
                           body = EXCLUDED.body,
                           source_name = EXCLUDED.source_name,
                           source_url = COALESCE(EXCLUDED.source_url, dossier_items.source_url),
                           event_date = CASE WHEN EXCLUDED.event_date <> '' THEN EXCLUDED.event_date ELSE dossier_items.event_date END,
                           confidence = EXCLUDED.confidence,
                           tags = EXCLUDED.tags,
                           metadata = EXCLUDED.metadata,
                           updated_at = NOW()
                       RETURNING (xmax = 0) AS inserted""",
                    (
                        item["category"],
                        item["title"],
                        item["summary"],
                        item["body"],
                        item["source_name"],
                        item["source_url"],
                        item["event_date"],
                        item["confidence"],
                        json.dumps(item["tags"]),
                        json.dumps(item["metadata"]),
                        item["content_hash"],
                    ),
                )
                if _first_col(cur.fetchone()):
                    inserted += 1
                else:
                    updated += 1
            cur.execute("SELECT COUNT(*) AS total FROM dossier_items")
            total = int(_first_col(cur.fetchone()) or 0)
            conn.commit()
            return {"inserted": inserted, "updated": updated, "total": total}
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.delete("/api/dossier/{item_id}")
def delete_dossier_item(item_id: int):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM dossier_items WHERE id = %s RETURNING id", (item_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Dossier-item niet gevonden.")
            conn.commit()
            return {"deleted": item_id}
        except HTTPException:
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.get("/api/dossier/export")
def export_dossier():
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT id, category, title, summary, body, source_name, source_url,
                          event_date, confidence, tags, metadata, content_hash, created_at, updated_at
                   FROM dossier_items
                   ORDER BY category, updated_at DESC, id DESC"""
            )
            rows = cur.fetchall()
            payload = jsonable_encoder(
                {
                    "exported_at": datetime.now(timezone.utc).isoformat(),
                    "count": len(rows),
                    "items": rows,
                }
            )
            return JSONResponse(
                content=payload,
                headers={
                    "Content-Disposition": 'attachment; filename="osint-dossier-export.json"'
                },
            )
        finally:
            cur.close()
    finally:
        conn.close()
