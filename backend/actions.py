from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any
import unicodedata
from urllib.parse import quote_plus

import feedparser
import httpx

import dossier

logger = logging.getLogger(__name__)
_BOT_TOKEN_RE = re.compile(r"(/bot)[^/\s]+")

REGIONAL_FEEDS: tuple[tuple[str, str], ...] = (
    ("NOS", "https://feeds.nos.nl/nosnieuwsbinnenland"),
    ("Crimesite", "https://www.crimesite.nl/feed/"),
    ("CitiNewsroom", "https://citinewsroom.com/feed/"),
    ("LiberianInvestigator", "https://liberianinvestigator.com/feed/"),
    ("FrontPageAfrica", "https://frontpageafricaonline.com/feed/"),
    ("SierraLoaded", "https://sierraloaded.sl/feed/"),
)

TARGET_KEYWORDS: tuple[str, ...] = (
    "leijdekkers",
    "bolle jos",
    "tema",
    "nacoc",
    "fresna",
    "gouderak",
    "duazon",
    "howard-taylor",
    "ivancic",
    "agnes bio",
    "maada bio",
    "adebayor",
    "cocaine",
    "cocaïne",
    "gari",
    "kwabenya",
    "raptor",
    "serval",
    "helen h",
    "blue star",
    "arconian",
    "tunaryan",
    "nisa ism",
    "zentro",
    "afri-connect",
    "spriggs payne",
    "freetown",
    "bissau",
    "uitlevering",
    "extradition",
    "sanctie",
    "sanctions",
)

REGIONAL_CACHE_LOCK = threading.Lock()
REGIONAL_FETCH_LOCK = threading.Lock()
REGIONAL_CACHE: dict[str, Any] = {"ts": 0.0, "entries": []}
_REGIONAL_TTL = 600.0

GDELT_CACHE_LOCK = threading.Lock()
GDELT_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_GDELT_TTL = 300.0
_GDELT_LAST_CALL = 0.0
_STOPWORDS = {"the", "and", "for", "with", "van", "der", "het", "een", "ltd", "inc", "port", "court"}


def _normalize_ascii_lower(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


_NORMALIZED_KEYWORDS: tuple[str, ...] = tuple(
    dict.fromkeys(_normalize_ascii_lower(kw) for kw in TARGET_KEYWORDS)
)
_KEYWORD_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(rf"\b{re.escape(kw)}\b") for kw in _NORMALIZED_KEYWORDS
)


def count_target_keyword_hits(text: str) -> int:
    """Count unique normalized watchlist keyword matches using word boundaries."""
    hay = _normalize_ascii_lower(text)
    return sum(1 for pat in _KEYWORD_PATTERNS if pat.search(hay))


