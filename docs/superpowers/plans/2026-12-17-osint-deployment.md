# OSINT Command Center v4.5 Production Deployment Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prepare the OSINT Command Center v4.5 repository for secure HTTPS deployment at `https://osint.pivotcrew.io` behind an `oauth2-proxy` Google-login wall (`you@gmail.com` allowlist) on a Docker + Traefik VPS.

**Architecture:** `oauth2-proxy` acts as the sole Traefik-exposed entrypoint, forwarding authenticated traffic on the internal `osint_default` Docker network to `web` (`nginx`), which serves the static v4.5 frontend and proxies `/api/*` to FastAPI (`api`) backed by PostgreSQL (`db`).

**Tech Stack:** Docker Compose, Traefik (Let's Encrypt), `quay.io/oauth2-proxy/oauth2-proxy:v7.8.1`, Nginx Alpine, FastAPI, PostgreSQL 16, Pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-osint-deployment-design.md`

## Global Constraints
- Public repo OPSEC: NEVER commit personal email addresses, VPS IPs, `.env`, `.env.prod`, `deploy/allowed-emails.txt`, `.hostinger/`, or credentials.
- `oauth2-proxy` MUST NOT set `OAUTH2_PROXY_EMAIL_DOMAINS` (or `*`), and MUST enforce `OAUTH2_PROXY_AUTHENTICATED_EMAILS_FILE`.
- Only `oauth2-proxy` may carry `traefik.enable=true` in `docker-compose.prod.yml`; `db`, `api`, and `web` must expose zero host ports.

## Review Focus
- Accidental `OAUTH2_PROXY_EMAIL_DOMAINS=*` allowing any Google user past the login wall: pinned by config assertion test.
- Unauthenticated `/api/*` returning HTTP 302 login page HTML instead of `401`: pinned by `OAUTH2_PROXY_API_ROUTES: "^/api/"` assertion.
- Leaked personal email, VPS IP, or secrets in tracked files: pinned by `.gitignore` + diff scan.
- Unbounded `limit` parameter on `/api/events` or leaked DB cursors/connections on error: pinned by FastAPI `TestClient` tests.
- Open wildcard CORS (`allow_origins=["*"]`) in production: pinned by `parse_cors_origins` tests.

---

### Task 1: `.gitignore` + Backend Hardening Tests (`backend/test_main.py`)

**Files:**
- Modify: `.gitignore`
- Create: `backend/test_main.py`

**Interfaces:**
- Consumes: `backend.main.parse_cors_origins`, `backend.main.app`, `backend.main.classify`, `backend.main.insert_event`
- Produces: Passing unit & config security suite in `backend/test_main.py`

- [ ] **Step 1: Update `.gitignore` to exclude production secrets and allowlists**

Add `.env.prod`, `.pytest_cache/`, `deploy/allowed-emails.txt`, and `.hostinger/` to `.gitignore`.

- [ ] **Step 2: Write failing tests in `backend/test_main.py`**

Tests cover:
1. `parse_cors_origins(None)` and `parse_cors_origins("")` -> `["http://localhost:8088", "http://127.0.0.1:8088"]`
2. `parse_cors_origins("https://osint.pivotcrew.io")` -> `["https://osint.pivotcrew.io"]`
3. `parse_cors_origins(" https://a.test , https://b.test ")` -> `["https://a.test", "https://b.test"]`
4. `GET /api/events?limit=0` -> `422`, `GET /api/events?limit=201` -> `422`, `GET /api/events?limit=50` -> `200` (with mocked `get_conn`)
5. `classify(None)` -> `"GROEN"`, `classify("Tema Port seizure")` -> `"ORANJE"`, `insert_event` with empty `title` or `None` `url` -> `False`
6. `nginx.conf` contains `server_tokens off;` and `X-Robots-Tag "noindex, nofollow"`
7. `docker-compose.prod.yml` exposes no `ports:`, sets `traefik.enable=true` only on `oauth2-proxy`, enforces `OAUTH2_PROXY_AUTHENTICATED_EMAILS_FILE`, sets `OAUTH2_PROXY_API_ROUTES`, and omits `OAUTH2_PROXY_EMAIL_DOMAINS`

- [ ] **Step 3: Run pytest to verify failure**

Run pytest inside an ephemeral Python container against `backend/` and expect FAIL.

---

### Task 2: Harden `backend/main.py`, `nginx.conf`, and `docker-compose.yml`

**Files:**
- Modify: `backend/main.py`
- Modify: `nginx.conf`
- Modify: `docker-compose.yml`

- [ ] **Step 1: Implement `parse_cors_origins(raw: str | None) -> list[str]`, `Query(50, ge=1, le=200)`, and `try/finally` DB cleanup in `backend/main.py`**
- [ ] **Step 2: Harden `nginx.conf` with `server_tokens off;` and security/noindex headers**
- [ ] **Step 3: Bind `docker-compose.yml` web port to `127.0.0.1:8088:80` and pass `CORS_ORIGINS`**

---

### Task 3: Add Production Compose & Deployment Docs

**Files:**
- Create: `docker-compose.prod.yml`
- Create: `.env.prod.example`
- Create: `deploy/allowed-emails.txt.example`
- Create: `deploy/DEPLOY.md`
- Modify: `README.md`

- [ ] **Step 1: Create `docker-compose.prod.yml` with `db`, `api`, `web`, and `oauth2-proxy` (`v7.8.1`) + Traefik labels**
- [ ] **Step 2: Create `.env.prod.example`, `deploy/allowed-emails.txt.example`, `deploy/DEPLOY.md`, and update `README.md`**
- [ ] **Step 3: Run full `pytest` suite and `docker compose config -q` on both compose files**

Expected: All unit & security tests PASS, both compose configs validate with exit code 0.

---

### Task 4: Local Stack Verification & OPSEC Check

- [ ] **Step 1: Rebuild local stack (`docker compose up -d --build`) and verify `/api/health`, `/api/events?limit=0` (`422`), `/api/events?limit=5` (`200`), and `X-Robots-Tag` header**
- [ ] **Step 2: Verify `git diff` contains zero personal email addresses, server IPs, or real secrets**
- [ ] **Step 3: Commit on `feat/prod-deploy-prep`**
