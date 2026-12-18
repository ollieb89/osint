import re
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_parse_cors_origins_defaults():
    expected = ["http://localhost:8088", "http://127.0.0.1:8088"]
    assert main.parse_cors_origins(None) == expected
    assert main.parse_cors_origins("") == expected
    assert main.parse_cors_origins("   ") == expected


def test_parse_cors_origins_custom_list():
    assert main.parse_cors_origins("https://osint.pivotcrew.io/") == [
        "https://osint.pivotcrew.io"
    ]
    assert main.parse_cors_origins(" https://a.test , , https://b.test/ ") == [
        "https://a.test",
        "https://b.test",
    ]


def test_events_limit_validation_and_db_cleanup(monkeypatch):
    fake_cur = MagicMock()
    fake_cur.fetchall.return_value = []
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn)

    client = TestClient(main.app)
    assert client.get("/api/events?limit=0").status_code == 422
    assert client.get("/api/events?limit=201").status_code == 422

    ok_resp = client.get("/api/events?limit=50")
    assert ok_resp.status_code == 200
    assert ok_resp.json() == []
    fake_cur.close.assert_called_once()
    fake_conn.close.assert_called_once()


def test_events_and_vessels_db_cleanup_on_error(monkeypatch):
    for path in ("/api/events", "/api/vessels"):
        fake_cur = MagicMock()
        fake_cur.execute.side_effect = RuntimeError("db error")
        fake_conn = MagicMock()
        fake_conn.cursor.return_value = fake_cur
        monkeypatch.setattr(main, "get_conn", lambda conn=fake_conn: conn)

        client = TestClient(main.app, raise_server_exceptions=False)
        resp = client.get(path)
        assert resp.status_code == 500
        fake_cur.close.assert_called_once()
        fake_conn.close.assert_called_once()


def test_classify_and_insert_event_guards():
    assert main.classify(None) == "GROEN"
    assert main.classify("Tema Port seizure") == "ORANJE"

    fake_cur = MagicMock()
    alerts = []
    assert main.insert_event(fake_cur, "RSS", "Some title", None, alerts) is False
    assert main.insert_event(fake_cur, "RSS", "", "https://example.com/a", alerts) is False
    fake_cur.execute.assert_not_called()
    assert alerts == []


def test_nginx_hardening_headers():
    nginx_conf = (REPO_ROOT / "nginx.conf").read_text(encoding="utf-8")
    assert "server_tokens off;" in nginx_conf
    assert 'X-Robots-Tag "noindex, nofollow"' in nginx_conf


def test_prod_compose_oauth_wall_constraints():
    prod_path = REPO_ROOT / "docker-compose.prod.yml"
    assert prod_path.exists(), "docker-compose.prod.yml must exist"
    content = prod_path.read_text(encoding="utf-8")

    # Never publish host ports in production (Traefik routes internally to oauth2-proxy)
    assert not re.search(r"^\s+ports\s*:", content, re.MULTILINE)
    # Only oauth2-proxy may be exposed via Traefik; internal services explicitly opt out
    assert content.count("traefik.enable=true") == 1
    assert content.count("traefik.enable=false") == 3
    assert "Host(`osint.pivotcrew.io`)" in content
    assert "OAUTH2_PROXY_PROVIDER: oidc" in content
    assert "OAUTH2_PROXY_OIDC_ISSUER_URL: https://accounts.google.com" in content
    assert "OAUTH2_PROXY_PROMPT: select_account" in content
    assert "OAUTH2_PROXY_CODE_CHALLENGE_METHOD: S256" in content
    assert 'OAUTH2_PROXY_SKIP_PROVIDER_BUTTON: "true"' in content
    assert "OAUTH2_PROXY_AUTHENTICATED_EMAILS_FILE" in content
    assert 'OAUTH2_PROXY_API_ROUTES: "^/api/"' in content
    # Critical: setting EMAIL_DOMAINS=* bypasses strict allowlist
    assert "EMAIL_DOMAINS" not in content


def test_nginx_client_max_body_size():
    nginx_conf = (REPO_ROOT / "nginx.conf").read_text(encoding="utf-8")
    assert "client_max_body_size 2m;" in nginx_conf


def test_dossier_normalize_category():
    import dossier

    assert dossier.normalize_category("timeline") == "TIJDLIJN"
    assert dossier.normalize_category("Tijdlijn") == "TIJDLIJN"
    assert dossier.normalize_category("entiteiten") == "ENTITEIT"
    assert dossier.normalize_category("persoon") == "ENTITEIT"
    assert dossier.normalize_category("zaken") == "DOSSIER"
    assert dossier.normalize_category("schepen") == "MARITIEM"
    assert dossier.normalize_category("inlichtingengaten") == "GAT"
    assert dossier.normalize_category("bewijskluis") == "BEWIJS"
    assert dossier.normalize_category("bronnen") == "BRON"
    assert dossier.normalize_category("onbekend") == "NOTITIE"
    assert dossier.normalize_category(None) == "NOTITIE"


def test_dossier_parse_json_and_fences_and_url_sanitize():
    import dossier

    fenced = """```json
    {
      "items": [
        {
          "category": "entities",
          "title": "Voorbeeld Entiteit",
          "summary": "Korte samenvatting",
          "body": "Uitgebreide toelichting",
          "source_name": "OpenBron",
          "source_url": "javascript:alert(1)",
          "event_date": "2026-12-17",
          "confidence": "A1",
          "tags": ["test", "opsec"]
        },
        {
          "category": "timeline",
          "title": "Gebeurtenis 1",
          "source_url": "https://example.test/doc",
          "event_date": "2026-12-16"
        },
        {
          "category": "notes",
          "title": ""
        }
      ]
    }
    ```"""
    items = dossier.parse_notebook_payload(fenced, fmt="auto", default_source="NotebookLM")
    assert len(items) == 2
    assert items[0]["category"] == "ENTITEIT"
    assert items[0]["source_url"] is None
    assert items[0]["tags"] == ["test", "opsec"]
    assert items[1]["category"] == "TIJDLIJN"
    assert items[1]["source_url"] == "https://example.test/doc"
    assert len(items[0]["content_hash"]) == 64

    arr = '[{"category": "gap", "title": "Open vraag #1"}]'
    arr_items = dossier.parse_notebook_payload(arr, fmt="json")
    assert len(arr_items) == 1
    assert arr_items[0]["category"] == "GAT"


def test_dossier_parse_markdown_and_plain_fallback():
    import dossier

    md = """## Tijdlijn
- Eerste bullet voor subkopje https://example.test/pre 2026-12-01
### Eerste waarneming
Datum 2026-12-01 bij https://example.test/bericht #maritiem #check
Extra regel detail.

## Bronnen
- Openbaar rapport https://example.test/rapport 2026-12-10 #bron
- Openbaar rapport https://example.test/rapport 2026-12-10 #bron
2. Tweede bron zonder link
"""
    items = dossier.parse_notebook_payload(md, fmt="markdown", default_source="NLM Export")
    assert len(items) == 4
    assert items[0]["category"] == "TIJDLIJN"
    assert items[0]["source_url"] == "https://example.test/pre"
    assert items[1]["category"] == "TIJDLIJN"
    assert items[1]["title"] == "Eerste waarneming"
    assert items[1]["event_date"] == "2026-12-01"
    assert items[1]["source_url"] == "https://example.test/bericht"
    assert "maritiem" in items[1]["tags"]
    assert items[2]["category"] == "BRON"
    assert items[2]["source_url"] == "https://example.test/rapport"
    assert items[3]["category"] == "BRON"

    plain = "Losse notitie uit het notebook zonder kopjes."
    plain_items = dossier.parse_notebook_payload(plain, fmt="auto")
    assert len(plain_items) == 1
    assert plain_items[0]["category"] == "NOTITIE"

    prose_with_fence = """Hier is je export:
```json
{"items": [{"category": "NOTITIE", "title": "Uit prose", "tags": [null, "ok"]}]}
```"""
    fenced_prose_items = dossier.parse_notebook_payload(prose_with_fence, fmt="auto")
    assert len(fenced_prose_items) == 1
    assert fenced_prose_items[0]["tags"] == ["ok"]


def test_dossier_parse_validation_errors():
    import pytest
    import dossier

    with pytest.raises(ValueError):
        dossier.parse_notebook_payload("   ")
    with pytest.raises(ValueError):
        dossier.parse_notebook_payload("x" * 500_001)
    with pytest.raises(ValueError):
        dossier.parse_notebook_payload("{bad json", fmt="json")


