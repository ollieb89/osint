from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import html
import io
import logging
import os
import re
from typing import Any

from docx import Document
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
import httpx
from pypdf import PdfReader

import dossier

logger = logging.getLogger(__name__)

DRIVE_SCOPE = ["https://www.googleapis.com/auth/drive.readonly"]
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
SHORTCUT_MIME = "application/vnd.google-apps.shortcut"
GDOC_MIME = "application/vnd.google-apps.document"
GSHEET_MIME = "application/vnd.google-apps.spreadsheet"
GSLIDE_MIME = "application/vnd.google-apps.presentation"
PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_DEPTH = 4
MAX_FILES = 500

_TEXT_EXTENSIONS = (
    ".md",
    ".txt",
    ".csv",
    ".tsv",
    ".json",
    ".html",
    ".htm",
    ".xml",
    ".yaml",
    ".yml",
    ".log",
)
_EXPLICIT_NOTE_SEGMENTS = {"notitie", "notities", "note", "notes"}


def _clean_text(text: str) -> str:
    """Strip NUL bytes rejected by PostgreSQL TEXT and outer whitespace."""
    return text.replace("\x00", "").strip()


def _sanitize_drive_id(raw_id: Any) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(raw_id or ""))


def extract_text_from_pdf(data: bytes) -> tuple[str, int]:
    """Extract text page-by-page from raw PDF bytes."""
    reader = PdfReader(io.BytesIO(data))
    pages: list[str] = []
    total_pages = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        cleaned = _clean_text(raw)
        if cleaned:
            pages.append(f"--- Pagina {idx} ---\n{cleaned}")
    return "\n\n".join(pages), total_pages


def extract_text_from_docx(data: bytes) -> str:
    """Extract paragraphs and table rows from raw DOCX bytes."""
    doc = Document(io.BytesIO(data))
    parts: list[str] = []
    for para in doc.paragraphs:
        txt = _clean_text(para.text)
        if txt:
            parts.append(txt)
    for table in doc.tables:
        for row in table.rows:
            cells = [_clean_text(cell.text) for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n\n".join(parts)


def extract_text_from_html(raw: str) -> str:
    """Strip scripts/styles/tags from HTML and decode entities."""
    cleaned = re.sub(r"<script\b[^>]*>[\s\S]*?</script>", " ", raw, flags=re.IGNORECASE)
    cleaned = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<(?:br|/p|/div|/li|/tr|/h[1-6])\b[^>]*>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in cleaned.splitlines()]
    non_empty = [ln for ln in lines if ln]
    return _clean_text("\n".join(non_empty))


def category_from_folder_path(folder_path: str) -> str:
    """Map Drive subfolder names to a canonical category, defaulting to BRON."""
    if not folder_path or not folder_path.strip():
        return "BRON"
    for segment in folder_path.split("/"):
        cleaned = re.sub(r"[^a-zA-Z\s/&-]", " ", segment).strip().lower()
        if cleaned in _EXPLICIT_NOTE_SEGMENTS:
            return "NOTITIE"
        cat = dossier.normalize_category(segment)
        if cat != "NOTITIE":
            return cat
    return "BRON"


def is_text_file(mime_type: str, filename: str) -> bool:
    """Return True if MIME type or filename represents plain/structured text."""
    mime = (mime_type or "").lower()
    lower_name = (filename or "").lower()
    if mime.startswith("text/") or mime in ("application/json", "application/xml"):
        return True
    return lower_name.endswith(_TEXT_EXTENSIONS)


def get_access_token(service_account_file: str) -> str:
    """Mint a short-lived Google OAuth bearer token from a Service Account JSON key."""
    creds = Credentials.from_service_account_file(service_account_file, scopes=DRIVE_SCOPE)
    creds.refresh(Request())
    if not creds.token:
        raise RuntimeError("Kan geen Google Drive access token ophalen.")
    return str(creds.token)


