from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import os
import json
import threading
import time
import httpx
import feedparser
import psycopg2
from psycopg2.extras import RealDictCursor
from psycopg2.pool import ThreadedConnectionPool
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from apscheduler.schedulers.background import BackgroundScheduler

import actions
import dossier
import drive_sync

logger = logging.getLogger(__name__)
DRIVE_SYNC_LOCK = threading.Lock()
GAP_SCAN_LOCK = threading.Lock()
RUN_CHECK_LOCK = threading.Lock()
PROGRESS_LOCK = threading.Lock()
_CHECK_CTX = threading.local()

DRIVE_SYNC_PROGRESS: dict = {
    "running": False,
    "phase": "idle",
    "processed": 0,
    "total": 0,
    "percent": 0,
    "current_file": "",
    "synced": 0,
    "unchanged": 0,
    "removed": 0,
    "errors": 0,
    "updated_at": None,
}
RUN_CHECK_PROGRESS: dict = {
    "running": False,
    "step": 0,
    "total_steps": 0,
    "percent": 0,
    "current_job": "",
    "jobs_completed": [],
    "updated_at": None,
}


def _update_progress(state: dict, **fields) -> None:
    with PROGRESS_LOCK:
        state.update(fields)
        state["updated_at"] = datetime.now(timezone.utc).isoformat()


def _snapshot_progress(state: dict) -> dict:
    with PROGRESS_LOCK:
        snap = dict(state)
        if "jobs_completed" in snap and isinstance(snap["jobs_completed"], list):
            snap["jobs_completed"] = list(snap["jobs_completed"])
        return snap


def _make_drive_progress_cb():
    def _cb(info: dict):
        phase = str(info.get("phase") or "syncing")
        processed = int(info.get("processed") or 0)
        total = int(info.get("total") or 0)
        if phase == "completed":
            pct = 100
        elif total > 0:
            pct = max(0, min(100, int((processed / total) * 100)))
        else:
            pct = 0
        _update_progress(
            DRIVE_SYNC_PROGRESS,
            running=(phase not in ("completed", "error", "idle")),
            phase=phase,
            processed=processed,
            total=total,
            percent=pct,
            current_file=str(info.get("current_file") or ""),
            synced=int(info.get("synced") or 0),
            unchanged=int(info.get("unchanged") or 0),
            removed=int(info.get("removed") or 0),
            errors=int(info.get("errors") or 0),
        )
    return _cb

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://osint:osintpass@db:5432/crimedesk")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
actions.configure_http_logging_safety()
GDRIVE_FOLDER_ID = os.getenv("GDRIVE_FOLDER_ID", "").strip()
GDRIVE_SERVICE_ACCOUNT_FILE = os.getenv("GDRIVE_SERVICE_ACCOUNT_FILE", "/run/secrets/drive-sa.json").strip()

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
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

_DB_POOL_LOCK = threading.Lock()
_DB_POOL: ThreadedConnectionPool | None = None


class _PooledConnection:
    """Thin proxy returning a pooled psycopg2 connection cleanly on close()."""

    def __init__(self, pool: ThreadedConnectionPool, raw_conn):
        self._pool = pool
        self._raw = raw_conn
        self._released = False

    def cursor(self, *args, **kwargs):
        return self._raw.cursor(*args, **kwargs)

    def commit(self):
        return self._raw.commit()

    def rollback(self):
        return self._raw.rollback()

    def close(self):
        if self._released:
            return
        self._released = True
        rollback_failed = False
        try:
            if not getattr(self._raw, "closed", 0):
                self._raw.rollback()
        except Exception:
            rollback_failed = True
        try:
            self._pool.putconn(
                self._raw,
                close=rollback_failed or bool(getattr(self._raw, "closed", 0)),
            )
        except Exception:
            pass

    def __getattr__(self, name: str):
        return getattr(self._raw, name)


def _get_pool() -> ThreadedConnectionPool:
    global _DB_POOL
    if _DB_POOL is None:
        with _DB_POOL_LOCK:
            if _DB_POOL is None:
                _DB_POOL = ThreadedConnectionPool(
                    minconn=2,
                    maxconn=16,
                    dsn=DATABASE_URL,
                    cursor_factory=RealDictCursor,
                )
    return _DB_POOL


def close_db_pool() -> None:
    global _DB_POOL
    with _DB_POOL_LOCK:
        if _DB_POOL is not None:
            try:
                _DB_POOL.closeall()
            except Exception:
                pass
            _DB_POOL = None


def get_conn():
    pool = _get_pool()
    for attempt in range(15):
        try:
            return _PooledConnection(pool, pool.getconn())
        except psycopg2.pool.PoolError:
            if attempt >= 14:
                raise
            time.sleep(0.1)