def test_dossier_endpoints_import_list_delete_export(monkeypatch):
    fake_cur = MagicMock()
    fake_cur.fetchone.side_effect = [{"inserted": True}, {"inserted": False}, {"total": 2}]
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn)

    client = TestClient(main.app)
    resp = client.post(
        "/api/dossier/import",
        json={
            "content": '[{"category":"BRON","title":"Bron A"},{"category":"GAT","title":"Gat B"}]',
            "format": "json",
            "source_label": "NotebookLM",
            "replace_all": False,
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"inserted": 1, "updated": 1, "total": 2}
    fake_conn.commit.assert_called_once()
    fake_cur.close.assert_called_once()
    fake_conn.close.assert_called_once()

    # invalid empty payload -> 422
    assert client.post("/api/dossier/import", json={"content": "   "}).status_code == 422

    # import DB error -> rollback and cleanup
    err_cur = MagicMock()
    err_cur.execute.side_effect = RuntimeError("db write fail")
    err_conn = MagicMock()
    err_conn.cursor.return_value = err_cur
    monkeypatch.setattr(main, "get_conn", lambda: err_conn)
    err_client = TestClient(main.app, raise_server_exceptions=False)
    assert err_client.post("/api/dossier/import", json={"content": '[{"title":"X"}]'}).status_code == 500
    err_conn.rollback.assert_called_once()
    err_cur.close.assert_called_once()
    err_conn.close.assert_called_once()

    # GET /api/dossier
    fake_cur2 = MagicMock()
    fake_cur2.fetchall.side_effect = [
        [{"category": "BRON", "cnt": 1}, {"category": "GAT", "cnt": 1}],
        [{"id": 1, "category": "BRON", "title": "Bron A"}],
    ]
    fake_conn2 = MagicMock()
    fake_conn2.cursor.return_value = fake_cur2
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn2)
    list_resp = client.get("/api/dossier?category=bronnen&q=Bron")
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["total"] == 2
    assert body["counts"] == {"BRON": 1, "GAT": 1}
    assert len(body["items"]) == 1
    fake_cur2.close.assert_called_once()
    fake_conn2.close.assert_called_once()

    # DELETE /api/dossier/{id}: 200 and 404
    fake_cur3 = MagicMock()
    fake_cur3.fetchone.side_effect = [{"id": 1}, None]
    fake_conn3 = MagicMock()
    fake_conn3.cursor.return_value = fake_cur3
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn3)
    assert client.delete("/api/dossier/1").status_code == 200
    assert client.delete("/api/dossier/999").status_code == 404

    # GET /api/dossier/export
    fake_cur4 = MagicMock()
    fake_cur4.fetchall.return_value = [{"id": 1, "category": "BRON", "title": "Bron A"}]
    fake_conn4 = MagicMock()
    fake_conn4.cursor.return_value = fake_cur4
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn4)
    exp_resp = client.get("/api/dossier/export")
    assert exp_resp.status_code == 200
    assert "attachment;" in exp_resp.headers.get("content-disposition", "")
    assert exp_resp.json()["count"] == 1
    fake_cur4.close.assert_called_once()
    fake_conn4.close.assert_called_once()


def test_drive_text_extractors_and_folder_categories():
    import io
    from docx import Document
    from pypdf import PdfWriter
    import drive_sync

    # PDF roundtrip (valid single-page empty PDF + page count)
    buf_pdf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buf_pdf)
    txt_pdf, page_count = drive_sync.extract_text_from_pdf(buf_pdf.getvalue())
    assert page_count == 1
    assert isinstance(txt_pdf, str)

    # DOCX roundtrip with paragraph and table
    buf_docx = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Eerste paragraaf dossier.")
    tbl = doc.add_table(rows=1, cols=2)
    tbl.rows[0].cells[0].text = "Schip"
    tbl.rows[0].cells[1].text = "RAPTOR"
    doc.save(buf_docx)
    txt_docx = drive_sync.extract_text_from_docx(buf_docx.getvalue())
    assert "Eerste paragraaf dossier." in txt_docx
    assert "Schip | RAPTOR" in txt_docx

    # HTML stripping
    html_txt = drive_sync.extract_text_from_html(
        "<html><head><style>body{}</style><script>alert(1)</script></head><body><h1>Titel</h1><p>Tekst &amp; feiten.</p></body></html>"
    )
    assert "alert" not in html_txt
    assert "Titel" in html_txt
    assert "Tekst & feiten." in html_txt

    # Folder category mapping
    assert drive_sync.category_from_folder_path("") == "BRON"
    assert drive_sync.category_from_folder_path("Tijdlijn/2026") == "TIJDLIJN"
    assert drive_sync.category_from_folder_path("Maritiem") == "MARITIEM"
    assert drive_sync.category_from_folder_path("Notities") == "NOTITIE"
    assert drive_sync.category_from_folder_path("Overig/Map") == "BRON"
    assert drive_sync._clean_text("abc\x00def ") == "abcdef"


def test_list_drive_files_and_fetch_text(monkeypatch):
    import drive_sync

    class FakeResp:
        def __init__(self, status_code=200, json_data=None, content=b""):
            self.status_code = status_code
            self._json = json_data or {}
            self.content = content

        def json(self):
            return self._json

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def iter_bytes(self):
            if self.content:
                yield self.content

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeClient:
        def get(self, url, headers=None, params=None, timeout=20):
            if url.endswith("/files"):
                q = params["q"]
                if "'root'" in q and not params.get("pageToken"):
                    return FakeResp(json_data={
                        "nextPageToken": "p2",
                        "files": [
                            {"id": "sub1", "name": "Tijdlijn", "mimeType": drive_sync.FOLDER_MIME},
                            {"id": "sc1", "name": "Shortcut", "mimeType": drive_sync.SHORTCUT_MIME},
                        ],
                    })
                if "'root'" in q and params.get("pageToken") == "p2":
                    return FakeResp(json_data={"files": [
                        {"id": "doc1", "name": "Nota", "mimeType": drive_sync.GDOC_MIME, "size": "0"}
                    ]})
                if "'sub1'" in q:
                    return FakeResp(json_data={"files": [
                        {"id": "sheet1", "name": "Tabel", "mimeType": drive_sync.GSHEET_MIME, "size": "0"}
                    ]})
            if url.endswith("/doc1/export"):
                if params["mimeType"] == "text/markdown":
                    return FakeResp(status_code=400)
                return FakeResp(content=b"Platte tekst fallback")
            if url.endswith("/sheet1/export"):
                return FakeResp(content=b"col1,col2\n1,2")
            return FakeResp(status_code=404)

        def stream(self, method, url, headers=None, params=None, timeout=60):
            if "oversized" in url:
                return FakeResp(content=b"x" * (drive_sync.MAX_FILE_BYTES + 1))
            return FakeResp(content=b"Hello\x00World")

    client = FakeClient()
    files, hit_limit = drive_sync.list_drive_files_recursive(client, {}, "root")
    assert hit_limit is False
    assert [(f["id"], f["folder_path"]) for f in files] == [("doc1", ""), ("sheet1", "Tijdlijn")]

    txt_doc, _ = drive_sync.fetch_file_text(client, {}, files[0])
    assert txt_doc == "Platte tekst fallback"
    txt_sheet, _ = drive_sync.fetch_file_text(client, {}, files[1])
    assert txt_sheet == "col1,col2\n1,2"
    txt_bin, _ = drive_sync.fetch_file_text(client, {}, {"id": "bin1", "name": "img.png", "mimeType": "image/png", "size": "10"})
    assert "Binair bestand" in txt_bin

    import pytest
    with pytest.raises(ValueError):
        drive_sync._download_media(client, {}, "oversized", 0)


def test_sync_drive_to_db_incremental_and_safe_cleanup(tmp_path, monkeypatch):
    from datetime import datetime, timezone
    import drive_sync

    sa_file = tmp_path / "sa.json"
    sa_file.write_text('{"type": "service_account"}', encoding="utf-8")
    monkeypatch.setattr(drive_sync, "get_access_token", lambda p: "fake-token")

    fake_files = [
        {
            "id": "f_unchanged",
            "name": "Ongewijzigd.txt",
            "mimeType": "text/plain",
            "folder_path": "",
            "modifiedTime": "2026-12-17T10:00:00Z",
            "size": "12",
            "webViewLink": "https://drive.google.com/file/d/f_unchanged/view",
        },
        {
            "id": "f_new",
            "name": "Nieuw.md",
            "mimeType": "text/markdown",
            "folder_path": "Tijdlijn",
            "modifiedTime": "2026-12-17T12:00:00Z",
            "size": "24",
            "webViewLink": "https://drive.google.com/file/d/f_new/view",
        },
    ]
    monkeypatch.setattr(
        drive_sync, "list_drive_files_recursive", lambda client, hdrs, fid: (fake_files, False)
    )
    fetched_ids = []

    def fake_fetch(client, hdrs, meta):
        fetched_ids.append(meta["id"])
        return ("Inhoud van nieuw bestand", 0)

    monkeypatch.setattr(drive_sync, "fetch_file_text", fake_fetch)

    fake_cur = MagicMock()
    fake_cur.fetchall.return_value = [
        {
            "drive_file_id": "f_unchanged",
            "drive_modified_time": datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc),
        },
        {
            "drive_file_id": "f_removed",
            "drive_modified_time": datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
        },
    ]
    fake_cur.fetchone.return_value = {"total": 2}
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur

    res = drive_sync.sync_drive_to_db(lambda: fake_conn, "folder123", str(sa_file), force=False)
    assert res == {"status": "ok", "synced": 1, "unchanged": 1, "removed": 1, "errors": [], "total": 2}
    assert fetched_ids == ["f_new"]
    assert fake_conn.commit.call_count == 2
    assert fake_cur.close.call_count == 2
    assert fake_conn.close.call_count == 2

    # When hit_limit=True or per-file errors occur, stale rows must NOT be deleted
    monkeypatch.setattr(
        drive_sync, "list_drive_files_recursive", lambda client, hdrs, fid: (fake_files, True)
    )
    res_lim = drive_sync.sync_drive_to_db(lambda: fake_conn, "folder123", str(sa_file), force=True)
    assert res_lim["removed"] == 0
    assert res_lim["synced"] == 2