def _parse_iso_dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def list_drive_files_recursive(
    client: httpx.Client, headers: dict[str, str], root_folder_id: str
) -> tuple[list[dict[str, Any]], bool]:
    """Walk Drive folder breadth-first up to MAX_DEPTH/MAX_FILES; returns (files, hit_limit)."""
    clean_root = _sanitize_drive_id(root_folder_id)
    if not clean_root:
        raise ValueError("Ongeldige GDRIVE_FOLDER_ID.")

    queue: deque[tuple[str, str, int]] = deque([(clean_root, "", 0)])
    results: list[dict[str, Any]] = []
    hit_limit = False

    while queue:
        folder_id, folder_path, depth = queue.popleft()
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "q": f"'{folder_id}' in parents and trashed = false",
                "fields": "nextPageToken, files(id, name, mimeType, size, modifiedTime, webViewLink)",
                "pageSize": 100,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            resp = client.get(f"{DRIVE_API_BASE}/files", headers=headers, params=params, timeout=20)
            resp.raise_for_status()
            payload = resp.json()

            for entry in payload.get("files") or []:
                mime = entry.get("mimeType") or ""
                if mime == SHORTCUT_MIME:
                    continue
                if mime == FOLDER_MIME:
                    if depth + 1 <= MAX_DEPTH:
                        sub_id = _sanitize_drive_id(entry.get("id"))
                        if sub_id:
                            sub_name = _clean_text(str(entry.get("name") or ""))
                            sub_path = f"{folder_path}/{sub_name}".strip("/")
                            queue.append((sub_id, sub_path, depth + 1))
                    continue
                if len(results) >= MAX_FILES:
                    hit_limit = True
                    return results, hit_limit
                item = dict(entry)
                item["folder_path"] = folder_path
                results.append(item)

            page_token = payload.get("nextPageToken")
            if not page_token:
                break

    return results, hit_limit


def _download_media(
    client: httpx.Client, headers: dict[str, str], file_id: str, declared_size: int
) -> bytes:
    if declared_size > MAX_FILE_BYTES:
        raise ValueError(f"Bestand groter dan limiet ({MAX_FILE_BYTES} bytes).")
    clean_id = _sanitize_drive_id(file_id)
    url = f"{DRIVE_API_BASE}/files/{clean_id}"
    params = {"alt": "media", "supportsAllDrives": "true"}
    with client.stream("GET", url, headers=headers, params=params, timeout=60) as resp:
        resp.raise_for_status()
        buf = bytearray()
        for chunk in resp.iter_bytes():
            buf.extend(chunk)
            if len(buf) > MAX_FILE_BYTES:
                raise ValueError(f"Bestand groter dan limiet ({MAX_FILE_BYTES} bytes).")
        return bytes(buf)


def _export_google_file(
    client: httpx.Client, headers: dict[str, str], file_id: str, export_mime: str
) -> bytes:
    clean_id = _sanitize_drive_id(file_id)
    url = f"{DRIVE_API_BASE}/files/{clean_id}/export"
    resp = client.get(url, headers=headers, params={"mimeType": export_mime}, timeout=45)
    if resp.status_code >= 400 and export_mime == "text/markdown":
        resp = client.get(url, headers=headers, params={"mimeType": "text/plain"}, timeout=45)
    resp.raise_for_status()
    if len(resp.content) > MAX_FILE_BYTES:
        raise ValueError(f"Geëxporteerd bestand groter dan limiet ({MAX_FILE_BYTES} bytes).")
    return resp.content


def fetch_file_text(
    client: httpx.Client, headers: dict[str, str], meta: dict[str, Any]
) -> tuple[str, int]:
    """Download/export a Drive file and return (full_text, page_count)."""
    file_id = str(meta["id"])
    name = str(meta.get("name") or "")
    mime = str(meta.get("mimeType") or "")
    declared_size = int(meta.get("size") or 0)

    if mime == GDOC_MIME:
        raw = _export_google_file(client, headers, file_id, "text/markdown")
        return _clean_text(raw.decode("utf-8", errors="replace")), 0

    if mime == GSHEET_MIME:
        raw = _export_google_file(client, headers, file_id, "text/csv")
        return _clean_text(raw.decode("utf-8", errors="replace")), 0

    if mime == GSLIDE_MIME:
        raw = _export_google_file(client, headers, file_id, "text/plain")
        return _clean_text(raw.decode("utf-8", errors="replace")), 0

    if mime == PDF_MIME or name.lower().endswith(".pdf"):
        data = _download_media(client, headers, file_id, declared_size)
        return extract_text_from_pdf(data)

    if mime == DOCX_MIME or name.lower().endswith(".docx"):
        data = _download_media(client, headers, file_id, declared_size)
        return extract_text_from_docx(data), 0

    if is_text_file(mime, name):
        data = _download_media(client, headers, file_id, declared_size)
        text = data.decode("utf-8", errors="replace")
        if mime.lower().startswith("text/html") or name.lower().endswith((".html", ".htm")):
            return extract_text_from_html(text), 0
        return _clean_text(text), 0

    return f"[Binair bestand ({_clean_text(mime) or 'onbekend'}) — open origineel in Google Drive]", 0