def _record_layer_status(layer: str, status: str, detail: str, count: int = 0) -> None:
    """Persist last execution telemetry for an OSINT engine layer in app_settings."""
    payload = json.dumps(
        {
            "status": str(status)[:20],
            "detail": str(detail)[:240],
            "count": int(count or 0),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    conn = None
    try:
        conn = get_conn()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO app_settings (key, value, updated_at)
                   VALUES (%s, %s, NOW())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()""",
                (f"layer_status_{layer}", payload),
            )
            conn.commit()
        finally:
            cur.close()
    except Exception as exc:
        logger.debug("Skipping layer telemetry write for %s: %s", layer, type(exc).__name__)
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

def send_alert(message: str) -> bool:
    ok, _ = actions.send_telegram_message(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, message)
    return ok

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

def cron_fetch_news() -> bool:
    queries = [
        "Jos Leijdekkers",
        "Bolle Jos Sierra Leone",
        "Maada Bio Leijdekkers",
        "Arconian cocaine",
        "Tema Port cocaine",
        "Duazon Liberia",
        "Sierra Leone Bio Adebayor",
    ]
    fetched_entries: list[tuple[str, str | None, str | None]] = []
    feed_errors = 0

    def _fetch_rss(q: str) -> list[tuple[str, str | None, str | None]]:
        rss_url = f"https://news.google.com/rss/search?q={q.replace(' ', '+')}&hl=nl&gl=NL&ceid=NL:nl"
        resp = httpx.get(rss_url, timeout=8, follow_redirects=True)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}")
        feed = feedparser.parse(resp.text)
        return [
            ("RSS", getattr(entry, "title", None), dossier.sanitize_url(getattr(entry, "link", None)))
            for entry in list(feed.entries[:5])
        ]

    with httpx.Client(follow_redirects=True, timeout=8) as client:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(_fetch_rss, q) for q in queries]
            reg_fut = pool.submit(actions.fetch_regional_feeds, client, True)
            for fut in as_completed(futs):
                try:
                    fetched_entries.extend(fut.result())
                except Exception:
                    feed_errors += 1
            try:
                for ent in reg_fut.result() or []:
                    if actions.count_target_keyword_hits(ent["title"]) > 0:
                        fetched_entries.append((f"REGIONAL:{ent['source_name']}", ent["title"], ent["url"]))
            except Exception:
                pass

    total_fetched = len(fetched_entries)
    if total_fetched == 0 and feed_errors == len(queries):
        _record_layer_status("rss", "WARN", "RSS feeds niet bereikbaar", 0)
        return False

    new_hits = 0
    alerts = []
    try:
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                for src, title, link in fetched_entries:
                    if insert_event(cur, src, title, link, alerts):
                        new_hits += 1
                if not getattr(_CHECK_CTX, "in_manual_check", False):
                    cur.execute(
                        "INSERT INTO check_runs (trigger_type, stoplicht_status, summary) VALUES (%s, %s, %s)",
                        ("CRON", "GROEN", f"RSS + Regionale ronde voltooid: {new_hits} nieuwe berichten."),
                    )
                conn.commit()
            finally:
                cur.close()
        finally:
            conn.close()
        _record_layer_status("rss", "OK", f"{total_fetched} opgehaald (NL+WA), {new_hits} nieuw", total_fetched)
        for a in alerts:
            send_alert(a)
        return True
    except Exception as exc:
        logger.warning("RSS DB store failed: %s", type(exc).__name__)
        _record_layer_status("rss", "WARN", f"RSS fout ({type(exc).__name__})", total_fetched)
        return False

GDELT_QUERY = '("Jos Leijdekkers" OR "Tema Port" cocaine OR "Sierra Leone" Bio OR "Duazon" Liberia)'

def cron_fetch_gdelt() -> bool:
    try:
        r = httpx.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": GDELT_QUERY, "mode": "artlist", "maxrecords": 10, "format": "json"},
            timeout=15,
        )
        if r.status_code != 200:
            _record_layer_status("gdelt", "WARN", f"GDELT HTTP {r.status_code}", 0)
            return False
        articles = r.json().get("articles") or []
        alerts = []
        new_hits = 0
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                for a in articles:
                    if insert_event(cur, "GDELT", a.get("title"), a.get("url"), alerts):
                        new_hits += 1
                conn.commit()
            finally:
                cur.close()
        finally:
            conn.close()
        _record_layer_status("gdelt", "OK", f"{len(articles)} artikelen, {new_hits} nieuw", len(articles))
        for a in alerts:
            send_alert(a)
        return True
    except Exception as exc:
        _record_layer_status("gdelt", "WARN", f"GDELT fout ({type(exc).__name__})", 0)
        return False

WEST_AFRICA_HUBS: tuple[tuple[str, float, float], ...] = (
    ("FNA", 8.616, -13.195),
    ("ROB", 6.234, -10.362),
    ("OXB", 11.894, -15.653),
    ("ACC", 5.605, -0.166),
    ("DSS", 14.670, -17.073),
)


def cron_fetch_aviation() -> bool:
    def _query_hub(hub_code: str, lat: float, lon: float) -> list[dict]:
        resp = httpx.get(f"https://api.adsb.lol/v2/point/{lat}/{lon}/200", timeout=6)
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}")
        ac = resp.json().get("ac") or []
        return [{**item, "_hub": hub_code} for item in ac if isinstance(item, dict)]

    dedup: dict[str, dict] = {}
    hub_ok = 0
    with ThreadPoolExecutor(max_workers=len(WEST_AFRICA_HUBS)) as pool:
        futs = [pool.submit(_query_hub, code, lat, lon) for code, lat, lon in WEST_AFRICA_HUBS]
        for fut in as_completed(futs):
            try:
                rows = fut.result()
                hub_ok += 1
                for item in rows:
                    key = str(item.get("hex") or item.get("r") or item.get("flight") or len(dedup)).strip().lower()
                    if key and key not in dedup:
                        dedup[key] = item
            except Exception:
                pass

    if hub_ok > 0:
        flagged = []
        samples = []
        for item in dedup.values():
            reg = str(item.get("r") or "").strip().upper()
            callsign = str(item.get("flight") or "").strip()
            hub = str(item.get("_hub") or "")
            if reg.startswith(("7Q-", "ZS-")):
                flagged.append(f"{reg} ({hub})")
            if len(samples) < 5:
                label = callsign or reg or str(item.get("hex") or "")
                if label:
                    samples.append(f"{label}@{hub}")
        sev = "ORANJE" if flagged else "GROEN"
        total_ac = len(dedup)
        summary = f"adsb.lol 5-hubs: {total_ac} toestellen" + (f" [ALERT {', '.join(flagged)}]" if flagged else "")
        try:
            conn = get_conn()
            try:
                cur = conn.cursor()
                try:
                    cur.execute(
                        """INSERT INTO osint_events (source, category, title, raw_payload, severity)
                           VALUES (%s, %s, %s, %s, %s)""",
                        ("ADSB.LOL", "AVIATION", summary, json.dumps({"count": total_ac, "hubs_ok": hub_ok, "flagged": flagged, "samples": samples}), sev),
                    )
                    conn.commit()
                finally:
                    cur.close()
            finally:
                conn.close()
        except Exception as exc:
            _record_layer_status("aviation", "WARN", f"adsb.lol DB fout ({type(exc).__name__})", 0)
            return False
        _record_layer_status("aviation", "OK", f"adsb.lol: {total_ac} toestellen ({hub_ok}/5 hubs)", total_ac)
        if flagged:
            send_alert(f"[ORANJE] Luchtvaart WATCHLIST hit ({', '.join(flagged)}) op West-Afrika corridor!")
        return True

    # Fallback to OpenSky only if all 5 adsb.lol hubs failed
    url = "https://opensky-network.org/api/states/all?lamin=4.5&lomin=-18.0&lamax=15.5&lomax=1.0"
    try:
        r = httpx.get(url, timeout=10)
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
            _record_layer_status("aviation", "OK", f"OpenSky fallback: {len(states)} toestellen", len(states))
            return True
        _record_layer_status("aviation", "WARN", f"adsb.lol & OpenSky HTTP {r.status_code}", 0)
        return False
    except Exception:
        _record_layer_status("aviation", "WARN", "adsb.lol & OpenSky rate-limit/timeout", 0)
        return False

def _run_drive_sync_locked(force: bool) -> dict:
    """Execute Google Drive sync while caller holds DRIVE_SYNC_LOCK."""
    _update_progress(
        DRIVE_SYNC_PROGRESS,
        running=True,
        phase="starting",
        processed=0,
        total=0,
        percent=0,
        current_file="",
        synced=0,
        unchanged=0,
        removed=0,
        errors=0,
    )
    try:
        res = drive_sync.sync_drive_to_db(
            get_conn,
            GDRIVE_FOLDER_ID,
            GDRIVE_SERVICE_ACCOUNT_FILE,
            force=force,
            progress_cb=_make_drive_progress_cb(),
        )
        _record_layer_status(
            "drive",
            "OK",
            f"{int(res.get('total') or 0)} docs ({int(res.get('synced') or 0)} bijgewerkt)",
            int(res.get("total") or 0),
        )
        return res
    except Exception as exc:
        _update_progress(DRIVE_SYNC_PROGRESS, running=False, phase="error")
        _record_layer_status("drive", "ERROR", f"Sync fout ({type(exc).__name__})", 0)
        raise
    finally:
        _update_progress(DRIVE_SYNC_PROGRESS, running=False)


def cron_sync_drive() -> bool:
    if not GDRIVE_FOLDER_ID or not os.path.isfile(GDRIVE_SERVICE_ACCOUNT_FILE):
        return False
    if not DRIVE_SYNC_LOCK.acquire(blocking=False):
        return False
    try:
        _run_drive_sync_locked(force=False)
        return True
    except Exception:
        logger.exception("Scheduled Google Drive sync failed")
        return False
    finally:
        DRIVE_SYNC_LOCK.release()


def cron_scan_open_gaps():
    if not GAP_SCAN_LOCK.acquire(blocking=False):
        return
    try:
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                cur.execute("SELECT id FROM intelligence_gaps WHERE status <> 'Gesloten' ORDER BY id")
                gap_ids = [r["id"] for r in cur.fetchall()]
            finally:
                cur.close()
        finally:
            conn.close()
        with httpx.Client(follow_redirects=True) as http_client:
            for gid in gap_ids:
                try:
                    actions.scan_gap_in_db(
                        get_conn,
                        gid,
                        classify,
                        send_alert_fn=send_alert,
                        notify_telegram=True,
                        http_client=http_client,
                    )
                except Exception:
                    logger.exception("Scheduled gap scan failed for gap %s", gid)
    finally:
        GAP_SCAN_LOCK.release()


scheduler = BackgroundScheduler()
scheduler.add_job(cron_fetch_news, "interval", minutes=30, id="news_cron")
scheduler.add_job(cron_fetch_gdelt, "interval", minutes=30, id="gdelt_cron")
scheduler.add_job(cron_fetch_aviation, "interval", minutes=15, id="aviation_cron")
scheduler.add_job(cron_sync_drive, "interval", minutes=30, id="drive_cron")
scheduler.add_job(cron_scan_open_gaps, "interval", minutes=60, id="gaps_cron")

def _run_schema_step(conn, cur, label: str, fn) -> bool:
    """Execute one schema/seed step in isolation so failures don't roll back earlier steps."""
    try:
        fn(cur)
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        logger.exception("Schema initialization step failed: %s", label)
        return False


def ensure_schema(max_attempts: int = 10, delay: float = 1.0) -> None:
    """Connect to PostgreSQL (with brief readiness retry) and idempotently create/seed tables."""
    conn = None
    attempts = max(1, max_attempts)
    for attempt in range(1, attempts + 1):
        try:
            conn = get_conn()
            break
        except psycopg2.OperationalError as exc:
            if attempt >= attempts:
                logger.exception("Database unavailable after %d attempts during startup", attempts)
                return
            logger.warning("Database not ready (attempt %d/%d): %s", attempt, attempts, exc)
            if delay > 0:
                time.sleep(delay)
        except Exception:
            logger.exception("Unexpected error connecting to database during startup")
            return

    if conn is None:
        return

    def step_events_idx(cur):
        cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS osint_events_url_uniq ON osint_events(url) WHERE url IS NOT NULL")
        cur.execute("CREATE INDEX IF NOT EXISTS osint_events_cat_created_idx ON osint_events(category, created_at DESC)")
        cur.execute("CREATE INDEX IF NOT EXISTS check_runs_ran_at_idx ON check_runs(ran_at DESC)")

    def step_dossier_items(cur):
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

    def step_dossier_documents(cur):
        cur.execute(
            """CREATE TABLE IF NOT EXISTS dossier_documents (
                id SERIAL PRIMARY KEY,
                drive_file_id VARCHAR(128) NOT NULL UNIQUE,
                name TEXT NOT NULL,
                mime_type VARCHAR(255) NOT NULL DEFAULT '',
                folder_path TEXT NOT NULL DEFAULT '',
                category VARCHAR(40) NOT NULL DEFAULT 'BRON',
                web_view_link TEXT,
                file_size BIGINT NOT NULL DEFAULT 0,
                drive_modified_time TIMESTAMPTZ,
                content_sha256 VARCHAR(64) NOT NULL DEFAULT '',
                full_text TEXT NOT NULL DEFAULT '',
                page_count INTEGER NOT NULL DEFAULT 0,
                char_count INTEGER NOT NULL DEFAULT 0,
                synced_at TIMESTAMPTZ DEFAULT NOW()
            )"""
        )
        cur.execute("CREATE INDEX IF NOT EXISTS dossier_documents_category_idx ON dossier_documents(category)")
        cur.execute(
            """CREATE INDEX IF NOT EXISTS dossier_documents_fts_idx ON dossier_documents
               USING GIN (to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')))"""
        )

    def step_action_tables(cur):
        cur.execute(
            """CREATE TABLE IF NOT EXISTS app_settings (
                key VARCHAR(64) PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )"""
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS intelligence_gaps (
                id INTEGER PRIMARY KEY,
                priority VARCHAR(20) NOT NULL DEFAULT 'HOOG',
                title TEXT NOT NULL,
                why TEXT NOT NULL DEFAULT '',
                status VARCHAR(30) NOT NULL DEFAULT 'Open',
                notes TEXT NOT NULL DEFAULT '',
                scan_queries JSONB NOT NULL DEFAULT '[]'::jsonb,
                pivots JSONB NOT NULL DEFAULT '[]'::jsonb,
                last_scanned_at TIMESTAMPTZ,
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )"""
        )
        cur.execute(
            """CREATE TABLE IF NOT EXISTS gap_findings (
                id SERIAL PRIMARY KEY,
                gap_id INTEGER NOT NULL REFERENCES intelligence_gaps(id) ON DELETE CASCADE,
                source_type VARCHAR(20) NOT NULL,
                title TEXT NOT NULL,
                snippet TEXT NOT NULL DEFAULT '',
                url TEXT,
                doc_id INTEGER,
                severity VARCHAR(20) NOT NULL DEFAULT 'GROEN',
                status VARCHAR(20) NOT NULL DEFAULT 'NIEUW',
                finding_hash VARCHAR(64) NOT NULL UNIQUE,
                found_at TIMESTAMPTZ DEFAULT NOW()
            )"""
        )
        cur.execute("CREATE INDEX IF NOT EXISTS gap_findings_gap_idx ON gap_findings(gap_id, status)")
        cur.execute("CREATE INDEX IF NOT EXISTS gap_findings_found_at_idx ON gap_findings(found_at DESC)")
        cur.execute(
            """CREATE TABLE IF NOT EXISTS evidence_vault (
                id SERIAL PRIMARY KEY,
                external_id VARCHAR(64) UNIQUE,
                title TEXT NOT NULL,
                item_type VARCHAR(60) NOT NULL DEFAULT 'Geverifieerd Feit',
                url TEXT,
                admiralty VARCHAR(10) NOT NULL DEFAULT 'B2',
                description TEXT NOT NULL DEFAULT '',
                sha256_hash VARCHAR(64) NOT NULL,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )"""
        )

    def step_seed_defaults(cur):
        actions.seed_defaults(cur)

    try:
        cur = conn.cursor()
        try:
            _run_schema_step(conn, cur, "osint_events_url_uniq", step_events_idx)
            _run_schema_step(conn, cur, "dossier_items", step_dossier_items)
            _run_schema_step(conn, cur, "dossier_documents", step_dossier_documents)
            if _run_schema_step(conn, cur, "action_engine_tables", step_action_tables):
                _run_schema_step(conn, cur, "action_engine_seed", step_seed_defaults)
        finally:
            cur.close()
    finally:
        conn.close()


@app.on_event("startup")
def startup_event():
    ensure_schema()
    if not scheduler.running:
        scheduler.start()


@app.on_event("shutdown")
def shutdown_event():
    close_db_pool()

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

@app.get("/api/run-check/progress")
def get_run_check_progress():
    return _snapshot_progress(RUN_CHECK_PROGRESS)


@app.post("/api/run-check")
def manual_check(jobs: str | None = None):
    available_jobs = {
        "news": cron_fetch_news,
        "gdelt": cron_fetch_gdelt,
        "aviation": cron_fetch_aviation,
        "drive": cron_sync_drive,
    }
    if jobs is not None:
        selected_names = list(dict.fromkeys(j.strip().lower() for j in jobs.split(",") if j.strip()))
        if not selected_names:
            raise HTTPException(status_code=422, detail="Geen geldige job-namen opgegeven.")
        invalid = [j for j in selected_names if j not in available_jobs]
        if invalid:
            raise HTTPException(
                status_code=422,
                detail=f"Ongeldige job-naam: {', '.join(invalid)}.",
            )
    else:
        selected_names = ["news", "gdelt", "aviation", "drive"]

    if not RUN_CHECK_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="OSINT-check is al bezig.")

    total_steps = len(selected_names)
    results_by_name: dict[str, bool] = {}

    def _run_job_in_worker(jname: str) -> tuple[str, bool]:
        _CHECK_CTX.in_manual_check = True
        try:
            res = available_jobs[jname]()
            return jname, (res is not False)
        except Exception:
            logger.exception("Manual check job %s failed", jname)
            return jname, False
        finally:
            _CHECK_CTX.in_manual_check = False

    try:
        _update_progress(
            RUN_CHECK_PROGRESS,
            running=True,
            step=0,
            total_steps=total_steps,
            percent=0,
            current_job=selected_names[0] if selected_names else "",
            jobs_completed=[],
        )
        done_count = 0
        with ThreadPoolExecutor(max_workers=min(4, max(1, total_steps))) as pool:
            futs = [pool.submit(_run_job_in_worker, name) for name in selected_names]
            for fut in as_completed(futs):
                jname, ok = fut.result()
                results_by_name[jname] = ok
                done_count += 1
                remaining = [n for n in selected_names if n not in results_by_name]
                _update_progress(
                    RUN_CHECK_PROGRESS,
                    running=True,
                    step=done_count,
                    total_steps=total_steps,
                    percent=int((done_count / max(1, total_steps)) * 100),
                    current_job=remaining[0] if remaining else "",
                    jobs_completed=[n for n in selected_names if results_by_name.get(n) is True],
                )
        jobs_ran = [n for n in selected_names if results_by_name.get(n) is True]
        jobs_failed = [n for n in selected_names if results_by_name.get(n) is False]
        if jobs_ran and jobs_ran != ["aviation"]:
            conn = None
            try:
                conn = get_conn()
                cur = conn.cursor()
                try:
                    cur.execute("SELECT value FROM app_settings WHERE key = 'stoplicht'")
                    st_row = cur.fetchone()
                    st_val = st_row["value"] if isinstance(st_row, dict) and st_row.get("value") else "ORANJE"
                    note = f" (overgeslagen/waarschuwing: {', '.join(jobs_failed)})" if jobs_failed else ""
                    cur.execute(
                        "INSERT INTO check_runs (trigger_type, stoplicht_status, summary) VALUES (%s, %s, %s)",
                        ("MANUAL", st_val, f"Server OSINT-check voltooid ({', '.join(jobs_ran)}){note}."),
                    )
                    conn.commit()
                finally:
                    cur.close()
            except Exception:
                logger.debug("Skipping manual_check check_runs insert", exc_info=True)
                if conn is not None:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        resp = {"status": "check_completed", "jobs": jobs_ran}
        if jobs_failed:
            resp["jobs_failed"] = jobs_failed
        return resp
    finally:
        _update_progress(
            RUN_CHECK_PROGRESS,
            running=False,
            current_job="",
            jobs_completed=[n for n in selected_names if results_by_name.get(n) is True],
        )
        RUN_CHECK_LOCK.release()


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
            conn.rollback()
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


@app.get("/api/drive/status")
def drive_status():
    folder_configured = bool(GDRIVE_FOLDER_ID)
    credentials_present = bool(GDRIVE_SERVICE_ACCOUNT_FILE and os.path.isfile(GDRIVE_SERVICE_ACCOUNT_FILE))
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT COUNT(*) AS doc_count,
                          COALESCE(SUM(char_count), 0) AS total_chars,
                          MAX(synced_at) AS last_synced_at
                   FROM dossier_documents"""
            )
            row = cur.fetchone() or {}
            last_synced = row.get("last_synced_at") if isinstance(row, dict) else None
            return {
                "configured": folder_configured and credentials_present,
                "folder_configured": folder_configured,
                "credentials_present": credentials_present,
                "document_count": int(row.get("doc_count", 0) if isinstance(row, dict) else row[0]),
                "total_chars": int(row.get("total_chars", 0) if isinstance(row, dict) else row[1]),
                "last_synced_at": last_synced.isoformat() if hasattr(last_synced, "isoformat") else last_synced,
            }
        finally:
            cur.close()
    finally:
        conn.close()


@app.get("/api/drive/sync/progress")
def get_drive_sync_progress():
    return _snapshot_progress(DRIVE_SYNC_PROGRESS)


@app.post("/api/drive/sync")
def trigger_drive_sync(force: bool = False):
    if not GDRIVE_FOLDER_ID or not os.path.isfile(GDRIVE_SERVICE_ACCOUNT_FILE):
        raise HTTPException(
            status_code=503,
            detail="Google Drive sync is nog niet geconfigureerd (zet GDRIVE_FOLDER_ID en drive-sa.json).",
        )
    if not DRIVE_SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Google Drive sync is al bezig.")
    try:
        return _run_drive_sync_locked(force=force)
    except Exception as exc:
        logger.exception("Manual Google Drive sync failed")
        raise HTTPException(
            status_code=502,
            detail=f"Google Drive sync mislukt ({type(exc).__name__}).",
        ) from exc
    finally:
        DRIVE_SYNC_LOCK.release()


@app.get("/api/documents")
def list_documents(
    category: str | None = None,
    q: str | None = None,
    limit: int = Query(100, ge=1, le=500),
):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT category, COUNT(*) AS cnt FROM dossier_documents GROUP BY category")
            counts_rows = cur.fetchall()
            counts = {r["category"]: int(r["cnt"]) for r in counts_rows}
            total = sum(counts.values())

            clauses = []
            select_params: list = []
            where_params: list = []
            clean_q = (q or "").strip()

            if clean_q:
                snippet_sql = """COALESCE(
                    NULLIF(ts_headline('simple', full_text, plainto_tsquery('simple', %s), 'MaxWords=45, MinWords=15, StartSel=<<, StopSel=>>'), ''),
                    LEFT(full_text, 350)
                ) AS snippet"""
                select_params.append(clean_q)
                like_pat = f"%{clean_q}%"
                clauses.append(
                    "(to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')) @@ plainto_tsquery('simple', %s) OR name ILIKE %s OR folder_path ILIKE %s OR full_text ILIKE %s)"
                )
                where_params.extend([clean_q, like_pat, like_pat, like_pat])
            else:
                snippet_sql = "LEFT(full_text, 350) AS snippet"

            if category and category.strip() and category.strip().upper() != "ALL":
                clauses.append("category = %s")
                where_params.append(dossier.normalize_category(category))

            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params = tuple(select_params + where_params + [limit])
            cur.execute(
                f"""SELECT id, drive_file_id, name, mime_type, folder_path, category,
                           web_view_link, file_size, drive_modified_time, content_sha256,
                           page_count, char_count, synced_at, {snippet_sql}
                    FROM dossier_documents
                    {where_sql}
                    ORDER BY drive_modified_time DESC NULLS LAST, id DESC
                    LIMIT %s""",
                params,
            )
            docs = cur.fetchall()
            return {"total": total, "counts": counts, "documents": docs}
        finally:
            cur.close()
    finally:
        conn.close()


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: int):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """SELECT id, drive_file_id, name, mime_type, folder_path, category,
                          web_view_link, file_size, drive_modified_time, content_sha256,
                          full_text, page_count, char_count, synced_at
                   FROM dossier_documents
                   WHERE id = %s""",
                (doc_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Document niet gevonden.")
            return row
        finally:
            cur.close()
    finally:
        conn.close()


class StoplichtUpdate(BaseModel):
    stoplicht: str = Field(..., pattern="^(GROEN|ORANJE|ROOD)$")


class GapPatchRequest(BaseModel):
    status: str | None = None
    notes: str | None = Field(None, max_length=8000)
    priority: str | None = None
    scan_queries: list[str] | None = None


class FindingPatchRequest(BaseModel):
    status: str = Field(..., pattern="^(NIEUW|GEVERIFIEERD|GENEGEERD)$")


class FindingPromoteRequest(BaseModel):
    admiralty: str = Field("B2", pattern="^[A-F][1-6]$")
    item_type: str = Field("Geverifieerd Feit", min_length=1, max_length=60)


class VaultCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=400)
    item_type: str = Field("Geverifieerd Feit", min_length=1, max_length=60)
    url: str | None = Field(None, max_length=1000)
    admiralty: str = Field("B2", pattern="^[A-F][1-6]$")
    description: str = Field("", max_length=8000)


class LogbookCreateRequest(BaseModel):
    trigger_type: str = Field("MANUAL", max_length=20)
    stoplicht_status: str = Field("ORANJE", pattern="^(GROEN|ORANJE|ROOD)$")
    summary: str = Field(..., min_length=1, max_length=2000)


class VesselUpsertRequest(BaseModel):
    imo: str = Field(..., min_length=3, max_length=20, pattern="^[a-zA-Z0-9_-]+$")
    mmsi: str | None = Field(None, max_length=20)
    name: str = Field(..., min_length=1, max_length=100)
    flag: str = Field("", max_length=100)
    last_known_location: str = Field("", max_length=255)
    risk_level: str = Field("MONITOR", max_length=20)


@app.get("/api/state")
def get_app_state():
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT value FROM app_settings WHERE key = 'stoplicht'")
            row = cur.fetchone()
            stoplicht = row["value"] if isinstance(row, dict) and row.get("value") else "ORANJE"

            cur.execute(
                """SELECT id, trigger_type, stoplicht_status, ran_at, summary
                   FROM check_runs
                   ORDER BY ran_at DESC, id DESC
                   LIMIT 1"""
            )
            last_check = cur.fetchone()

            cur.execute("SELECT key, value FROM app_settings WHERE key LIKE 'layer_status_%'")
            layer_settings: dict[str, dict] = {}
            for srow in cur.fetchall() or []:
                key = str(srow.get("key") or "")
                lname = key.removeprefix("layer_status_")
                try:
                    parsed = json.loads(srow.get("value") or "{}")
                    if isinstance(parsed, dict):
                        layer_settings[lname] = parsed
                except Exception:
                    pass

            cur.execute("SELECT COUNT(*) AS cnt, MAX(synced_at) AS ts FROM dossier_documents")
            drow = cur.fetchone() or {}
            doc_cnt = int(drow.get("cnt") or 0)
            doc_ts = drow.get("ts")

            cur.execute(
                """SELECT source, COUNT(*) AS cnt, MAX(created_at) AS ts
                   FROM osint_events
                   WHERE category = 'NEWS'
                   GROUP BY source"""
            )
            news_by_src = {str(r["source"]).upper(): r for r in (cur.fetchall() or []) if r.get("source")}

            cur.execute(
                """SELECT COUNT(*) AS cnt, MAX(created_at) AS ts
                   FROM osint_events
                   WHERE category = 'AVIATION'"""
            )
            av_row = cur.fetchone() or {}
            av_cnt = int(av_row.get("cnt") or 0)
            av_ts = av_row.get("ts")
            cur.execute(
                """SELECT title FROM osint_events
                   WHERE category = 'AVIATION'
                   ORDER BY created_at DESC, id DESC
                   LIMIT 1"""
            )
            av_latest = cur.fetchone() or {}

            def _iso(val):
                return val.isoformat() if hasattr(val, "isoformat") else val

            def _safe_int(val, default: int = 0) -> int:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    return default

            def _merge_layer(name: str, fallback_cnt: int, fallback_detail: str, fallback_ts) -> dict:
                saved = layer_settings.get(name)
                if saved:
                    raw_cnt = saved.get("count")
                    cnt = _safe_int(raw_cnt, fallback_cnt) if raw_cnt is not None else fallback_cnt
                    return {
                        "status": str(saved.get("status") or "OK"),
                        "detail": str(saved.get("detail") or fallback_detail),
                        "count": cnt,
                        "checked_at": saved.get("checked_at") or _iso(fallback_ts),
                    }
                if fallback_cnt > 0:
                    return {
                        "status": "OK",
                        "detail": fallback_detail,
                        "count": int(fallback_cnt),
                        "checked_at": _iso(fallback_ts),
                    }
                return {"status": "IDLE", "detail": "", "count": 0, "checked_at": None}

            gdelt_fb = news_by_src.get("GDELT", {})
            rss_fb = news_by_src.get("RSS", {})
            gdelt_cnt = int(gdelt_fb.get("cnt") or 0)
            rss_cnt = int(rss_fb.get("cnt") or 0)

            layers = {
                "drive": _merge_layer("drive", doc_cnt, f"{doc_cnt} geïndexeerde documenten", doc_ts),
                "gdelt": _merge_layer("gdelt", gdelt_cnt, f"{gdelt_cnt} opgeslagen berichten", gdelt_fb.get("ts")),
                "rss": _merge_layer("rss", rss_cnt, f"{rss_cnt} opgeslagen berichten", rss_fb.get("ts")),
                "aviation": _merge_layer(
                    "aviation",
                    av_cnt,
                    str(av_latest.get("title") or f"{av_cnt} corridor-scans"),
                    av_ts,
                ),
            }

            cur.execute(
                """SELECT COUNT(*) AS total,
                          COALESCE(SUM(CASE WHEN status = 'Gesloten' THEN 1 ELSE 0 END), 0) AS closed,
                          COALESCE(SUM(CASE WHEN last_scanned_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS scanned,
                          MAX(last_scanned_at) AS last_scanned_at
                   FROM intelligence_gaps"""
            )
            grow = cur.fetchone() or {}
            cur.execute(
                """SELECT COUNT(*) AS total_findings,
                          COALESCE(SUM(CASE WHEN status = 'NIEUW' THEN 1 ELSE 0 END), 0) AS new_findings
                   FROM gap_findings"""
            )
            frow = cur.fetchone() or {}
            cur.execute("SELECT COUNT(*) AS cnt FROM watchlist_vessels")
            vrow = cur.fetchone() or {}

            return {
                "stoplicht": stoplicht,
                "telegram_configured": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
                "last_check": last_check,
                "layers": layers,
                "gaps_summary": {
                    "total": int(grow.get("total") or 0),
                    "closed": int(grow.get("closed") or 0),
                    "scanned": int(grow.get("scanned") or 0),
                    "last_scanned_at": _iso(grow.get("last_scanned_at")),
                    "total_findings": int(frow.get("total_findings") or 0),
                    "new_findings": int(frow.get("new_findings") or 0),
                },
                "vessels_count": int(vrow.get("cnt") or 0),
            }
        finally:
            cur.close()
    finally:
        conn.close()


@app.put("/api/state/stoplicht")
def update_stoplicht(req: StoplichtUpdate):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO app_settings (key, value, updated_at)
                   VALUES ('stoplicht', %s, NOW())
                   ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()""",
                (req.stoplicht,),
            )
            conn.commit()
            return {"stoplicht": req.stoplicht}
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.get("/api/gaps")
def list_gaps(include_ignored: bool = False):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM intelligence_gaps ORDER BY id")
            gaps = cur.fetchall()
            if include_ignored:
                cur.execute("SELECT * FROM gap_findings ORDER BY found_at DESC, id DESC")
            else:
                cur.execute(
                    "SELECT * FROM gap_findings WHERE status <> 'GENEGEERD' ORDER BY found_at DESC, id DESC"
                )
            findings_rows = cur.fetchall()
            by_gap: dict[int, list] = {}
            for f in findings_rows:
                by_gap.setdefault(int(f["gap_id"]), []).append(f)
            for g in gaps:
                g_findings = by_gap.get(int(g["id"]), [])
                g["findings"] = g_findings[:30]
                g["new_count"] = sum(1 for x in g_findings if x["status"] == "NIEUW")
            return {"gaps": gaps}
        finally:
            cur.close()
    finally:
        conn.close()


@app.patch("/api/gaps/{gap_id}")
def patch_gap(gap_id: int, req: GapPatchRequest):
    updates = []
    params: list = []
    if req.status is not None:
        if req.status not in actions.VALID_GAP_STATUS:
            raise HTTPException(status_code=422, detail="Ongeldige gat-status.")
        updates.append("status = %s")
        params.append(req.status)
    if req.notes is not None:
        updates.append("notes = %s")
        params.append(req.notes)
    if req.priority is not None:
        if req.priority not in actions.VALID_GAP_PRIORITY:
            raise HTTPException(status_code=422, detail="Ongeldige prioriteit.")
        updates.append("priority = %s")
        params.append(req.priority)
    if req.scan_queries is not None:
        clean_q = [str(q).strip()[:200] for q in req.scan_queries if str(q).strip()][:8]
        updates.append("scan_queries = %s::jsonb")
        params.append(json.dumps(clean_q))

    if not updates:
        raise HTTPException(status_code=422, detail="Geen wijzigingen opgegeven.")

    updates.append("updated_at = NOW()")
    params.append(gap_id)

    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                f"UPDATE intelligence_gaps SET {', '.join(updates)} WHERE id = %s RETURNING *",
                tuple(params),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Inlichtingengat niet gevonden.")
            conn.commit()
            return row
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/gaps/scan-all")
def scan_all_open_gaps(notify: bool = True):
    if not GAP_SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Gat-scan is al bezig.")
    try:
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                cur.execute("SELECT id FROM intelligence_gaps WHERE status <> 'Gesloten' ORDER BY id")
                gap_ids = [r["id"] for r in cur.fetchall()]
            finally:
                cur.close()
        finally:
            conn.close()

        results = []
        errors = []
        total_new = 0
        total_alerts = 0
        with httpx.Client(follow_redirects=True) as http_client:
            for gid in gap_ids:
                try:
                    res = actions.scan_gap_in_db(
                        get_conn,
                        gid,
                        classify,
                        send_alert_fn=send_alert,
                        notify_telegram=notify,
                        http_client=http_client,
                    )
                    results.append(res)
                    total_new += int(res["new_findings"])
                    total_alerts += int(res["alerts_sent"])
                except Exception as exc:
                    logger.exception("Gap scan failed during batch for gap %s", gid)
                    errors.append({"gap_id": gid, "error": type(exc).__name__})
        return {
            "status": "ok" if not errors else "partial",
            "scanned_gaps": len(results),
            "new_findings": total_new,
            "alerts_sent": total_alerts,
            "results": results,
            "errors": errors,
        }
    finally:
        GAP_SCAN_LOCK.release()


@app.post("/api/gaps/{gap_id}/scan")
def scan_single_gap(gap_id: int, notify: bool = True):
    if not GAP_SCAN_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Gat-scan is al bezig.")
    try:
        try:
            return actions.scan_gap_in_db(
                get_conn, gap_id, classify, send_alert_fn=send_alert, notify_telegram=notify
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Inlichtingengat niet gevonden.") from exc
    finally:
        GAP_SCAN_LOCK.release()


@app.patch("/api/findings/{finding_id}")
def patch_finding(finding_id: int, req: FindingPatchRequest):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "UPDATE gap_findings SET status = %s WHERE id = %s RETURNING *",
                (req.status, finding_id),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Treffer niet gevonden.")
            conn.commit()
            return row
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/promote")
def promote_finding_to_vault(finding_id: int, req: FindingPromoteRequest | None = None):
    body = req or FindingPromoteRequest()
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM gap_findings WHERE id = %s", (finding_id,))
            finding = cur.fetchone()
            if not finding:
                raise HTTPException(status_code=404, detail="Treffer niet gevonden.")

            now_iso = datetime.now(timezone.utc).isoformat()
            clean_url = dossier.sanitize_url(finding.get("url"))
            desc = (finding.get("snippet") or "").replace("<<", "").replace(">>", "")
            sha = actions.compute_evidence_hash(finding["title"], clean_url, now_iso, desc)
            ext_id = f"finding-{finding_id}"

            cur.execute(
                """INSERT INTO evidence_vault
                       (external_id, title, item_type, url, admiralty, description, sha256_hash, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (external_id) DO UPDATE SET
                       admiralty = EXCLUDED.admiralty,
                       item_type = EXCLUDED.item_type
                   RETURNING *""",
                (ext_id, finding["title"], body.item_type, clean_url, body.admiralty, desc, sha, now_iso),
            )
            vault_row = cur.fetchone()
            cur.execute(
                "UPDATE gap_findings SET status = 'GEVERIFIEERD' WHERE id = %s AND status <> 'GEVERIFIEERD' RETURNING id",
                (finding_id,),
            )
            finding_transitioned = cur.fetchone() is not None
            if finding_transitioned and finding.get("gap_id") is not None:
                cur.execute(
                    """UPDATE intelligence_gaps
                          SET status = CASE
                                         WHEN status = 'Open' THEN 'In Onderzoek'
                                         WHEN status = 'In Onderzoek' THEN 'Gedeeltelijk'
                                         ELSE status
                                       END,
                              updated_at = NOW()
                        WHERE id = %s AND status IN ('Open', 'In Onderzoek')""",
                    (finding["gap_id"],),
                )
            conn.commit()
            return vault_row
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/findings/{finding_id}/telegram")
def send_finding_telegram(finding_id: int):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise HTTPException(status_code=503, detail="Telegram is niet geconfigureerd op de server.")
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM gap_findings WHERE id = %s", (finding_id,))
            finding = cur.fetchone()
            if not finding:
                raise HTTPException(status_code=404, detail="Treffer niet gevonden.")
        finally:
            cur.close()
    finally:
        conn.close()

    snippet = (finding.get("snippet") or "").replace("<<", "").replace(">>", "")
    link_line = f"\n{finding['url']}" if dossier.sanitize_url(finding.get("url")) else ""
    msg = (
        f"[GAT #{finding['gap_id']} • {finding['severity']}] {finding['source_type']}\n"
        f"{finding['title']}\n{snippet[:400]}{link_line}"
    )
    ok, err = actions.send_telegram_message(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, msg)
    if not ok:
        raise HTTPException(status_code=502, detail=f"Telegram verzenden mislukt ({err}).")
    return {"status": "sent", "finding_id": finding_id}


@app.get("/api/vault")
def list_vault():
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM evidence_vault ORDER BY created_at DESC, id DESC")
            return {"items": cur.fetchall()}
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/vault")
def create_vault_item(req: VaultCreateRequest):
    now_iso = datetime.now(timezone.utc).isoformat()
    clean_url = dossier.sanitize_url(req.url)
    sha = actions.compute_evidence_hash(req.title, clean_url, now_iso, req.description)
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO evidence_vault
                       (title, item_type, url, admiralty, description, sha256_hash, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   RETURNING *""",
                (req.title.strip(), req.item_type, clean_url, req.admiralty, req.description.strip(), sha, now_iso),
            )
            row = cur.fetchone()
            conn.commit()
            return row
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.delete("/api/vault/{item_id}")
def delete_vault_item(item_id: int):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM evidence_vault WHERE id = %s RETURNING id", (item_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Bewijsstuk niet gevonden.")
            conn.commit()
            return {"deleted": item_id}
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.get("/api/logbook")
def list_logbook(limit: int = Query(50, ge=1, le=200)):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("SELECT * FROM check_runs ORDER BY ran_at DESC, id DESC LIMIT %s", (limit,))
            return {"entries": cur.fetchall()}
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/logbook")
def create_logbook_entry(req: LogbookCreateRequest):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO check_runs (trigger_type, stoplicht_status, summary)
                   VALUES (%s, %s, %s)
                   RETURNING *""",
                (req.trigger_type, req.stoplicht_status, req.summary.strip()),
            )
            row = cur.fetchone()
            conn.commit()
            return row
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/vessels")
def upsert_vessel(req: VesselUpsertRequest):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO watchlist_vessels (imo, mmsi, name, flag, last_known_location, risk_level, updated_at)
                   VALUES (%s, %s, %s, %s, %s, %s, NOW())
                   ON CONFLICT (imo) DO UPDATE SET
                       mmsi = EXCLUDED.mmsi,
                       name = EXCLUDED.name,
                       flag = EXCLUDED.flag,
                       last_known_location = EXCLUDED.last_known_location,
                       risk_level = EXCLUDED.risk_level,
                       updated_at = NOW()
                   RETURNING *""",
                (
                    req.imo.strip(),
                    (req.mmsi or "").strip() or None,
                    req.name.strip(),
                    req.flag.strip(),
                    req.last_known_location.strip(),
                    req.risk_level.strip() or "MONITOR",
                ),
            )
            row = cur.fetchone()
            conn.commit()
            return row
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.delete("/api/vessels/{imo}")
def delete_vessel(imo: str):
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM watchlist_vessels WHERE imo = %s RETURNING imo", (imo,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Schip niet gevonden.")
            conn.commit()
            return {"deleted": imo}
        except HTTPException:
            conn.rollback()
            raise
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()


@app.post("/api/telegram/briefing")
def send_telegram_briefing():
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        raise HTTPException(status_code=503, detail="Telegram is niet geconfigureerd op de server.")
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            text = actions.build_telegram_briefing(cur)
        finally:
            cur.close()
    finally:
        conn.close()

    ok, err = actions.send_telegram_message(TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, text)
    if not ok:
        raise HTTPException(status_code=502, detail=f"Telegram briefing mislukt ({err}).")
    return {"status": "sent"}