def test_drive_and_documents_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "GDRIVE_FOLDER_ID", "")
    monkeypatch.setattr(main, "GDRIVE_SERVICE_ACCOUNT_FILE", "/nonexistent/sa.json")

    fake_cur = MagicMock()
    fake_cur.fetchone.return_value = {"doc_count": 0, "total_chars": 0, "last_synced_at": None}
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn)

    client = TestClient(main.app)
    st = client.get("/api/drive/status")
    assert st.status_code == 200
    assert st.json()["configured"] is False

    # Sync returns 503 when unconfigured
    assert client.post("/api/drive/sync").status_code == 503

    # Configured sync: 200 success and sanitized 502 error
    sa_file = tmp_path / "sa.json"
    sa_file.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(main, "GDRIVE_FOLDER_ID", "folder123")
    monkeypatch.setattr(main, "GDRIVE_SERVICE_ACCOUNT_FILE", str(sa_file))
    monkeypatch.setattr(main.drive_sync, "sync_drive_to_db", lambda *a, **kw: {"status": "ok", "synced": 1})
    assert client.post("/api/drive/sync").status_code == 200

    def boom(*a, **kw):
        raise RuntimeError("/secret/path leaked")

    monkeypatch.setattr(main.drive_sync, "sync_drive_to_db", boom)
    err_sync = client.post("/api/drive/sync")
    assert err_sync.status_code == 502
    assert "/secret/path" not in err_sync.json()["detail"]

    # Lock contention -> 409
    assert main.DRIVE_SYNC_LOCK.acquire(blocking=False)
    try:
        assert client.post("/api/drive/sync").status_code == 409
    finally:
        main.DRIVE_SYNC_LOCK.release()

    # GET /api/documents bounds + success + error cleanup
    assert client.get("/api/documents?limit=0").status_code == 422
    assert client.get("/api/documents?limit=501").status_code == 422

    fake_cur2 = MagicMock()
    fake_cur2.fetchall.side_effect = [
        [{"category": "BRON", "cnt": 1}],
        [{"id": 1, "name": "Rapport.pdf", "category": "BRON", "snippet": "Tekst <<hit>>"}],
    ]
    fake_conn2 = MagicMock()
    fake_conn2.cursor.return_value = fake_cur2
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn2)
    docs_resp = client.get("/api/documents?category=bronnen&q=hit")
    assert docs_resp.status_code == 200
    assert docs_resp.json()["total"] == 1
    assert len(docs_resp.json()["documents"]) == 1
    fake_cur2.close.assert_called_once()
    fake_conn2.close.assert_called_once()

    # GET /api/documents/{id}: 200 and 404
    fake_cur3 = MagicMock()
    fake_cur3.fetchone.side_effect = [
        {"id": 1, "name": "Rapport.pdf", "full_text": "Volledige tekst"},
        None,
    ]
    fake_conn3 = MagicMock()
    fake_conn3.cursor.return_value = fake_cur3
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn3)
    assert client.get("/api/documents/1").status_code == 200
    assert client.get("/api/documents/999").status_code == 404


def test_actions_hashes_and_telegram_sanitization():
    import actions

    h1 = actions.compute_finding_hash(1, "DRIVE", "Titel A", "https://x.test/1", 42)
    h2 = actions.compute_finding_hash(1, "drive", "  titel a  ", "HTTPS://X.TEST/1", 42)
    assert h1 == h2 and len(h1) == 64

    ev_h = actions.compute_evidence_hash("T", "https://a.test", "2026-12-18T00:00:00Z", "Desc")
    assert len(ev_h) == 64

    ok, msg = actions.send_telegram_message("", "", "hello")
    assert ok is False

    class FakeHttp:
        def __init__(self, status=200, exc=None):
            self.status = status
            self.exc = exc
            self.sent_len = 0

        def post(self, url, json=None, timeout=10):
            if self.exc:
                raise self.exc
            self.sent_len = len(json["text"])

            class R:
                status_code = self.status

            return R()

    ok2, _ = actions.send_telegram_message("secret-bot-tok", "123", "x" * 5000, http_client=FakeHttp(200))
    assert ok2 is True

    ok3, err3 = actions.send_telegram_message("secret-bot-tok", "123", "hi", http_client=FakeHttp(403))
    assert ok3 is False and "secret-bot-tok" not in err3 and "403" in err3

    ok4, err4 = actions.send_telegram_message("secret-bot-tok", "123", "hi", http_client=FakeHttp(exc=RuntimeError("secret-bot-tok leaked")))
    assert ok4 is False and "secret-bot-tok" not in err4


def test_telegram_httpx_logging_never_leaks_token(caplog):
    import logging
    import httpx
    import actions

    actions.configure_http_logging_safety()
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True}))
    with caplog.at_level(logging.INFO):
        with httpx.Client(transport=transport) as client:
            ok, msg = actions.send_telegram_message("secret-bot-tok", "123", "alert", http_client=client)
    assert ok is True and msg == "ok"
    assert "secret-bot-tok" not in caplog.text

    # Even if a warning record directly logs a bot URL, filter redacts the token
    rec = logging.LogRecord(
        "httpx",
        logging.WARNING,
        __file__,
        1,
        "HTTP Request: POST https://api.telegram.org/bot%s/sendMessage",
        ("secret-bot-tok",),
        None,
    )
    filt = actions._TelegramTokenRedactingFilter()
    assert filt.filter(rec) is True
    assert "secret-bot-tok" not in rec.getMessage()
    assert "/bot<REDACTED>/sendMessage" in rec.getMessage()


def test_actions_scan_gap_in_db_and_alerts_after_commit(monkeypatch):
    import actions

    timeline = []
    monkeypatch.setattr(
        actions,
        "search_drive_for_query",
        lambda cur, q, limit=4: [
            {"source_type": "DRIVE", "title": "Drive Doc", "snippet": "match <<q1>>", "url": None, "doc_id": 7}
        ],
    )

    def fake_gdelt(client, q, limit=4):
        timeline.append(("gdelt_close_count_before_http", fake_conn.close.call_count))
        return [
            {"source_type": "GDELT", "title": "Tema arrestatie live", "snippet": "GDELT", "url": "https://news.test/1", "doc_id": None}
        ]

    monkeypatch.setattr(actions, "fetch_gdelt_for_query", fake_gdelt)
    monkeypatch.setattr(actions, "fetch_rss_for_query", lambda client, q, limit=4: [])
    monkeypatch.setattr(actions, "search_regional_feeds_for_query", lambda client, q, limit=4: [])

    fake_cur = MagicMock()
    fake_cur.fetchone.side_effect = [
        {"id": 1, "priority": "KRITIEK", "title": "Gat 1", "status": "Open", "scan_queries": ["q1"]},
        {"id": 10},  # DRIVE inserted
        {"id": 11},  # GDELT inserted
        {"status": "In Onderzoek"},  # UPDATE ... RETURNING status
    ]
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur

    alerts = []
    res = actions.scan_gap_in_db(
        lambda: fake_conn,
        1,
        main.classify,
        send_alert_fn=lambda m: alerts.append(m) or True,
        notify_telegram=True,
    )
    assert res == {
        "gap_id": 1,
        "new_findings": 2,
        "drive_hits": 1,
        "live_hits": 1,
        "alerts_sent": 1,
        "status": "In Onderzoek",
        "status_changed": True,
    }
    assert len(alerts) == 1 and "GAT #1" in alerts[0]
    # Phase 1 DB read connection closed BEFORE external HTTP I/O
    assert timeline == [("gdelt_close_count_before_http", 1)]
    assert fake_conn.commit.call_count == 2
    assert fake_cur.close.call_count == 2
    assert fake_conn.close.call_count == 2


def test_actions_query_and_briefing_helpers():
    import httpx
    import actions

    cur = MagicMock()
    cur.fetchall.return_value = [
        {"id": 5, "name": "Doc.pdf", "category": "BRON", "web_view_link": "https://drive.google.com/file/d/1", "snippet": "<<Tema>>"}
    ]
    hits = actions.search_drive_for_query(cur, "Tema", limit=3)
    assert len(hits) == 1 and hits[0]["source_type"] == "DRIVE" and hits[0]["doc_id"] == 5

    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            200,
            json={"articles": [{"title": "Tema bust", "url": "https://news.example/1", "domain": "news.example", "seendate": "20261217T100000Z"}]},
        )
        if "gdeltproject.org" in str(req.url)
        else httpx.Response(
            200,
            text='<rss><channel><item><title>RSS hit</title><link>https://rss.example/1</link><pubDate>Thu, 17 Dec 2026</pubDate></item></channel></rss>',
        )
    )
    with httpx.Client(transport=transport) as client:
        ghits = actions.fetch_gdelt_for_query(client, "Tema", limit=2)
        rhits = actions.fetch_rss_for_query(client, "Tema", limit=2)
    assert len(ghits) == 1 and ghits[0]["url"] == "https://news.example/1"
    assert len(rhits) == 1 and rhits[0]["url"] == "https://rss.example/1"

    brief_cur = MagicMock()
    brief_cur.fetchone.side_effect = [
        {"value": "ROOD"},
        {"total": 10, "closed": 2},
        {"cnt": 4},
        {"cnt": 49},
    ]
    brief_cur.fetchall.return_value = [{"source": "GDELT", "severity": "ORANJE", "title": "Tema update"}]
    text = actions.build_telegram_briefing(brief_cur)
    assert "Stoplicht: ROOD" in text and "8 open / 2 gesloten (4 nieuwe treffers)" in text and "49 documenten" in text


