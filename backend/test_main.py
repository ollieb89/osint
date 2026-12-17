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
