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
    fake_conn.commit.assert_called_once()
    fake_cur.close.assert_called_once()
    fake_conn.close.assert_called_once()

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