def test_action_engine_endpoints(monkeypatch):
    client = TestClient(main.app)

    # PUT /api/state/stoplicht validation + success
    assert client.put("/api/state/stoplicht", json={"stoplicht": "BLAUW"}).status_code == 422
    fake_cur = MagicMock()
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn)
    assert client.put("/api/state/stoplicht", json={"stoplicht": "ROOD"}).status_code == 200
    fake_conn.commit.assert_called_once()

    # GET /api/gaps + PATCH /api/gaps/1 + POST /api/gaps/1/scan (409 lock, 404, 200)
    fake_cur2 = MagicMock()
    fake_cur2.fetchall.side_effect = [
        [{"id": 1, "priority": "KRITIEK", "title": "G1", "status": "Open"}],
        [{"id": 5, "gap_id": 1, "status": "NIEUW", "title": "F1"}],
    ]
    fake_conn2 = MagicMock()
    fake_conn2.cursor.return_value = fake_cur2
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn2)
    gaps_res = client.get("/api/gaps")
    assert gaps_res.status_code == 200
    assert gaps_res.json()["gaps"][0]["new_count"] == 1

    assert client.patch("/api/gaps/1", json={"status": "INVALID"}).status_code == 422

    assert main.GAP_SCAN_LOCK.acquire(blocking=False)
    try:
        assert client.post("/api/gaps/1/scan").status_code == 409
    finally:
        main.GAP_SCAN_LOCK.release()

    monkeypatch.setattr(main.actions, "scan_gap_in_db", lambda *a, **kw: {"gap_id": 1, "new_findings": 1, "drive_hits": 1, "live_hits": 0, "alerts_sent": 0})
    assert client.post("/api/gaps/1/scan").status_code == 200

    # POST /api/findings/1/promote + POST/DELETE /api/vault + POST/DELETE /api/vessels
    fake_cur3 = MagicMock()
    fake_cur3.fetchone.side_effect = [
        {"id": 1, "title": "Hit", "url": "https://x.test", "snippet": "<<Hit>> text"},
        {"id": 99, "title": "Hit", "sha256_hash": "abc"},
        {"id": 1},  # UPDATE gap_findings RETURNING id
    ]
    fake_conn3 = MagicMock()
    fake_conn3.cursor.return_value = fake_cur3
    monkeypatch.setattr(main, "get_conn", lambda: fake_conn3)
    prom = client.post("/api/findings/1/promote", json={"admiralty": "A1"})
    assert prom.status_code == 200
    fake_conn3.commit.assert_called_once()

    # Telegram briefing: 503 when unconfigured, 200 when configured
    monkeypatch.setattr(main, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", "")
    assert client.post("/api/telegram/briefing").status_code == 503

    monkeypatch.setattr(main, "TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", "123")
    monkeypatch.setattr(main.actions, "build_telegram_briefing", lambda cur: "Briefing tekst")
    monkeypatch.setattr(main.actions, "send_telegram_message", lambda t, c, txt: (True, "ok"))
    assert client.post("/api/telegram/briefing").status_code == 200


def test_action_engine_remaining_crud_and_scan_all_endpoints(monkeypatch):
    client = TestClient(main.app)

    # PATCH /api/gaps/1 (success) and 404
    c_gap = MagicMock()
    c_gap.fetchone.side_effect = [{"id": 1, "notes": "Bijgewerkt", "scan_queries": ["q1"]}, None]
    conn_gap = MagicMock()
    conn_gap.cursor.return_value = c_gap
    monkeypatch.setattr(main, "get_conn", lambda: conn_gap)
    assert client.patch("/api/gaps/1", json={"notes": "Bijgewerkt", "scan_queries": ["q1"]}).status_code == 200
    assert client.patch("/api/gaps/999", json={"status": "Open"}).status_code == 404

    # POST /api/gaps/999/scan -> 404
    def raise_missing(*a, **kw):
        raise KeyError("missing")

    monkeypatch.setattr(main.actions, "scan_gap_in_db", raise_missing)
    assert client.post("/api/gaps/999/scan").status_code == 404

    # POST /api/gaps/scan-all (handles single gap failure gracefully, returns partial)
    c_all = MagicMock()
    c_all.fetchall.return_value = [{"id": 1}, {"id": 2}]
    conn_all = MagicMock()
    conn_all.cursor.return_value = c_all
    monkeypatch.setattr(main, "get_conn", lambda: conn_all)

    def scan_partial(get_conn_fn, gid, *a, **kw):
        if gid == 2:
            raise RuntimeError("transient error")
        return {"gap_id": gid, "new_findings": 3, "drive_hits": 1, "live_hits": 2, "alerts_sent": 1}

    monkeypatch.setattr(main.actions, "scan_gap_in_db", scan_partial)
    sa = client.post("/api/gaps/scan-all?notify=false")
    assert sa.status_code == 200
    body_sa = sa.json()
    assert body_sa["status"] == "partial" and body_sa["scanned_gaps"] == 1 and len(body_sa["errors"]) == 1

    # PATCH /api/findings/{id} (200 + 404) & POST /api/findings/{id}/telegram (503/404/200)
    c_find = MagicMock()
    c_find.fetchone.side_effect = [{"id": 10, "status": "GENEGEERD"}, None, {"id": 10, "gap_id": 1, "severity": "ROOD", "source_type": "GDELT", "title": "Hit", "snippet": "sn", "url": "https://x.test"}, None]
    conn_find = MagicMock()
    conn_find.cursor.return_value = c_find
    monkeypatch.setattr(main, "get_conn", lambda: conn_find)
    assert client.patch("/api/findings/10", json={"status": "GENEGEERD"}).status_code == 200
    assert client.patch("/api/findings/999", json={"status": "GENEGEERD"}).status_code == 404

    monkeypatch.setattr(main, "TELEGRAM_BOT_TOKEN", "")
    assert client.post("/api/findings/10/telegram").status_code == 503
    monkeypatch.setattr(main, "TELEGRAM_BOT_TOKEN", "tok")
    monkeypatch.setattr(main, "TELEGRAM_CHAT_ID", "123")
    monkeypatch.setattr(main.actions, "send_telegram_message", lambda t, c, txt: (True, "ok"))
    assert client.post("/api/findings/10/telegram").status_code == 200
    assert client.post("/api/findings/999/telegram").status_code == 404

    # Vault GET/POST/DELETE + Vessels POST/DELETE + Logbook GET/POST
    c_crud = MagicMock()
    c_crud.fetchall.side_effect = [[{"id": 1, "title": "V1"}], [{"id": 7, "summary": "ok"}]]
    c_crud.fetchone.side_effect = [
        {"id": 2, "title": "V2", "sha256_hash": "0" * 64},
        {"id": 2},
        None,
        {"imo": "9999999", "name": "TEST"},
        {"imo": "9999999"},
        None,
        {"id": 8, "summary": "Check"},
    ]
    conn_crud = MagicMock()
    conn_crud.cursor.return_value = c_crud
    monkeypatch.setattr(main, "get_conn", lambda: conn_crud)
    assert client.get("/api/vault").status_code == 200
    assert client.post("/api/vault", json={"title": "V2"}).status_code == 200
    assert client.delete("/api/vault/2").status_code == 200
    assert client.delete("/api/vault/999").status_code == 404
    assert client.post("/api/vessels", json={"imo": "9999999", "name": "TEST"}).status_code == 200
    assert client.delete("/api/vessels/9999999").status_code == 200
    assert client.delete("/api/vessels/1111111").status_code == 404
    assert client.get("/api/logbook").status_code == 200
    assert client.post("/api/logbook", json={"summary": "Check"}).status_code == 200


def test_seed_defaults_schema_constraints_and_ensure_schema_isolation(monkeypatch):
    import re
    import actions

    assert len(actions.DEFAULT_GAPS_SEED) == 10
    for g in actions.DEFAULT_GAPS_SEED:
        assert len(g["priority"]) <= 20
        assert len(g["status"]) <= 30

    assert len(actions.DEFAULT_VAULT_SEED) == 3
    for v in actions.DEFAULT_VAULT_SEED:
        assert len(v["external_id"]) <= 64
        assert len(v["item_type"]) <= 60
        assert len(v["admiralty"]) <= 10
        assert re.fullmatch(r"[0-9a-f]{64}", v["sha256_hash"]), f"Invalid sha256 length/format: {v['external_id']}"

    # Verify ensure_schema continues to Action Engine tables + seed even if earlier step fails
    executed_sql = []

    class FakeCur:
        def execute(self, sql, params=None):
            executed_sql.append(sql)
            if "osint_events_url_uniq" in sql:
                raise RuntimeError("duplicate index failure")

        def close(self):
            pass

    class FakeConn:
        def cursor(self):
            return FakeCur()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    seeded = []
    monkeypatch.setattr(main, "get_conn", lambda: FakeConn())
    monkeypatch.setattr(main.actions, "seed_defaults", lambda cur: seeded.append(True))

    main.ensure_schema(max_attempts=1, delay=0)
    assert seeded == [True]
    joined = "\n".join(executed_sql)
    assert "CREATE TABLE IF NOT EXISTS app_settings" in joined
    assert "CREATE TABLE IF NOT EXISTS intelligence_gaps" in joined
    assert "CREATE TABLE IF NOT EXISTS gap_findings" in joined
    assert "CREATE TABLE IF NOT EXISTS evidence_vault" in joined


def test_drive_sync_progress_callbacks_and_endpoints(monkeypatch, tmp_path):
    import drive_sync

    sa_file = tmp_path / "sa.json"
    sa_file.write_text("{}")

    files = [
        {"id": "f1", "name": "Doc1.txt", "mimeType": "text/plain", "folder_path": "", "size": 10, "modifiedTime": "2026-12-18T00:00:00Z"},
        {"id": "f2", "name": "Doc2.txt", "mimeType": "text/plain", "folder_path": "", "size": 12, "modifiedTime": "2026-12-18T00:01:00Z"},
    ]
    monkeypatch.setattr(drive_sync, "get_access_token", lambda p: "tok")
    monkeypatch.setattr(drive_sync, "list_drive_files_recursive", lambda c, h, fid: (files, False))
    monkeypatch.setattr(drive_sync, "fetch_file_text", lambda c, h, m: (f"Text of {m['name']}", 0))

    fake_cur = MagicMock()
    fake_cur.fetchall.return_value = []
    fake_cur.fetchone.return_value = {"total": 2}
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur

    events = []
    res = drive_sync.sync_drive_to_db(
        lambda: fake_conn,
        "folder-1",
        str(sa_file),
        progress_cb=lambda info: events.append((info["phase"], info["processed"], info["total"], info["current_file"])),
    )
    assert res["synced"] == 2
    assert events[0][0] == "listing"
    assert ("syncing", 0, 2, "") in events
    assert ("syncing", 1, 2, "Doc1.txt") in events
    assert ("syncing", 2, 2, "Doc2.txt") in events
    assert events[-1][0] == "completed" and events[-1][1] == 2


def test_progress_endpoints_and_selective_run_check(monkeypatch):
    client = TestClient(main.app)

    ran = []
    monkeypatch.setattr(main, "cron_fetch_news", lambda: ran.append("news"))
    monkeypatch.setattr(main, "cron_fetch_gdelt", lambda: ran.append("gdelt"))
    monkeypatch.setattr(main, "cron_fetch_aviation", lambda: ran.append("aviation"))
    monkeypatch.setattr(main, "cron_sync_drive", lambda: ran.append("drive"))

    r_bad = client.post("/api/run-check?jobs=unknown")
    assert r_bad.status_code == 422

    r_av = client.post("/api/run-check?jobs=aviation")
    assert r_av.status_code == 200
    assert r_av.json() == {"status": "check_completed", "jobs": ["aviation"]}
    assert ran == ["aviation"]

    p_check = client.get("/api/run-check/progress")
    assert p_check.status_code == 200
    assert p_check.json()["running"] is False
    assert p_check.json()["percent"] == 100
    assert p_check.json()["jobs_completed"] == ["aviation"]

    p_drive = client.get("/api/drive/sync/progress")
    assert p_drive.status_code == 200
    assert "running" in p_drive.json() and "phase" in p_drive.json()

    # Empty jobs param -> 422; duplicate job name deduplicated; exception sets running=False; 409 lock contention
    assert client.post("/api/run-check?jobs=,,,").status_code == 422

    ran.clear()
    r_dup = client.post("/api/run-check?jobs=aviation,aviation")
    assert r_dup.status_code == 200 and r_dup.json()["jobs"] == ["aviation"] and ran == ["aviation"]

    monkeypatch.setattr(main, "cron_fetch_news", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    r_err = client.post("/api/run-check?jobs=news,aviation")
    assert r_err.status_code == 200 and r_err.json()["jobs"] == ["aviation"]
    assert client.get("/api/run-check/progress").json()["running"] is False

    assert main.RUN_CHECK_LOCK.acquire(blocking=False)
    try:
        assert client.post("/api/run-check?jobs=aviation").status_code == 409
    finally:
        main.RUN_CHECK_LOCK.release()


def test_drive_sync_progress_unchanged_errors_and_lock(monkeypatch, tmp_path):
    import drive_sync

    sa_file = tmp_path / "sa.json"
    sa_file.write_text("{}")

    files = [
        {"id": "f1", "name": "Same.txt", "mimeType": "text/plain", "folder_path": "", "size": 10, "modifiedTime": "2026-12-18T00:00:00Z"},
        {"id": "f2", "name": "Broken.pdf", "mimeType": "application/pdf", "folder_path": "", "size": 12, "modifiedTime": "2026-12-18T00:01:00Z"},
    ]
    monkeypatch.setattr(drive_sync, "get_access_token", lambda p: "tok")
    monkeypatch.setattr(drive_sync, "list_drive_files_recursive", lambda c, h, fid: (files, False))
    monkeypatch.setattr(drive_sync, "fetch_file_text", lambda c, h, m: (_ for _ in ()).throw(ValueError("bad pdf")))

    fake_cur = MagicMock()
    fake_cur.fetchall.return_value = [{"drive_file_id": "f1", "drive_modified_time": drive_sync._parse_iso_dt("2026-12-18T00:00:00Z")}]
    fake_cur.fetchone.return_value = {"total": 1}
    fake_conn = MagicMock()
    fake_conn.cursor.return_value = fake_cur

    events = []
    res = drive_sync.sync_drive_to_db(
        lambda: fake_conn,
        "folder-1",
        str(sa_file),
        progress_cb=lambda info: events.append((info["phase"], info["processed"], info["unchanged"], info["errors"])),
    )
    assert res["unchanged"] == 1 and len(res["errors"]) == 1
    assert ("syncing", 1, 1, 0) in events
    assert ("syncing", 2, 1, 1) in events
    assert events[-1] == ("completed", 2, 1, 1)

    client = TestClient(main.app)
    monkeypatch.setattr(main, "GDRIVE_FOLDER_ID", "folder-1")
    monkeypatch.setattr(main, "GDRIVE_SERVICE_ACCOUNT_FILE", str(sa_file))
    assert main.DRIVE_SYNC_LOCK.acquire(blocking=False)
    try:
        assert client.post("/api/drive/sync").status_code == 409
    finally:
        main.DRIVE_SYNC_LOCK.release()


def test_frontend_has_all_page_scan_buttons_and_progress_tracker():
    html = (main.os.path.dirname(main.__file__) + "/../frontend/index.html")
    with open(html, encoding="utf-8") as f:
        content = f.read()
    for required_id in (
        "global-progress-wrap",
        "btn-run-check",
        "btn-overview-scan",
        "btn-test-connections",
        "btn-scan-tema",
        "btn-scan-critical-gaps",
        "btn-scan-all-gaps",
        "scanOpenGaps",
        "btn-scan-maritime",
        "btn-vault-scan",
        "btn-logbook-scan",
        "btn-drive-sync",
        "drive-sync-progress-line",
        "ProgressTracker",
        "gaps-scan-summary",
        "kpi-last-check-badge",
    ):
        assert required_id in content, f"Missing UI element/tracker: {required_id}"


def test_enriched_app_state_and_record_layer_status(monkeypatch):
    import json
    from datetime import datetime, timezone

    # _record_layer_status happy path & silent error fallback
    cur_rec = MagicMock()
    conn_rec = MagicMock()
    conn_rec.cursor.return_value = cur_rec
    monkeypatch.setattr(main, "get_conn", lambda: conn_rec)
    main._record_layer_status("gdelt", "OK", "10 artikelen, 2 nieuw", 10)
    conn_rec.commit.assert_called_once()
    cur_rec.close.assert_called_once()
    conn_rec.close.assert_called_once()
    args, _ = cur_rec.execute.call_args
    assert args[1][0] == "layer_status_gdelt"
    assert json.loads(args[1][1])["count"] == 10

    monkeypatch.setattr(main, "get_conn", lambda: (_ for _ in ()).throw(RuntimeError("db down")))
    main._record_layer_status("rss", "WARN", "fout", 0)  # must not raise

    # Enriched GET /api/state combining persisted layer telemetry and DB fallbacks
    now = datetime(2026, 12, 18, 1, 10, tzinfo=timezone.utc)
    cur_st = MagicMock()
    cur_st.fetchone.side_effect = [
        {"value": "ROOD"},  # stoplicht
        {"id": 8, "trigger_type": "MANUAL", "stoplicht_status": "ROOD", "ran_at": now, "summary": "Voltooid"},  # last_check
        {"cnt": 49, "ts": now},  # drive docs fallback
        {"cnt": 12, "ts": now},  # aviation count
        {"title": "Corridor scan: 55 toestellen actief"},  # aviation latest title
        {"total": 10, "closed": 1, "scanned": 10, "last_scanned_at": now},  # gaps summary
        {"total_findings": 92, "new_findings": 14},  # findings summary
        {"cnt": 4},  # vessels count
    ]
    cur_st.fetchall.side_effect = [
        [{"key": "layer_status_gdelt", "value": json.dumps({"status": "OK", "detail": "8 artikelen", "count": 8, "checked_at": now.isoformat()})}],
        [{"source": "RSS", "cnt": 35, "ts": now}],
    ]
    conn_st = MagicMock()
    conn_st.cursor.return_value = cur_st
    monkeypatch.setattr(main, "get_conn", lambda: conn_st)

    client = TestClient(main.app)
    resp = client.get("/api/state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["stoplicht"] == "ROOD"
    assert body["last_check"]["id"] == 8
    assert body["layers"]["drive"]["count"] == 49 and body["layers"]["drive"]["status"] == "OK"
    assert body["layers"]["gdelt"]["detail"] == "8 artikelen"
    assert body["layers"]["rss"]["count"] == 35
    assert body["layers"]["aviation"]["count"] == 12
    assert body["gaps_summary"]["scanned"] == 10 and body["gaps_summary"]["total_findings"] == 92
    assert body["vessels_count"] == 4

    # _merge_layer preserves count==0 (does not replace 0 with fallback_cnt) + handles invalid JSON + last_check None
    cur_zero = MagicMock()
    cur_zero.fetchone.side_effect = [
        {"value": "ORANJE"},
        None,  # no check_runs
        {"cnt": 49, "ts": now},
        {"cnt": 12, "ts": now},
        None,
        {"total": 0, "closed": 0, "scanned": 0, "last_scanned_at": None},
        {"total_findings": 0, "new_findings": 0},
        {"cnt": 0},
    ]
    cur_zero.fetchall.side_effect = [
        [
            {"key": "layer_status_gdelt", "value": json.dumps({"status": "WARN", "detail": "GDELT HTTP 429", "count": 0, "checked_at": now.isoformat()})},
            {"key": "layer_status_rss", "value": "{invalid-json"},
        ],
        [{"source": "GDELT", "cnt": 25, "ts": now}, {"source": "RSS", "cnt": 35, "ts": now}],
    ]
    conn_zero = MagicMock()
    conn_zero.cursor.return_value = cur_zero
    monkeypatch.setattr(main, "get_conn", lambda: conn_zero)
    rz = client.get("/api/state")
    assert rz.status_code == 200
    bz = rz.json()
    assert bz["last_check"] is None
    assert bz["layers"]["gdelt"]["status"] == "WARN" and bz["layers"]["gdelt"]["count"] == 0
    assert bz["layers"]["rss"]["status"] == "OK" and bz["layers"]["rss"]["count"] == 35


def test_cron_layers_record_telemetry_and_manual_check_status(monkeypatch):
    recorded = []
    monkeypatch.setattr(main, "_record_layer_status", lambda l, s, d, c=0: recorded.append((l, s, d, c)))

    class FakeResp:
        def __init__(self, status_code, payload=None, text=""):
            self.status_code = status_code
            self._payload = payload
            self.text = text

        def json(self):
            return self._payload

    cur_ok = MagicMock()
    cur_ok.fetchone.return_value = {"id": 1}
    conn_ok = MagicMock()
    conn_ok.cursor.return_value = cur_ok
    monkeypatch.setattr(main, "get_conn", lambda: conn_ok)
    monkeypatch.setattr(main, "send_alert", lambda m: True)

    # cron_fetch_news inside manual check must NOT insert a CRON check_runs row
    monkeypatch.setattr(
        main.httpx,
        "get",
        lambda url, **kw: FakeResp(200, text="<rss><channel><item><title>Hit</title><link>https://news.test/a</link></item></channel></rss>"),
    )
    main._CHECK_CTX.in_manual_check = True
    try:
        assert main.cron_fetch_news() is True
    finally:
        main._CHECK_CTX.in_manual_check = False
    executed_sql = "\n".join(call.args[0] for call in cur_ok.execute.call_args_list)
    assert "INSERT INTO check_runs" not in executed_sql
    assert recorded[-1][0] == "rss" and recorded[-1][1] == "OK"

    # gdelt 429 & aviation timeout return False and record WARN with count=0
    monkeypatch.setattr(main.httpx, "get", lambda url, **kw: FakeResp(429))
    assert main.cron_fetch_gdelt() is False
    assert recorded[-1] == ("gdelt", "WARN", "GDELT HTTP 429", 0)

    monkeypatch.setattr(main.httpx, "get", lambda url, **kw: (_ for _ in ()).throw(RuntimeError("timeout")))
    assert main.cron_fetch_aviation() is False
    assert recorded[-1] == ("aviation", "WARN", "adsb.lol & OpenSky rate-limit/timeout", 0)

    # manual_check tracks jobs_failed when a job returns False and records MANUAL check_runs
    cur_mc = MagicMock()
    cur_mc.fetchone.return_value = {"value": "ORANJE"}
    conn_mc = MagicMock()
    conn_mc.cursor.return_value = cur_mc
    monkeypatch.setattr(main, "get_conn", lambda: conn_mc)
    monkeypatch.setattr(main, "cron_fetch_news", lambda: True)
    monkeypatch.setattr(main, "cron_fetch_gdelt", lambda: False)
    client = TestClient(main.app)
    r_mc = client.post("/api/run-check?jobs=news,gdelt")
    assert r_mc.status_code == 200
    assert r_mc.json() == {"status": "check_completed", "jobs": ["news"], "jobs_failed": ["gdelt"]}
    mc_sql = "\n".join(call.args[0] for call in cur_mc.execute.call_args_list)
    assert "INSERT INTO check_runs" in mc_sql


def test_nginx_gzip_and_pooled_connection():
    nginx_path = main.os.path.dirname(main.__file__) + "/../nginx.conf"
    with open(nginx_path, encoding="utf-8") as f:
        nc = f.read()
    assert "gzip on;" in nc
    assert "application/json" in nc

    raw = MagicMock()
    raw.closed = 0
    pool = MagicMock()
    pc = main._PooledConnection(pool, raw)
    pc.close()
    pc.close()  # double-close is a safe no-op
    raw.rollback.assert_called_once()
    pool.putconn.assert_called_once_with(raw, close=False)


def test_actions_or_tsquery_relevance_and_caching(monkeypatch):
    import actions
    import httpx

    # 1. Safe OR-tokenized to_tsquery strips punctuation/hyphens and uses %s parameters
    cur = MagicMock()
    cur.fetchall.return_value = [
        {"id": 9, "name": "Tema_Doc.pdf", "category": "BRON", "web_view_link": "https://drive.google.com/file/d/9", "snippet": "<<Tema>>"}
    ]
    hits = actions.search_drive_for_query(cur, "Zentro-Solutions 'Tema': Port; 2,75t!", limit=4)
    assert len(hits) == 1
    sql_executed, params = cur.execute.call_args[0]
    assert "to_tsquery('simple', %s)" in sql_executed
    assert " | " in params[0] and "'" not in params[0] and ";" not in params[0]

    # 2. Relevance scoring distinguishes high-signal matches from noise
    hi = actions.score_finding_relevance("Tema Port gari", ["Tema gari"], "NACOC Tema cocaine bust", "2.75 tonnes gari")
    lo = actions.score_finding_relevance("Tema Port gari", ["Tema gari"], "Weather forecast Tokyo", "Sunny skies")
    assert hi >= 50 and lo < 15

    # 3. Regional feed cache avoids redundant fetches within TTL
    calls = {"n": 0}
    rss_xml = '<rss><channel><item><title>Jos Leijdekkers Tema update</title><link>https://nos.nl/a/1</link><pubDate>Thu, 18 Dec 2026</pubDate></item></channel></rss>'

    def handler(req):
        calls["n"] += 1
        return httpx.Response(200, text=rss_xml)

    with actions.REGIONAL_CACHE_LOCK:
        actions.REGIONAL_CACHE["ts"] = 0.0
        actions.REGIONAL_CACHE["entries"] = []
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        res1 = actions.search_regional_feeds_for_query(c, "Leijdekkers Tema", limit=4)
        first_calls = calls["n"]
        res2 = actions.search_regional_feeds_for_query(c, "Leijdekkers Tema", limit=4)
        assert len(res1) >= 1 and res1[0]["source_type"] == "REGIONAL"
        assert calls["n"] == first_calls  # served from 10-min TTL cache

    # 4. GDELT 5-min TTL cache
    gcalls = {"n": 0}

    def ghandler(req):
        gcalls["n"] += 1
        return httpx.Response(200, json={"articles": [{"title": "Tema update", "url": "https://gdelt.test/1", "domain": "gdelt.test", "seendate": "20261218"}]})

    with actions.GDELT_CACHE_LOCK:
        actions.GDELT_CACHE.clear()
        actions._GDELT_LAST_CALL = 0.0
    with httpx.Client(transport=httpx.MockTransport(ghandler)) as gc:
        g1 = actions.fetch_gdelt_for_query(gc, "Tema cache test", limit=3)
        g2 = actions.fetch_gdelt_for_query(gc, "Tema cache test", limit=3)
        assert len(g1) == 1 and len(g2) == 1 and gcalls["n"] == 1


def test_adsb_lol_multi_hub_flagging_and_parallel_manual_check(monkeypatch):
    recorded = []
    alerts = []
    monkeypatch.setattr(main, "_record_layer_status", lambda l, s, d, c=0: recorded.append((l, s, d, c)))
    monkeypatch.setattr(main, "send_alert", lambda m: alerts.append(m) or True)

    cur = MagicMock()
    conn = MagicMock()
    conn.cursor.return_value = cur
    monkeypatch.setattr(main, "get_conn", lambda: conn)

    class FakeResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    def fake_get(url, **kw):
        assert "api.adsb.lol" in url
        # Duplicate ICAO hex across two hubs + one 7Q- Malawi tail number
        return FakeResp(200, {"ac": [{"hex": "abc123", "r": "7Q-TEST", "flight": "ZNT1"}]})

    monkeypatch.setattr(main.httpx, "get", fake_get)
    assert main.cron_fetch_aviation() is True
    assert len(alerts) == 1 and "7Q-TEST" in alerts[0]
    assert recorded[-1][0] == "aviation" and recorded[-1][3] == 1  # 1 deduplicated aircraft

    # Parallel manual_check sets _CHECK_CTX.in_manual_check inside each worker thread and preserves order
    ctx_seen = {}

    def mk_job(name):
        def _j():
            ctx_seen[name] = getattr(main._CHECK_CTX, "in_manual_check", False)
            return True
        return _j

    cur_mc = MagicMock()
    cur_mc.fetchone.return_value = {"value": "ORANJE"}
    conn_mc = MagicMock()
    conn_mc.cursor.return_value = cur_mc
    monkeypatch.setattr(main, "get_conn", lambda: conn_mc)
    monkeypatch.setattr(main, "cron_fetch_news", mk_job("news"))
    monkeypatch.setattr(main, "cron_fetch_gdelt", mk_job("gdelt"))
    monkeypatch.setattr(main, "cron_fetch_aviation", mk_job("aviation"))

    client = TestClient(main.app)
    resp = client.post("/api/run-check?jobs=aviation,news,gdelt")
    assert resp.status_code == 200
    assert resp.json()["jobs"] == ["aviation", "news", "gdelt"]
    assert ctx_seen == {"aviation": True, "news": True, "gdelt": True}


def test_pooled_connection_lifecycle_and_rollback_close(monkeypatch):
    # Healthy raw connection returns cleanly with close=False; double close is idempotent.
    raw_ok = MagicMock()
    raw_ok.closed = 0
    pool = MagicMock()
    wrapped_ok = main._PooledConnection(pool, raw_ok)
    wrapped_ok.close()
    wrapped_ok.close()
    raw_ok.rollback.assert_called_once()
    pool.putconn.assert_called_once_with(raw_ok, close=False)

    # Failing rollback marks connection broken -> putconn(..., close=True)
    raw_bad = MagicMock()
    raw_bad.closed = 0
    raw_bad.rollback.side_effect = RuntimeError("broken socket")
    pool2 = MagicMock()
    wrapped_bad = main._PooledConnection(pool2, raw_bad)
    wrapped_bad.close()
    pool2.putconn.assert_called_once_with(raw_bad, close=True)

    # _get_pool / close_db_pool initialization & teardown
    created_pools = []

    class FakePool:
        def __init__(self, minconn, maxconn, dsn, cursor_factory=None):
            self.closed_all = False
            created_pools.append(self)

        def closeall(self):
            self.closed_all = True

    monkeypatch.setattr(main, "_DB_POOL", None)
    monkeypatch.setattr(main, "ThreadedConnectionPool", FakePool)
    p1 = main._get_pool()
    p2 = main._get_pool()
    assert p1 is p2 and len(created_pools) == 1
    main.close_db_pool()
    assert created_pools[0].closed_all is True
    assert main._DB_POOL is None


def test_drive_sync_phased_concurrent_and_error_isolation(monkeypatch, tmp_path):
    import drive_sync

    sa_file = tmp_path / "sa.json"
    sa_file.write_text("{}", encoding="utf-8")

    timeline = []
    files_meta = [
        {"id": "f1", "name": "ok.txt", "mimeType": "text/plain", "size": "12", "modifiedTime": "2026-01-02T00:00:00Z"},
        {"id": "f2", "name": "fail.txt", "mimeType": "text/plain", "size": "12", "modifiedTime": "2026-01-02T00:00:00Z"},
    ]

    cur1 = MagicMock()
    cur1.fetchall.side_effect = lambda: (timeline.append("phase1_read"), [])[1]
    conn1 = MagicMock()
    conn1.cursor.return_value = cur1
    conn1.close.side_effect = lambda: timeline.append("phase1_close")

    cur3 = MagicMock()
    cur3.fetchall.return_value = []
    cur3.fetchone.return_value = {"total": 1}
    conn3 = MagicMock()
    conn3.cursor.return_value = cur3
    conn_iter = iter([conn1, conn3])

    class FakeClient:
        def __init__(self, **kwargs):
            self.closed = False

        def close(self):
            self.closed = True

    def fake_fetch(client, headers, meta):
        timeline.append(f"fetch_{meta['id']}")
        if meta["id"] == "f2":
            raise RuntimeError("boom download")
        return ("tekst uit ok", 1)

    monkeypatch.setattr(drive_sync, "get_access_token", lambda p: "tok")
    monkeypatch.setattr(drive_sync, "list_drive_files_recursive", lambda c, h, fid: (files_meta, False))
    monkeypatch.setattr(drive_sync, "fetch_file_text", fake_fetch)
    monkeypatch.setattr(drive_sync.httpx, "Client", FakeClient)

    progress_events = []
    res = drive_sync.sync_drive_to_db(
        lambda: next(conn_iter),
        "folder123",
        str(sa_file),
        http_client=None,
        progress_cb=lambda info: progress_events.append(dict(info)),
    )
    # Phase 1 DB read & close finished BEFORE Phase 2 concurrent fetches started
    assert timeline.index("phase1_close") < timeline.index("fetch_f1")
    assert timeline.index("phase1_close") < timeline.index("fetch_f2")
    assert res["synced"] == 1
    assert len(res["errors"]) == 1 and "fail.txt" in res["errors"][0]
    assert progress_events[-1]["phase"] == "completed"


def test_relevance_word_boundaries_nfkd_and_gap_scan_filtering(monkeypatch):
    import actions

    # Word-boundary & NFKD checks
    assert actions.score_finding_relevance("Tema Port", ["gari"], "Bulgaria court ruling", "Trade dispute") < 15
    assert actions.score_finding_relevance("Cocaine route", ["cocaine"], "Grote cocaïne vangst in haven", "") >= 15

    # scan_gap_in_db keeps DRIVE & relevant REGIONAL hits, drops noisy GDELT/RSS < 15
    cur1 = MagicMock()
    cur1.fetchone.return_value = {
        "id": 8,
        "priority": "HOOG",
        "title": "Tema Port Gari #1",
        "scan_queries": ["Tema Port gari"],
    }
    cur1.fetchall.return_value = []  # no Drive hits initially -> supply via search_drive_for_query
    conn1 = MagicMock()
    conn1.cursor.return_value = cur1

    inserted_rows = []
    cur3 = MagicMock()

    def fake_exec(sql, params=None):
        if "INSERT INTO gap_findings" in sql and params:
            inserted_rows.append(params)

    cur3.execute.side_effect = fake_exec
    cur3.fetchone.return_value = {"id": 99}
    conn3 = MagicMock()
    conn3.cursor.return_value = cur3
    conn_iter = iter([conn1, conn3])

    monkeypatch.setattr(
        actions,
        "search_drive_for_query",
        lambda c, q, limit=4: [{"source_type": "DRIVE", "title": "Tema Dossier", "snippet": "Gari", "url": None, "doc_id": 5}],
    )
    monkeypatch.setattr(
        actions,
        "fetch_gdelt_for_query",
        lambda cl, q, limit=4: [{"source_type": "GDELT", "title": "Bulgaria tourism update", "snippet": "Nothing relevant", "url": "https://ex.test/1", "doc_id": None}],
    )
    monkeypatch.setattr(actions, "fetch_rss_for_query", lambda cl, q, limit=4: [])
    monkeypatch.setattr(
        actions,
        "search_regional_feeds_for_query",
        lambda cl, q, limit=4: [{"source_type": "REGIONAL", "title": "Tema Port gari cocaine bust", "snippet": "NACOC seizure at Tema", "url": "https://gh.test/2", "doc_id": None}],
    )

    res = actions.scan_gap_in_db(lambda: next(conn_iter), 8, lambda s: "ORANJE", notify_telegram=False)
    sources = {row[1] for row in inserted_rows}
    assert "DRIVE" in sources
    assert "REGIONAL" in sources
    assert "GDELT" not in sources
    assert res["new_findings"] == 2


def test_cron_news_regional_aviation_opensky_fallback_and_ensure_schema(monkeypatch):
    import actions

    # 1. cron_fetch_news ingests matching regional headlines alongside RSS
    fake_rss = MagicMock()
    fake_rss.status_code = 200
    fake_rss.text = "<rss><channel></channel></rss>"
    monkeypatch.setattr(main.httpx, "get", lambda *a, **kw: fake_rss)
    monkeypatch.setattr(
        actions,
        "fetch_regional_feeds",
        lambda cl, force=False: [
            {"source_name": "CitiNews", "title": "Tema Port NACOC cocaine seizure update", "url": "https://citinewsroom.com/1"},
            {"source_name": "CitiNews", "title": "Local football league match", "url": "https://citinewsroom.com/2"},
            {"source_name": "NOS", "title": "Systematisch onderzoek in Nederland", "url": "https://nos.nl/3"},
        ],
    )
    recorded_events = []
    cur_news = MagicMock()
    cur_news.fetchone.return_value = {"id": 1}
    cur_news.execute.side_effect = lambda sql, params=None: recorded_events.append(params) if params and "osint_events" in sql else None
    conn_news = MagicMock()
    conn_news.cursor.return_value = cur_news
    monkeypatch.setattr(main, "get_conn", lambda: conn_news)
    assert main.cron_fetch_news() is True
    assert any(p and p[0] == "REGIONAL:CitiNews" for p in recorded_events)
    assert not any(p and "football" in str(p[2]).lower() for p in recorded_events)
    assert not any(p and "systematisch" in str(p[2]).lower() for p in recorded_events)

    # 2. cron_fetch_aviation falls back to OpenSky if all 5 adsb.lol hubs fail
    recorded_layers = []
    monkeypatch.setattr(main, "_record_layer_status", lambda *a: recorded_layers.append(a))

    def fake_av_get(url, timeout=6):
        r = MagicMock()
        if "adsb.lol" in url:
            raise RuntimeError("adsb down")
        r.status_code = 200
        r.json.return_value = {"states": [["icao1"], ["icao2"]]}
        return r

    cur_av = MagicMock()
    conn_av = MagicMock()
    conn_av.cursor.return_value = cur_av
    monkeypatch.setattr(main, "get_conn", lambda: conn_av)
    monkeypatch.setattr(main.httpx, "get", fake_av_get)
    assert main.cron_fetch_aviation() is True
    assert recorded_layers[-1][0] == "aviation" and "OpenSky fallback: 2" in recorded_layers[-1][2]

    # 3. ensure_schema creates all new performance indexes
    ddl_sql = []
    cur_sch = MagicMock()
    cur_sch.execute.side_effect = lambda sql, *a, **kw: ddl_sql.append(str(sql))
    conn_sch = MagicMock()
    conn_sch.cursor.return_value = cur_sch
    monkeypatch.setattr(main, "get_conn", lambda: conn_sch)
    monkeypatch.setattr(actions, "seed_defaults", lambda c: None)
    main.ensure_schema(max_attempts=1, delay=0)
    joined = "\n".join(ddl_sql)
    assert "osint_events_cat_created_idx" in joined
    assert "check_runs_ran_at_idx" in joined
    assert "gap_findings_found_at_idx" in joined


def test_gap_scan_status_transitions_and_promote_advances_gap(monkeypatch):
    import actions

    def _run_scan(gap_status, drive_hits, new_row_ret, has_active_ret=True, returning_status=None):
        executed = []
        cur = MagicMock()

        def fake_exec(sql, params=None):
            executed.append((str(sql), params))

        cur.execute.side_effect = fake_exec
        side_effects = [{"id": 5, "priority": "KRITIEK", "title": "Gat 5", "status": gap_status, "scan_queries": ["q1"]}]
        side_effects.extend([new_row_ret] * len(drive_hits))
        if gap_status == "Open" and new_row_ret is None and len(drive_hits) > 0:
            side_effects.append({"has_active": has_active_ret})
        side_effects.append({"status": returning_status if returning_status is not None else (
            "In Onderzoek" if (gap_status == "Open" and ((new_row_ret is not None and len(drive_hits) > 0) or (has_active_ret and len(drive_hits) > 0))) else gap_status
        )})
        cur.fetchone.side_effect = side_effects
        conn = MagicMock()
        conn.cursor.return_value = cur

        monkeypatch.setattr(actions, "search_drive_for_query", lambda c, q, limit=4: list(drive_hits))
        monkeypatch.setattr(actions, "fetch_gdelt_for_query", lambda cl, q, limit=4: [])
        monkeypatch.setattr(actions, "fetch_rss_for_query", lambda cl, q, limit=4: [])
        monkeypatch.setattr(actions, "search_regional_feeds_for_query", lambda cl, q, limit=4: [])

        res = actions.scan_gap_in_db(lambda: conn, 5, main.classify, notify_telegram=False)
        return res, "\n".join(s for s, _ in executed)

    # 1. Open gap with existing active duplicate hits (new_findings == 0, has_active == True) -> In Onderzoek
    res_dup, sql_dup = _run_scan(
        "Open",
        [{"source_type": "DRIVE", "title": "Existing Hit", "snippet": "sn", "url": None, "doc_id": 9}],
        None,
        has_active_ret=True,
    )
    assert res_dup["new_findings"] == 0
    assert res_dup["status"] == "In Onderzoek"
    assert res_dup["status_changed"] is True
    assert "CASE WHEN status = 'Open' THEN 'In Onderzoek' ELSE status END" in sql_dup

    # 1b. Open gap where existing candidate is GENEGEERD (has_active == False) -> stays Open
    res_ignored, _ = _run_scan(
        "Open",
        [{"source_type": "DRIVE", "title": "Ignored Hit", "snippet": "sn", "url": None, "doc_id": 9}],
        None,
        has_active_ret=False,
    )
    assert res_ignored["status"] == "Open"
    assert res_ignored["status_changed"] is False

    # 1c. Concurrent analyst closes gap during scan -> DB RETURNING status='Gesloten' overrides stale prev
    res_concurrent, _ = _run_scan(
        "Open",
        [{"source_type": "DRIVE", "title": "Hit", "snippet": "sn", "url": None, "doc_id": 9}],
        {"id": 51},
        returning_status="Gesloten",
    )
    assert res_concurrent["status"] == "Gesloten"

    # 2. Open gap with 0 hits -> remains Open (status_changed=False)
    res_empty, _ = _run_scan("Open", [], None)
    assert res_empty["status"] == "Open"
    assert res_empty["status_changed"] is False

    # 3. Gedeeltelijk or Gesloten gap -> never downgraded (status_changed=False)
    for keep_status in ("Gedeeltelijk", "Gesloten"):
        res_keep, _ = _run_scan(
            keep_status,
            [{"source_type": "DRIVE", "title": "Hit", "snippet": "sn", "url": None, "doc_id": 9}],
            {"id": 50},
        )
        assert res_keep["status"] == keep_status
        assert res_keep["status_changed"] is False

    # 4. POST /api/findings/{id}/promote advances parent gap once, never double-advances if already GEVERIFIEERD
    promo_sql = []
    cur_p = MagicMock()
    cur_p.execute.side_effect = lambda sql, params=None: promo_sql.append((str(sql), params))
    cur_p.fetchone.side_effect = [
        {"id": 12, "gap_id": 5, "title": "Tref", "url": "https://x.test", "snippet": "sn"},
        {"id": 77, "title": "Tref", "sha256_hash": "abc"},
        {"id": 12},
    ]
    conn_p = MagicMock()
    conn_p.cursor.return_value = cur_p
    monkeypatch.setattr(main, "get_conn", lambda: conn_p)

    client = TestClient(main.app)
    r = client.post("/api/findings/12/promote", json={"admiralty": "B2"})
    assert r.status_code == 200
    joined_p = "\n".join(s for s, _ in promo_sql)
    assert "UPDATE intelligence_gaps" in joined_p
    assert "WHEN status = 'Open' THEN 'In Onderzoek'" in joined_p
    assert "WHEN status = 'In Onderzoek' THEN 'Gedeeltelijk'" in joined_p
    assert any(p == (5,) and "UPDATE intelligence_gaps" in s for s, p in promo_sql)

    # Re-promoting already-GEVERIFIEERD finding -> UPDATE gap_findings RETURNING id gives None -> NO intelligence_gaps UPDATE
    promo_sql2 = []
    cur_p2 = MagicMock()
    cur_p2.execute.side_effect = lambda sql, params=None: promo_sql2.append((str(sql), params))
    cur_p2.fetchone.side_effect = [
        {"id": 12, "gap_id": 5, "title": "Tref", "url": "https://x.test", "snippet": "sn"},
        {"id": 77, "title": "Tref", "sha256_hash": "abc"},
        None,
    ]
    conn_p2 = MagicMock()
    conn_p2.cursor.return_value = cur_p2
    monkeypatch.setattr(main, "get_conn", lambda: conn_p2)
    assert client.post("/api/findings/12/promote", json={"admiralty": "B2"}).status_code == 200
    assert not any("UPDATE intelligence_gaps" in s for s, _ in promo_sql2)


def test_keyword_dedup_and_single_file_drive_phase_isolation(monkeypatch, tmp_path):
    import actions
    import drive_sync
    import httpx

    # 1. Deduplicated _KEYWORD_PATTERNS: "cocaïne" / "cocaine" counts once (25), not twice (50)
    assert actions.count_target_keyword_hits("Politie vindt cocaïne in Rotterdam") == 1
    assert actions.score_finding_relevance("Agnes Bio", ["Agnes Bio"], "Politie vindt cocaïne in Rotterdam", "") == 25

    monkeypatch.setattr(
        actions,
        "fetch_regional_feeds",
        lambda cl, force=False: [
            {"source_name": "NOS", "title": "Politie onderschept cocaïne in Rotterdam", "published": "", "url": "https://nos.nl/1"},
        ],
    )
    with httpx.Client() as cl:
        assert actions.search_regional_feeds_for_query(cl, "Agnes Bio") == []

    # 2. Single-file incremental Drive sync (len(to_fetch) == 1) prefetches BEFORE opening Phase 3 DB connection
    sa_file = tmp_path / "sa.json"
    sa_file.write_text("{}", encoding="utf-8")
    timeline = []

    cur1 = MagicMock()
    cur1.fetchall.return_value = []
    conn1 = MagicMock()
    conn1.cursor.return_value = cur1
    conn1.close.side_effect = lambda: timeline.append("p1_close")

    cur3 = MagicMock()
    cur3.fetchall.return_value = []
    cur3.fetchone.return_value = {"total": 1}
    conn3 = MagicMock()
    conn3.cursor.return_value = cur3

    def fake_get_conn():
        if "p1_close" not in timeline:
            return conn1
        timeline.append("p3_open")
        return conn3

    monkeypatch.setattr(drive_sync, "get_access_token", lambda p: "tok")
    monkeypatch.setattr(
        drive_sync,
        "list_drive_files_recursive",
        lambda c, h, fid: ([{"id": "single1", "name": "Single.pdf", "mimeType": "application/pdf", "size": "10", "modifiedTime": "2026-01-01T00:00:00Z"}], False),
    )

    def fake_fetch(c, h, m):
        timeline.append("phase2_fetch")
        return ("Inhoud single pdf", 1)

    monkeypatch.setattr(drive_sync, "fetch_file_text", fake_fetch)
    phases = []
    res = drive_sync.sync_drive_to_db(
        fake_get_conn,
        "fld",
        str(sa_file),
        http_client=None,
        progress_cb=lambda info: phases.append(info["phase"]),
    )
    assert res["synced"] == 1
    assert timeline == ["p1_close", "phase2_fetch", "p3_open"]
    assert "downloading" in phases



