import hashlib
import json
import re
from typing import Any

CANONICAL_CATEGORIES = (
    "TIJDLIJN",
    "ENTITEIT",
    "DOSSIER",
    "MARITIEM",
    "GAT",
    "BEWIJS",
    "BRON",
    "NOTITIE",
)

_CATEGORY_ALIASES = {
    "tijdlijn": "TIJDLIJN",
    "timeline": "TIJDLIJN",
    "chronologie": "TIJDLIJN",
    "events": "TIJDLIJN",
    "entiteit": "ENTITEIT",
    "entiteiten": "ENTITEIT",
    "entity": "ENTITEIT",
    "entities": "ENTITEIT",
    "persoon": "ENTITEIT",
    "personen": "ENTITEIT",
    "organisatie": "ENTITEIT",
    "organisaties": "ENTITEIT",
    "relaties": "ENTITEIT",
    "dossier": "DOSSIER",
    "dossiers": "DOSSIER",
    "zaak": "DOSSIER",
    "zaken": "DOSSIER",
    "case": "DOSSIER",
    "cases": "DOSSIER",
    "maritiem": "MARITIEM",
    "maritime": "MARITIEM",
    "schip": "MARITIEM",
    "schepen": "MARITIEM",
    "luchtvaart": "MARITIEM",
    "aviation": "MARITIEM",
    "gat": "GAT",
    "gaten": "GAT",
    "gap": "GAT",
    "gaps": "GAT",
    "inlichtingengat": "GAT",
    "inlichtingengaten": "GAT",
    "bewijs": "BEWIJS",
    "bewijskluis": "BEWIJS",
    "evidence": "BEWIJS",
    "vault": "BEWIJS",
    "bron": "BRON",
    "bronnen": "BRON",
    "source": "BRON",
    "sources": "BRON",
    "notitie": "NOTITIE",
    "notities": "NOTITIE",
    "note": "NOTITIE",
    "notes": "NOTITIE",
}

MAX_CONTENT_BYTES = 500_000
MAX_IMPORT_ITEMS = 500

_URL_RE = re.compile(r"https?://[^\s)\]>\"']+", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_TEXT_DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:jan|feb|mrt|mar|apr|mei|may|jun|jul|aug|sep|okt|oct|nov|dec)[a-z]*\s+20\d{2})\b",
    re.IGNORECASE,
)
_TAG_RE = re.compile(r"(?:^|\s)#([a-zA-Z][a-zA-Z0-9_-]{1,30})\b")


def normalize_category(raw: str | None) -> str:
    """Map Dutch/English category names to a canonical dossier category."""
    if not raw or not isinstance(raw, str):
        return "NOTITIE"
    cleaned = re.sub(r"[^a-zA-Z\s/&-]", " ", raw).strip().lower()
    if cleaned in _CATEGORY_ALIASES:
        return _CATEGORY_ALIASES[cleaned]
    for token in re.split(r"[\s/&-]+", cleaned):
        if token in _CATEGORY_ALIASES:
            return _CATEGORY_ALIASES[token]
    upper = cleaned.upper()
    return upper if upper in CANONICAL_CATEGORIES else "NOTITIE"


def sanitize_url(url: str | None) -> str | None:
    """Allow only http:// or https:// URLs; return None otherwise."""
    if not url or not isinstance(url, str):
        return None
    stripped = url.strip()
    if re.match(r"^https?://\S+$", stripped, re.IGNORECASE):
        return stripped
    return None