class _TelegramTokenRedactingFilter(logging.Filter):
    """Ensure Telegram bot tokens in HTTP client URLs never hit logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "/bot" in msg:
            record.msg = _BOT_TOKEN_RE.sub(r"\1<REDACTED>", msg)
            record.args = ()
        return True


def configure_http_logging_safety() -> None:
    """Silence verbose httpx INFO request logs and redact any bot token in HTTP logs."""
    for name in ("httpx", "httpcore"):
        hlog = logging.getLogger(name)
        hlog.setLevel(logging.WARNING)
        if not any(isinstance(f, _TelegramTokenRedactingFilter) for f in hlog.filters):
            hlog.addFilter(_TelegramTokenRedactingFilter())


configure_http_logging_safety()

VALID_STOPLICHT = {"GROEN", "ORANJE", "ROOD"}
VALID_GAP_STATUS = {"Open", "In Onderzoek", "Gedeeltelijk", "Gesloten"}
VALID_GAP_PRIORITY = {"KRITIEK", "HOOG", "GEMIDDELD", "LAAG"}
VALID_FINDING_STATUS = {"NIEUW", "GEVERIFIEERD", "GENEGEERD"}

DEFAULT_GAPS_SEED: list[dict[str, Any]] = [
    {
        "id": 1,
        "priority": "KRITIEK",
        "title": "Actuele reisdata & grenspassages buiten Sierra Leone",
        "why": "Directe voorwaarde voor de € 2 mln beloning (aanhouding buiten SL).",
        "status": "Open",
        "notes": "Focus op SOCMINT-beeldlekken, diplomatieke vluchtcorrelatie en regionale hubs.",
        "scan_queries": ["Jos Leijdekkers border airport arrested", "Bolle Jos Sierra Leone departure"],
        "pivots": [{"label": "Google Dork: Leijdekkers travel", "url": "https://www.google.com/search?q=%22Jos+Leijdekkers%22+OR+%22Bolle+Jos%22+airport+OR+border+OR+arrested+2026"}],
    },
    {
        "id": 2,
        "priority": "HOOG",
        "title": "Tail number $3,845 mln vliegtuig Liberia (Afri-Connect / Zentro / Infinite)",
        "why": "Maakt directe ADS-B-tracking van het schijn-chartertoestel mogelijk.",
        "status": "In Onderzoek",
        "notes": "Anker: landing 25 aug 2025 vóór 12:44 lokale tijd op MLW (Spriggs Payne), Liberty Hangar, onderhoudslink Malawi (7Q- / ZS-).",
        "scan_queries": ["Zentro Solutions Afri-Connect Liberia aircraft", "Spriggs Payne tail number cocaine"],
        "pivots": [
            {"label": "ADS-B MLW", "url": "https://globe.adsbexchange.com/?lat=6.289&lon=-10.758&zoom=11"},
            {"label": "Dork: Zentro / Afri-Connect", "url": "https://www.google.com/search?q=%22Zentro+Solutions%22+OR+%22Afri-Connect+Airlines%22+Liberia+aircraft"},
        ],
    },
    {
        "id": 3,
        "priority": "HOOG",
        "title": "Identiteit & eigendom overige 6–8 \"broader dossier\"-schepen",
        "why": "GI-TOC noemt 6–8 extra schepen en een logistieke sleepboot op de Freetown–Libië-route.",
        "status": "In Onderzoek",
        "notes": "Kruischeck resterende schepen van Tunaryan, Nisa ISM (5769918) en Toprak (Marshall Islands).",
        "scan_queries": ["Tunaryan Nisa ISM Arconian", "RAPTOR SERVAL BLUE STAR HELEN H"],
        "pivots": [
            {"label": "Equasis", "url": "https://www.equasis.org/"},
            {"label": "VesselFinder", "url": "https://www.vesselfinder.com/"},
        ],
    },
    {
        "id": 4,
        "priority": "GEMIDDELD",
        "title": "Financiële/juridische UBO-brug Dubai-rederijen (DSO-IFZA) naar Freetown",
        "why": "York Shipping (RAPTOR) en Den Haag Shipping (SERVAL) delen adres Dubai Silicon Oasis.",
        "status": "Open",
        "notes": "Wachten op lekken, gerichte EU/NL sanctielijsten of Spaanse/Liberiaanse processtukken.",
        "scan_queries": ["York Shipping Den Haag Shipping Dubai", "DSO-IFZA Freetown shipping"],
        "pivots": [
            {"label": "OpenCorporates: York Shipping", "url": "https://opencorporates.com/companies?q=York+Shipping"},
            {"label": "OpenCorporates: Den Haag Shipping", "url": "https://opencorporates.com/companies?q=Den+Haag+Shipping"},
        ],
    },
    {
        "id": 5,
        "priority": "KRITIEK",
        "title": "Vaste vlieg- en ontmoetingspatronen Agnes Bio (VN-missie NY) & familie Bio",
        "why": "Ontmoetingen in derde landen (VAE/Turkije/Afrika) vormen het hoogste OPSEC-risico.",
        "status": "Open",
        "notes": "Monitor VN-delegatie-evenementen, State House SL en publieke livestreams (GEOINT).",
        "scan_queries": ["Agnes Bio Sierra Leone UN New York", "Julius Maada Bio State House travel"],
        "pivots": [{"label": "Dork: Agnes Bio UN / travel", "url": "https://www.google.com/search?q=%22Agnes+Bio%22+Sierra+Leone+UN+OR+New+York+2026"}],
    },
    {
        "id": 6,
        "priority": "HOOG",
        "title": "Exit-scenario locaties bij zwaardere EU-sancties (€352 mln / Bissau 22 mei 2027)",
        "why": "Bij toenemende druk kan hij uitwijken naar Guinee-Bissau, Libië, VAE of elders.",
        "status": "In Onderzoek",
        "notes": "Monitor EU-sanctiebesluiten, ECOWAS ESSMGB-deadline (22 mei 2027) en lokale pers.",
        "scan_queries": ["EU sanctions Sierra Leone Leijdekkers", "Guinea-Bissau ESSMGB ECOWAS 2026"],
        "pivots": [{"label": "Dork: EU sanctions Sierra Leone", "url": "https://www.google.com/search?q=EU+sanctions+%22Sierra+Leone%22+Leijdekkers+2026"}],
    },
    {
        "id": 7,
        "priority": "GEMIDDELD",
        "title": "Ongeïdentificeerde veldactoren (\"Sekou\" & Filipijnse zee-coördinator)",
        "why": "Tussenpersonen in Liberia/Freetown vormen de logistieke schakel naar nieuwe transporten.",
        "status": "Open",
        "notes": "Volg Criminal Court \"C\" (Monrovia), Audiencia Nacional (0000035/2026) en Rechtbank Rotterdam.",
        "scan_queries": ["Criminal Court C Monrovia Duazon cocaine", "Jewel Howard-Taylor Nikola Ivancic"],
        "pivots": [{"label": "Liberian Investigator", "url": "https://www.google.com/search?q=site:liberianinvestigator.com+Duazon+cocaine"}],
    },
    {
        "id": 8,
        "priority": "KRITIEK",
        "title": "[NIEUW — Tema] Namen & rechtbankdossier 2,75-ton gari-zaak (4 NL + 1 SL + 1 GH)",
        "why": "Directe kruischeck mogelijk met Overasselt-dossier en Sierra Leoonse contacten zodra namen vrijkomen.",
        "status": "Open",
        "notes": "Aanhoudingen 28 nov 2026 door NACOC/BNI; namen per 17 dec 2026 nog niet gepubliceerd.",
        "scan_queries": ["Tema Port 2.75 tonnes cocaine Dutch", "NACOC gari four Dutch Sierra Leonean"],
        "pivots": [{"label": "Dork: GhanaCrimes 2.75t", "url": "https://www.google.com/search?q=site:ghanacrimes.com+OR+site:citinewsroom.com+%222.75%22+Tema+Dutch"}],
    },
    {
        "id": 9,
        "priority": "HOOG",
        "title": "[NIEUW — Tema] Volledige NACOC brief facts & oorspronkelijke verzender vóór Fresna",
        "why": "Inzicht in de volledige afschermingsketen rond Gouderak Rod Ltd → Fresna Commodities Ltd.",
        "status": "Gedeeltelijk",
        "notes": "Gouderak Rod Ltd (Prosper Peasah) geïdentificeerd als initiële shipper op sea waybill; volledige tekst brief facts ontbreekt.",
        "scan_queries": ["Fresna Commodities Gouderak Rod NACOC", "Prosper Peasah Francis Narh Amanor"],
        "pivots": [{"label": "Dork: Gouderak Rod / Fresna", "url": "https://www.google.com/search?q=%22Gouderak+Rod%22+OR+%22Fresna+Commodities%22+Ghana"}],
    },
    {
        "id": 10,
        "priority": "GEMIDDELD",
        "title": "[NIEUW — Tema] Uitkomst strike-out Kwabenya, disclosure High Court & RGD-check",
        "why": "Bepaalt procesgang tegen de 10 verdachten en zakelijke banden van Fresna / Euro Spa.",
        "status": "Open",
        "notes": "Monitor zittingen Kwabenya Circuit Court (na 5 nov) en High Court Accra (advocaat Martin Kpebu).",
        "scan_queries": ["Kwabenya Circuit Court Tema cocaine", "Desmond Koranteng Curiel Jessica Hartog"],
        "pivots": [{"label": "Dork: Kwabenya / High Court Tema", "url": "https://www.google.com/search?q=%22Kwabenya+Circuit+Court%22+OR+%22High+Court%22+Tema+3.9+cocaine+2026"}],
    },
]

DEFAULT_VAULT_SEED: list[dict[str, str]] = [
    {
        "external_id": "ev-1",
        "title": "Min. Van Weel verwerpt Adebayor-ruil & bevestigt actieve € 2 mln tips",
        "item_type": "Geverifieerd Feit",
        "url": "https://nos.nl/",
        "admiralty": "A1",
        "description": "Minister Van Weel noemde het ruilvoorstel van president Bio een gelegenheidsexcuus en bevestigde dat meerdere serieuze tips uit NL en Sierra Leone worden onderzocht.",
        "sha256_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "created_at": "2026-12-17T19:27:00Z",
    },
    {
        "external_id": "ev-2",
        "title": 'High Court Accra: 4 verdachten & "Jos Leijdejjer" op aanklacht 3,9t Tema-zaak',
        "item_type": "Geverifieerd Feit",
        "url": "https://www.citinewsroom.com/",
        "admiralty": "B2",
        "description": "Desmond Koranteng Curiel, Jessica Hartog, Kweku Otchere en Musah Attah voorgeleid bij High Court Accra; NACOC brief facts (24 nov) noemen wijziging verzendgegevens naar Fresna Commodities Ltd.",
        "sha256_hash": "8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92",
        "created_at": "2026-09-16T14:00:00Z",
    },
    {
        "external_id": "ev-3",
        "title": "Hypothese: Operationele overlap 2,75t Tema gari-zaak (28 nov) met West-Afrikaans netwerk",
        "item_type": "Hypothese (Gemiddeld vertrouwen)",
        "url": "https://www.ghanacrimes.com/",
        "admiralty": "B2",
        "description": "Identieke gari-dekmantel (vgl. Gilano Owin), samenwerking 4 Nederlanders + 1 Sierra Leoner en eindbestemming VK. Directe aansturing door Leijdekkers is niet bewezen.",
        "sha256_hash": "4b227777d4dd1fc61c6f884f48641d02b4d121d3fd328cb08b5531fcacdabf8a",
        "created_at": "2026-12-17T19:35:00Z",
    },
]


def compute_finding_hash(
    gap_id: int, source_type: str, title: str, url: str | None, doc_id: int | None
) -> str:
    """Compute a deterministic SHA-256 hash to deduplicate findings per gap."""
    key = (
        f"{gap_id}|{source_type.strip().upper()}|{title.strip().lower()}|"
        f"{(url or '').strip().lower()}|{doc_id or ''}"
    )
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def compute_evidence_hash(
    title: str, url: str | None, timestamp: str, description: str
) -> str:
    """Compute Chain-of-Custody SHA-256 hash matching frontend Berkeley format."""
    raw = f"{title.strip()}|{(url or '').strip()}|{timestamp.strip()}|{description.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def seed_defaults(cur) -> None:
    """Idempotently seed baseline stoplicht, 10 intelligence gaps, and 3 vault items."""
    cur.execute(
        """INSERT INTO app_settings (key, value)
           VALUES ('stoplicht', 'ORANJE')
           ON CONFLICT (key) DO NOTHING"""
    )
    for g in DEFAULT_GAPS_SEED:
        cur.execute(
            """INSERT INTO intelligence_gaps
                   (id, priority, title, why, status, notes, scan_queries, pivots)
               VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
               ON CONFLICT (id) DO NOTHING""",
            (
                g["id"],
                g["priority"],
                g["title"],
                g["why"],
                g["status"],
                g["notes"],
                json.dumps(g["scan_queries"]),
                json.dumps(g["pivots"]),
            ),
        )
    for v in DEFAULT_VAULT_SEED:
        cur.execute(
            """INSERT INTO evidence_vault
                   (external_id, title, item_type, url, admiralty, description, sha256_hash, created_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (external_id) DO NOTHING""",
            (
                v["external_id"],
                v["title"],
                v["item_type"],
                v["url"],
                v["admiralty"],
                v["description"],
                v["sha256_hash"],
                v["created_at"],
            ),
        )


def send_telegram_message(
    token: str, chat_id: str, text: str, http_client: httpx.Client | None = None
) -> tuple[bool, str]:
    """Send a Telegram message without leaking bot token in errors."""
    if not token or not chat_id:
        return False, "Telegram niet geconfigureerd"
    payload = {"chat_id": chat_id, "text": text[:3900]}
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    own_client = http_client is None
    client = http_client or httpx.Client()
    try:
        resp = client.post(url, json=payload, timeout=10)
        if resp.status_code >= 400:
            return False, f"Telegram HTTP {resp.status_code}"
        return True, "ok"
    except Exception as exc:
        logger.warning("Telegram send failed: %s", type(exc).__name__)
        return False, type(exc).__name__
    finally:
        if own_client:
            client.close()


def _extract_alnum_tokens(query: str, min_len: int = 3, max_tokens: int = 8) -> list[str]:
    """Extract clean ASCII alphanumeric tokens safe for PostgreSQL to_tsquery."""
    tokens: list[str] = []
    seen: set[str] = set()
    norm = _normalize_ascii_lower(query)
    for raw in re.findall(r"[0-9a-z]+", norm):
        if len(raw) < min_len or raw in _STOPWORDS or raw in seen:
            continue
        seen.add(raw)
        tokens.append(raw)
        if len(tokens) >= max_tokens:
            break
    return tokens


def score_finding_relevance(
    gap_title: str, queries: list[str], title: str, snippet: str
) -> int:
    """Compute a 0-100 relevance score using word-boundary query token overlap and watchlist keywords."""
    hay = _normalize_ascii_lower(f"{title} {snippet}")
    query_tokens: list[str] = []
    seen: set[str] = set()
    for text in [gap_title, *queries]:
        for tok in _extract_alnum_tokens(text, min_len=3, max_tokens=12):
            if tok not in seen:
                seen.add(tok)
                query_tokens.append(tok)

    q_matches = sum(1 for tok in query_tokens if re.search(rf"\b{re.escape(tok)}\b", hay))
    k_matches = sum(1 for pat in _KEYWORD_PATTERNS if pat.search(hay))
    return min(100, min(50, q_matches * 25) + min(50, k_matches * 25))


def search_drive_for_query(cur, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Search indexed Google Drive documents via PostgreSQL FTS (ranked AND/OR) + ILIKE fallback."""
    clean_q = (query or "").strip()
    if not clean_q:
        return []
    like_pat = f"%{clean_q}%"
    tokens = _extract_alnum_tokens(clean_q, min_len=3, max_tokens=8)
    or_expr = " | ".join(tokens)
    if or_expr:
        cur.execute(
            """SELECT id, name, category, web_view_link,
                      COALESCE(
                          NULLIF(ts_headline('simple', full_text, to_tsquery('simple', %s),
                                 'MaxWords=40, MinWords=12, StartSel=<<, StopSel=>>'), ''),
                          NULLIF(ts_headline('simple', full_text, plainto_tsquery('simple', %s),
                                 'MaxWords=40, MinWords=12, StartSel=<<, StopSel=>>'), ''),
                          LEFT(full_text, 280)
                      ) AS snippet
               FROM dossier_documents
               WHERE to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')) @@ (plainto_tsquery('simple', %s) || to_tsquery('simple', %s))
                  OR name ILIKE %s OR full_text ILIKE %s
               ORDER BY
                   ts_rank_cd(to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')), plainto_tsquery('simple', %s)) DESC,
                   ts_rank_cd(to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')), to_tsquery('simple', %s)) DESC,
                   drive_modified_time DESC NULLS LAST,
                   id DESC
               LIMIT %s""",
            (or_expr, clean_q, clean_q, or_expr, like_pat, like_pat, clean_q, or_expr, limit),
        )
    else:
        cur.execute(
            """SELECT id, name, category, web_view_link,
                      COALESCE(
                          NULLIF(ts_headline('simple', full_text, plainto_tsquery('simple', %s),
                                 'MaxWords=40, MinWords=12, StartSel=<<, StopSel=>>'), ''),
                          LEFT(full_text, 280)
                      ) AS snippet
               FROM dossier_documents
               WHERE to_tsvector('simple', coalesce(name, '') || ' ' || coalesce(folder_path, '') || ' ' || coalesce(full_text, '')) @@ plainto_tsquery('simple', %s)
                  OR name ILIKE %s OR full_text ILIKE %s
               ORDER BY drive_modified_time DESC NULLS LAST, id DESC
               LIMIT %s""",
            (clean_q, clean_q, like_pat, like_pat, limit),
        )
    rows = cur.fetchall()
    hits: list[dict[str, Any]] = []
    for r in rows:
        hits.append(
            {
                "source_type": "DRIVE",
                "title": r["name"],
                "snippet": r.get("snippet") or "",
                "url": dossier.sanitize_url(r.get("web_view_link")),
                "doc_id": r["id"],
            }
        )
    return hits


def fetch_regional_feeds(client: httpx.Client, force: bool = False) -> list[dict[str, str]]:
    """Fetch and 10-minute cache verified NL & West-Africa news RSS feeds in parallel without stampede."""
    with REGIONAL_CACHE_LOCK:
        cached = REGIONAL_CACHE.get("entries") or []
        if not force and cached and (time.monotonic() - float(REGIONAL_CACHE.get("ts") or 0.0)) < _REGIONAL_TTL:
            return list(cached)

    def _fetch_one(source_name: str, feed_url: str) -> list[dict[str, str]]:
        try:
            resp = client.get(feed_url, timeout=6)
            if resp.status_code != 200:
                return []
            feed = feedparser.parse(resp.text)
        except Exception:
            return []
        rows: list[dict[str, str]] = []
        for entry in (feed.entries or [])[:25]:
            title = str(getattr(entry, "title", "") or "").strip()
            url = dossier.sanitize_url(getattr(entry, "link", None))
            if not title or not url:
                continue
            pub = str(getattr(entry, "published", "") or "")[:22]
            rows.append(
                {
                    "source_name": source_name,
                    "title": title,
                    "url": url,
                    "published": pub,
                }
            )
        return rows

    with REGIONAL_FETCH_LOCK:
        with REGIONAL_CACHE_LOCK:
            cached = REGIONAL_CACHE.get("entries") or []
            if not force and cached and (time.monotonic() - float(REGIONAL_CACHE.get("ts") or 0.0)) < _REGIONAL_TTL:
                return list(cached)

        all_entries: list[dict[str, str]] = []
        with ThreadPoolExecutor(max_workers=len(REGIONAL_FEEDS)) as pool:
            futures = [pool.submit(_fetch_one, name, url) for name, url in REGIONAL_FEEDS]
            for fut in as_completed(futures):
                try:
                    all_entries.extend(fut.result())
                except Exception:
                    pass

        if all_entries:
            with REGIONAL_CACHE_LOCK:
                REGIONAL_CACHE["ts"] = time.monotonic()
                REGIONAL_CACHE["entries"] = list(all_entries)
        return all_entries


def search_regional_feeds_for_query(
    client: httpx.Client, query: str, limit: int = 4
) -> list[dict[str, Any]]:
    """Match cached West-Africa & Dutch feeds against query tokens and target keywords."""
    clean_q = (query or "").strip()
    if not clean_q:
        return []
    entries = fetch_regional_feeds(client)
    scored: list[tuple[int, dict[str, Any]]] = []
    tokens = _extract_alnum_tokens(clean_q, min_len=3, max_tokens=10)
    tok_patterns = [re.compile(rf"\b{re.escape(tok)}\b") for tok in tokens]
    for ent in entries:
        low = _normalize_ascii_lower(ent["title"])
        q_hits = sum(1 for pat in tok_patterns if pat.search(low))
        k_hits = sum(1 for pat in _KEYWORD_PATTERNS if pat.search(low))
        if q_hits == 0 and k_hits < 2:
            continue
        score = q_hits * 30 + k_hits * 20
        pub = f" ({ent['published']})" if ent["published"] else ""
        scored.append(
            (
                score,
                {
                    "source_type": "REGIONAL",
                    "title": ent["title"],
                    "snippet": f"{ent['source_name']}{pub}",
                    "url": ent["url"],
                    "doc_id": None,
                },
            )
        )
    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def fetch_gdelt_for_query(
    client: httpx.Client, query: str, limit: int = 5
) -> list[dict[str, Any]]:
    """Query GDELT 2.0 doc API with 5-minute TTL cache and non-blocking rate-limit slot reservation."""
    global _GDELT_LAST_CALL
    clean_q = (query or "").strip()
    if not clean_q:
        return []
    cache_key = f"{clean_q.lower()}|{limit}"
    sleep_for = 0.0
    with GDELT_CACHE_LOCK:
        now = time.monotonic()
        cached = GDELT_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _GDELT_TTL:
            return list(cached[1])
        slot = max(now, _GDELT_LAST_CALL + 1.2)
        sleep_for = max(0.0, slot - now)
        _GDELT_LAST_CALL = slot
    if sleep_for > 0:
        time.sleep(min(sleep_for, 3.6))

    try:
        resp = client.get(
            "https://api.gdeltproject.org/api/v2/doc/doc",
            params={"query": clean_q, "mode": "artlist", "maxrecords": limit, "format": "json"},
            timeout=6,
        )
        if resp.status_code != 200:
            return []
        articles = resp.json().get("articles") or []
    except Exception:
        return []

    hits: list[dict[str, Any]] = []
    for art in articles[:limit]:
        title = str(art.get("title") or "").strip()
        url = dossier.sanitize_url(art.get("url"))
        if not title or not url:
            continue
        domain = str(art.get("domain") or "GDELT")
        seendate = str(art.get("seendate") or "")[:10]
        hits.append(
            {
                "source_type": "GDELT",
                "title": title,
                "snippet": f"GDELT 2.0 • {domain} {seendate}".strip(),
                "url": url,
                "doc_id": None,
            }
        )
    with GDELT_CACHE_LOCK:
        if len(GDELT_CACHE) > 64:
            GDELT_CACHE.clear()
        GDELT_CACHE[cache_key] = (time.monotonic(), list(hits))
    return hits


def fetch_rss_for_query(
    client: httpx.Client, query: str, limit: int = 5
) -> list[dict[str, Any]]:
    """Fetch Google News RSS entries (auto-selecting GH/NL/US edition) using bounded timeout."""
    clean_q = (query or "").strip()
    if not clean_q:
        return []
    low = clean_q.lower()
    if any(w in low for w in ("tema", "nacoc", "ghana", "kwabenya", "fresna", "peasah", "accra")):
        locale = "hl=en-GH&gl=GH&ceid=GH:en"
    elif any(w in low for w in ("uitlevering", "sanctie", "overasselt", "rechtbank")):
        locale = "hl=nl&gl=NL&ceid=NL:nl"
    else:
        locale = "hl=en-US&gl=US&ceid=US:en"
    rss_url = f"https://news.google.com/rss/search?q={quote_plus(clean_q)}&{locale}"
    try:
        resp = client.get(rss_url, timeout=6)
        if resp.status_code != 200:
            return []
        feed = feedparser.parse(resp.text)
    except Exception:
        return []

    hits: list[dict[str, Any]] = []
    for entry in (feed.entries or [])[:limit]:
        title = str(getattr(entry, "title", "") or "").strip()
        url = dossier.sanitize_url(getattr(entry, "link", None))
        if not title or not url:
            continue
        pub = str(getattr(entry, "published", "") or "")[:22]
        hits.append(
            {
                "source_type": "RSS",
                "title": title,
                "snippet": f"Google News RSS ({pub})" if pub else "Google News RSS",
                "url": url,
                "doc_id": None,
            }
        )
    return hits


def scan_gap_in_db(
    get_conn,
    gap_id: int,
    classify_fn,
    send_alert_fn=None,
    notify_telegram: bool = True,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Scan Drive FTS, GDELT, and Google News RSS for a single intelligence gap without holding DB locks across HTTP I/O."""
    candidates: list[dict[str, Any]] = []
    drive_hits = 0

    # Phase 1: Short DB read for gap metadata + indexed Drive FTS matches
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            cur.execute(
                "SELECT id, priority, title, status, scan_queries FROM intelligence_gaps WHERE id = %s",
                (gap_id,),
            )
            gap = cur.fetchone()
            if not gap:
                raise KeyError(f"Gap {gap_id} not found")

            queries = gap.get("scan_queries") or []
            if isinstance(queries, str):
                try:
                    queries = json.loads(queries)
                except json.JSONDecodeError:
                    queries = []
            if not isinstance(queries, list):
                queries = []
            clean_queries = [str(q).strip() for q in queries if str(q).strip()][:8]

            for q in clean_queries:
                d_hits = search_drive_for_query(cur, q, limit=4)
                drive_hits += len(d_hits)
                candidates.extend(d_hits)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()

    # Phase 2: Parallel external HTTP I/O (GDELT + RSS + Regional feeds) with zero open DB locks
    live_hits = 0
    own_client = http_client is None
    client = http_client or httpx.Client(follow_redirects=True)
    try:
        tasks = []
        for q in clean_queries[:2]:
            tasks.append((fetch_gdelt_for_query, q))
            tasks.append((fetch_rss_for_query, q))
            tasks.append((search_regional_feeds_for_query, q))
        if tasks:
            with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as pool:
                futures = [pool.submit(fn, client, q, 4) for fn, q in tasks]
                for fut in as_completed(futures):
                    try:
                        res_hits = fut.result() or []
                        live_hits += len(res_hits)
                        candidates.extend(res_hits)
                    except Exception:
                        pass
    finally:
        if own_client:
            client.close()

    # Relevance filter for external hits (preserve all Drive FTS matches)
    filtered_candidates: list[dict[str, Any]] = []
    gap_title_str = str(gap.get("title") or "")
    for item in candidates:
        if item["source_type"] in ("GDELT", "RSS", "REGIONAL"):
            rel = score_finding_relevance(gap_title_str, clean_queries, item["title"], item["snippet"])
            if rel < 15:
                continue
        filtered_candidates.append(item)

    # Phase 3: Short DB write transaction for deduplicated findings + timestamp
    new_findings = 0
    pending_alerts: list[str] = []
    seen_hashes: set[str] = set()
    conn = get_conn()
    try:
        cur = conn.cursor()
        try:
            for item in filtered_candidates:
                f_hash = compute_finding_hash(
                    gap_id,
                    item["source_type"],
                    item["title"],
                    item["url"],
                    item["doc_id"],
                )
                if f_hash in seen_hashes:
                    continue
                seen_hashes.add(f_hash)
                severity = classify_fn(f"{item['title']} {item['snippet']}")
                cur.execute(
                    """INSERT INTO gap_findings
                           (gap_id, source_type, title, snippet, url, doc_id, severity, status, finding_hash)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, 'NIEUW', %s)
                       ON CONFLICT (finding_hash) DO NOTHING
                       RETURNING id""",
                    (
                        gap_id,
                        item["source_type"],
                        item["title"],
                        item["snippet"][:600],
                        item["url"],
                        item["doc_id"],
                        severity,
                        f_hash,
                    ),
                )
                if cur.fetchone() is not None:
                    new_findings += 1
                    if (
                        notify_telegram
                        and send_alert_fn is not None
                        and item["source_type"] in ("GDELT", "RSS", "REGIONAL")
                        and (severity in ("ORANJE", "ROOD") or gap["priority"] == "KRITIEK")
                        and len(pending_alerts) < 3
                    ):
                        link_line = f"\n{item['url']}" if item["url"] else ""
                        pending_alerts.append(
                            f"[GAT #{gap_id} • {severity}] {item['source_type']}: {item['title']}{link_line}"
                        )

            prev_status = str(gap.get("status") or "Open")
            has_active = new_findings > 0
            if prev_status == "Open" and not has_active and len(filtered_candidates) > 0:
                cur.execute(
                    "SELECT EXISTS(SELECT 1 FROM gap_findings WHERE gap_id = %s AND status <> 'GENEGEERD') AS has_active",
                    (gap_id,),
                )
                ex_row = cur.fetchone()
                if isinstance(ex_row, dict):
                    has_active = bool(ex_row.get("has_active"))
                elif ex_row is not None:
                    has_active = bool(ex_row[0])

            should_advance = prev_status == "Open" and has_active
            if should_advance:
                cur.execute(
                    """UPDATE intelligence_gaps
                          SET last_scanned_at = NOW(),
                              updated_at = NOW(),
                              status = CASE WHEN status = 'Open' THEN 'In Onderzoek' ELSE status END
                        WHERE id = %s
                    RETURNING status""",
                    (gap_id,),
                )
            else:
                cur.execute(
                    "UPDATE intelligence_gaps SET last_scanned_at = NOW(), updated_at = NOW() WHERE id = %s RETURNING status",
                    (gap_id,),
                )
            st_row = cur.fetchone()
            if isinstance(st_row, dict) and st_row.get("status"):
                new_status = str(st_row["status"])
            else:
                new_status = "In Onderzoek" if should_advance else prev_status
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
    finally:
        conn.close()

    # Phase 4: Telegram notifications strictly after DB commit
    alerts_sent = 0
    if notify_telegram and send_alert_fn is not None:
        for msg in pending_alerts:
            if send_alert_fn(msg):
                alerts_sent += 1

    return {
        "gap_id": gap_id,
        "new_findings": new_findings,
        "drive_hits": drive_hits,
        "live_hits": live_hits,
        "alerts_sent": alerts_sent,
        "status": new_status,
        "status_changed": new_status != prev_status,
    }


def build_telegram_briefing(cur) -> str:
    """Build a concise Dutch operational briefing from live PostgreSQL state."""
    cur.execute("SELECT value FROM app_settings WHERE key = 'stoplicht'")
    st_row = cur.fetchone()
    stoplicht = st_row["value"] if st_row else "ORANJE"

    cur.execute(
        "SELECT COUNT(*) AS total, SUM(CASE WHEN status = 'Gesloten' THEN 1 ELSE 0 END) AS closed FROM intelligence_gaps"
    )
    g_row = cur.fetchone() or {}
    g_total = int(g_row.get("total") or 0)
    g_closed = int(g_row.get("closed") or 0)

    cur.execute("SELECT COUNT(*) AS cnt FROM gap_findings WHERE status = 'NIEUW'")
    f_row = cur.fetchone() or {}
    new_findings = int(f_row.get("cnt") or 0)

    cur.execute("SELECT COUNT(*) AS cnt FROM dossier_documents")
    d_row = cur.fetchone() or {}
    doc_count = int(d_row.get("cnt") or 0)

    cur.execute(
        """SELECT source, severity, title FROM osint_events
           WHERE category = 'NEWS'
           ORDER BY created_at DESC LIMIT 3"""
    )
    news_rows = cur.fetchall() or []

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"OSINT Command Center v4.5 — Briefing ({now_utc})",
        f"Stoplicht: {stoplicht}",
        f"Inlichtingengaten: {g_total - g_closed} open / {g_closed} gesloten ({new_findings} nieuwe treffers)",
        f"Drive Bronnen: {doc_count} documenten geïndexeerd",
    ]
    if news_rows:
        lines.append("\nLaatste live nieuws:")
        for nr in news_rows:
            lines.append(f"- [{nr['severity']}/{nr['source']}] {str(nr['title'])[:110]}")
    return "\n".join(lines)