def _emit_progress(progress_cb, **kwargs) -> None:
    if progress_cb is None:
        return
    try:
        progress_cb(kwargs)
    except Exception:
        pass


def sync_drive_to_db(
    get_conn,
    folder_id: str,
    sa_file: str,
    force: bool = False,
    http_client: httpx.Client | None = None,
    progress_cb=None,
) -> dict[str, Any]:
    """Sync all files from Google Drive folder into dossier_documents."""
    if not folder_id or not folder_id.strip():
        raise ValueError("GDRIVE_FOLDER_ID is niet geconfigureerd.")
    if not sa_file or not os.path.isfile(sa_file):
        raise ValueError("Service Account JSON-bestand ontbreekt.")

    _emit_progress(
        progress_cb,
        phase="listing",
        processed=0,
        total=0,
        current_file="",
        synced=0,
        unchanged=0,
        removed=0,
        errors=0,
    )

    token = get_access_token(sa_file)
    headers = {"Authorization": f"Bearer {token}"}

    own_client = http_client is None
    client = http_client or httpx.Client(limits=httpx.Limits(max_connections=8, max_keepalive_connections=6))
    try:
        files, hit_limit = list_drive_files_recursive(client, headers, folder_id.strip())
        file_total = len(files)
        _emit_progress(
            progress_cb,
            phase="syncing",
            processed=0,
            total=file_total,
            current_file="",
            synced=0,
            unchanged=0,
            removed=0,
            errors=0,
        )

        synced = 0
        unchanged = 0
        removed = 0
        errors: list[str] = []

        # Phase 1: Short DB read for existing file timestamps, closed before HTTP downloads
        conn_read = get_conn()
        try:
            cur_read = conn_read.cursor()
            try:
                cur_read.execute("SELECT drive_file_id, drive_modified_time FROM dossier_documents")
                existing_rows = cur_read.fetchall()
                existing_map = {
                    r["drive_file_id"]: _parse_iso_dt(r["drive_modified_time"])
                    for r in existing_rows
                }
                conn_read.commit()
            finally:
                cur_read.close()
        finally:
            conn_read.close()

        # Phase 2: Prepare metadata & concurrently download/extract new/changed files (zero DB locks held)
        parsed_metas: list[tuple[dict[str, Any], str, str, str, str, str | None, int, Any, bool]] = []
        to_fetch: list[tuple[str, str, dict[str, Any]]] = []
        seen_ids: set[str] = set()
        for meta in files:
            fid = _clean_text(str(meta["id"]))
            seen_ids.add(fid)
            name = _clean_text(str(meta.get("name") or "Naamloos")) or "Naamloos"
            mime = _clean_text(str(meta.get("mimeType") or ""))
            folder_path = _clean_text(str(meta.get("folder_path") or ""))
            raw_link = dossier.sanitize_url(meta.get("webViewLink"))
            link = _clean_text(raw_link) if raw_link else None
            size = int(meta.get("size") or 0)
            mod_dt = _parse_iso_dt(meta.get("modifiedTime"))
            skip = bool(not force and fid in existing_map and mod_dt is not None and existing_map[fid] == mod_dt)
            parsed_metas.append((meta, fid, name, mime, folder_path, link, size, mod_dt, skip))
            if not skip:
                to_fetch.append((fid, name, meta))

        prefetched_ok: dict[str, tuple[str, int]] = {}
        prefetched_err: dict[str, Exception] = {}
        if to_fetch:
            done_fetch = 0
            fetch_total = len(to_fetch)
            if own_client and fetch_total > 1:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futs = {
                        pool.submit(fetch_file_text, client, headers, m): (fid, name)
                        for fid, name, m in to_fetch
                    }
                    for fut in as_completed(futs):
                        fid, fname = futs[fut]
                        done_fetch += 1
                        try:
                            prefetched_ok[fid] = fut.result()
                        except Exception as exc:
                            prefetched_err[fid] = exc
                        _emit_progress(
                            progress_cb,
                            phase="downloading",
                            processed=done_fetch,
                            total=fetch_total,
                            current_file=fname,
                            synced=0,
                            unchanged=file_total - fetch_total,
                            removed=0,
                            errors=len(prefetched_err),
                        )
            else:
                for fid, fname, m in to_fetch:
                    done_fetch += 1
                    try:
                        prefetched_ok[fid] = fetch_file_text(client, headers, m)
                    except Exception as exc:
                        prefetched_err[fid] = exc
                    _emit_progress(
                        progress_cb,
                        phase="downloading",
                        processed=done_fetch,
                        total=fetch_total,
                        current_file=fname,
                        synced=0,
                        unchanged=file_total - fetch_total,
                        removed=0,
                        errors=len(prefetched_err),
                    )

        # Phase 3: Short DB write transaction for upserts & stale cleanup
        conn = get_conn()
        try:
            cur = conn.cursor()
            try:
                for idx, (meta, fid, name, mime, folder_path, link, size, mod_dt, skip) in enumerate(parsed_metas, start=1):
                    category = category_from_folder_path(folder_path)

                    _emit_progress(
                        progress_cb,
                        phase="syncing",
                        processed=idx - 1,
                        total=file_total,
                        current_file=name,
                        synced=synced,
                        unchanged=unchanged,
                        removed=removed,
                        errors=len(errors),
                    )

                    if skip:
                        unchanged += 1
                        _emit_progress(
                            progress_cb,
                            phase="syncing",
                            processed=idx,
                            total=file_total,
                            current_file=name,
                            synced=synced,
                            unchanged=unchanged,
                            removed=removed,
                            errors=len(errors),
                        )
                        continue

                    try:
                        if fid in prefetched_err:
                            raise prefetched_err[fid]
                        full_text, page_count = prefetched_ok[fid]
                    except Exception as exc:
                        logger.warning("Drive file sync failed for %s: %s", name, exc)
                        errors.append(f"{name}: {type(exc).__name__}")
                        _emit_progress(
                            progress_cb,
                            phase="syncing",
                            processed=idx,
                            total=file_total,
                            current_file=name,
                            synced=synced,
                            unchanged=unchanged,
                            removed=removed,
                            errors=len(errors),
                        )
                        continue

                    sha = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
                    char_count = len(full_text)
                    cur.execute(
                        """INSERT INTO dossier_documents
                               (drive_file_id, name, mime_type, folder_path, category,
                                web_view_link, file_size, drive_modified_time, content_sha256,
                                full_text, page_count, char_count, synced_at)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
                           ON CONFLICT (drive_file_id) DO UPDATE SET
                               name = EXCLUDED.name,
                               mime_type = EXCLUDED.mime_type,
                               folder_path = EXCLUDED.folder_path,
                               category = EXCLUDED.category,
                               web_view_link = EXCLUDED.web_view_link,
                               file_size = EXCLUDED.file_size,
                               drive_modified_time = EXCLUDED.drive_modified_time,
                               content_sha256 = EXCLUDED.content_sha256,
                               full_text = EXCLUDED.full_text,
                               page_count = EXCLUDED.page_count,
                               char_count = EXCLUDED.char_count,
                               synced_at = NOW()""",
                        (
                            fid,
                            name,
                            mime,
                            folder_path,
                            category,
                            link,
                            size,
                            mod_dt,
                            sha,
                            full_text,
                            page_count,
                            char_count,
                        ),
                    )
                    synced += 1
                    _emit_progress(
                        progress_cb,
                        phase="syncing",
                        processed=idx,
                        total=file_total,
                        current_file=name,
                        synced=synced,
                        unchanged=unchanged,
                        removed=removed,
                        errors=len(errors),
                    )

                if not errors and not hit_limit:
                    stale_ids = [existing_id for existing_id in existing_map if existing_id not in seen_ids]
                    if stale_ids:
                        cur.execute(
                            "DELETE FROM dossier_documents WHERE drive_file_id = ANY(%s)",
                            (stale_ids,),
                        )
                        removed = len(stale_ids)

                cur.execute("SELECT COUNT(*) AS total FROM dossier_documents")
                row = cur.fetchone()
                total = int(row["total"] if isinstance(row, dict) else row[0])
                conn.commit()
                _emit_progress(
                    progress_cb,
                    phase="completed",
                    processed=file_total,
                    total=file_total,
                    current_file="",
                    synced=synced,
                    unchanged=unchanged,
                    removed=removed,
                    errors=len(errors),
                )
                return {
                    "status": "ok",
                    "synced": synced,
                    "unchanged": unchanged,
                    "removed": removed,
                    "errors": errors,
                    "total": total,
                }
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()
        finally:
            conn.close()
    finally:
        if own_client:
            client.close()