def compute_content_hash(
    category: str, title: str, source_url: str | None, event_date: str
) -> str:
    """Compute a deterministic SHA-256 hash for idempotent re-imports."""
    normalized = (
        f"{category.strip().lower()}|"
        f"{title.strip().lower()}|"
        f"{(source_url or '').strip().lower()}|"
        f"{event_date.strip().lower()}"
    )
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _strip_code_fences(text: str, fmt: str = "auto") -> str:
    stripped = text.strip()
    match = re.match(r"^```(?:json|markdown|md)?[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*```\s*$", stripped, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    if fmt == "json" or not re.search(r"^#{1,3}\s+", stripped, re.MULTILINE):
        inner = re.search(r"```json[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*```", stripped, re.IGNORECASE)
        if inner:
            return inner.group(1).strip()
    return stripped


def _normalize_tags(raw_tags: Any) -> list[str]:
    if not raw_tags:
        return []
    if isinstance(raw_tags, str):
        raw_tags = [t.strip() for t in raw_tags.split(",")]
    if not isinstance(raw_tags, list):
        return []
    seen: list[str] = []
    for tag in raw_tags:
        if tag is None or isinstance(tag, (dict, list)):
            continue
        val = str(tag).strip().lstrip("#")
        if val and val not in seen:
            seen.append(val[:40])
    return seen[:20]


def _make_item(
    category: str,
    title: str,
    summary: str = "",
    body: str = "",
    source_name: str = "NotebookLM",
    source_url: str | None = None,
    event_date: str = "",
    confidence: str = "B2",
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    clean_title = str(title or "").strip()[:400]
    if not clean_title:
        return None
    norm_cat = normalize_category(category)
    clean_url = sanitize_url(source_url)
    clean_date = str(event_date or "").strip()[:40]
    clean_body = str(body or "").strip()
    clean_summary = str(summary or "").strip()
    if not clean_summary and clean_body:
        clean_summary = clean_body.splitlines()[0][:240]
    clean_conf = str(confidence or "B2").strip().upper()[:20] or "B2"
    clean_source = str(source_name or "NotebookLM").strip()[:200] or "NotebookLM"
    clean_tags = _normalize_tags(tags)
    clean_meta = metadata if isinstance(metadata, dict) else {}

    return {
        "category": norm_cat,
        "title": clean_title,
        "summary": clean_summary[:1000],
        "body": clean_body,
        "source_name": clean_source,
        "source_url": clean_url,
        "event_date": clean_date,
        "confidence": clean_conf,
        "tags": clean_tags,
        "metadata": clean_meta,
        "content_hash": compute_content_hash(norm_cat, clean_title, clean_url, clean_date),
    }


def _parse_json_items(text: str, default_source: str) -> list[dict[str, Any]]:
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Ongeldige JSON in import: {exc.msg}") from exc

    if isinstance(parsed, dict):
        raw_items = parsed.get("items")
        if raw_items is None:
            raise ValueError("JSON-object mist een 'items' lijst.")
    elif isinstance(parsed, list):
        raw_items = parsed
    else:
        raise ValueError("JSON moet een lijst of een object met 'items' zijn.")

    if not isinstance(raw_items, list):
        raise ValueError("'items' moet een JSON-lijst zijn.")
    if len(raw_items) > MAX_IMPORT_ITEMS:
        raise ValueError(f"Maximaal {MAX_IMPORT_ITEMS} items per import toegestaan.")

    items: list[dict[str, Any]] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        item = _make_item(
            category=entry.get("category") or entry.get("categorie") or "NOTITIE",
            title=entry.get("title") or entry.get("titel") or entry.get("name") or "",
            summary=entry.get("summary") or entry.get("samenvatting") or "",
            body=entry.get("body") or entry.get("details") or entry.get("beschrijving") or "",
            source_name=entry.get("source_name") or entry.get("source") or entry.get("bron") or default_source,
            source_url=entry.get("source_url") or entry.get("url"),
            event_date=entry.get("event_date") or entry.get("date") or entry.get("datum") or "",
            confidence=entry.get("confidence") or entry.get("admiralty") or "B2",
            tags=entry.get("tags"),
            metadata=entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {},
        )
        if item:
            items.append(item)
    return items


def _extract_markdown_item(category: str, title: str, text: str, default_source: str) -> dict[str, Any] | None:
    url_match = _URL_RE.search(text) or _URL_RE.search(title)
    date_match = _ISO_DATE_RE.search(text) or _ISO_DATE_RE.search(title) or _TEXT_DATE_RE.search(text) or _TEXT_DATE_RE.search(title)
    tags = _TAG_RE.findall(text + " " + title)
    return _make_item(
        category=category,
        title=title,
        summary="",
        body=text,
        source_name=default_source,
        source_url=url_match.group(0) if url_match else None,
        event_date=date_match.group(1) if date_match else "",
        tags=tags,
    )


def _parse_markdown_items(text: str, default_source: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    current_cat = "NOTITIE"
    current_sub_title: str | None = None
    sub_lines: list[str] = []
    section_lines: list[str] = []

    def flush_section():
        nonlocal current_sub_title, sub_lines, section_lines
        if current_sub_title is not None:
            body_text = "\n".join(sub_lines).strip()
            item = _extract_markdown_item(current_cat, current_sub_title, body_text, default_source)
            if item:
                items.append(item)
            current_sub_title = None
            sub_lines = []
        elif section_lines:
            bullets: list[str] = []
            prose: list[str] = []
            for ln in section_lines:
                m = re.match(r"^\s*(?:[-*]|\d+[.)])\s+(.+)$", ln)
                if m:
                    bullets.append(m.group(1).strip())
                elif ln.strip():
                    if bullets:
                        bullets[-1] = bullets[-1] + "\n" + ln.strip()
                    else:
                        prose.append(ln.strip())
            for b in bullets:
                first_line = b.splitlines()[0]
                title = re.sub(r"\s*https?://\S+", "", first_line).strip(" :-")[:140] or first_line[:140]
                item = _extract_markdown_item(current_cat, title, b, default_source)
                if item:
                    items.append(item)
            if not bullets and prose:
                full = "\n".join(prose).strip()
                item = _extract_markdown_item(current_cat, prose[0][:120], full, default_source)
                if item:
                    items.append(item)
            section_lines = []

    for raw_line in text.splitlines():
        h2 = re.match(r"^##\s+(.+)$", raw_line)
        h3 = re.match(r"^###\s+(.+)$", raw_line)
        h1 = re.match(r"^#\s+(.+)$", raw_line)
        if h2:
            flush_section()
            current_cat = normalize_category(h2.group(1))
        elif h3:
            flush_section()
            current_sub_title = h3.group(1).strip()
        elif h1 and not items and current_sub_title is None and not section_lines:
            # Top-level document title: keep scanning
            continue
        else:
            if current_sub_title is not None:
                sub_lines.append(raw_line)
            else:
                section_lines.append(raw_line)

    flush_section()

    if len(items) > MAX_IMPORT_ITEMS:
        raise ValueError(f"Maximaal {MAX_IMPORT_ITEMS} items per import toegestaan.")
    return items


def parse_notebook_payload(
    content: str, fmt: str = "auto", default_source: str = "NotebookLM"
) -> list[dict[str, Any]]:
    """Parse NotebookLM JSON or Markdown export into normalized dossier item dicts."""
    if not content or not content.strip():
        raise ValueError("Import-inhoud mag niet leeg zijn.")
    if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        raise ValueError(f"Import overschrijdt maximum van {MAX_CONTENT_BYTES} bytes.")

    unwrapped = _strip_code_fences(content, fmt=fmt)
    use_json = fmt == "json" or (fmt == "auto" and unwrapped[:1] in ("{", "["))
    parsed = _parse_json_items(unwrapped, default_source) if use_json else _parse_markdown_items(unwrapped, default_source)
    deduped: dict[str, dict[str, Any]] = {}
    for item in parsed:
        deduped[item["content_hash"]] = item
    return list(deduped.values())
