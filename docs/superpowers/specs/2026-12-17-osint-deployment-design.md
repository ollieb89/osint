# OSINT Command Center v4.5 — Deployment Design (`osint.pivotcrew.io`)

**Date:** 2026-12-17  
**Target Domain:** `https://osint.pivotcrew.io`  
**Owner:** Personal deployment (separate from Pivotcrew Workspace billing/GCP)

## Intent & Goals

Expose the OSINT Command Center v4.5 dashboard at `https://osint.pivotcrew.io` behind an authenticated login wall restricted exclusively to a single personal Google account (`you@gmail.com`), while keeping the local development workflow (`http://localhost:8088`) unchanged.

### Non-Goals & Constraints
- **Public repo OPSEC:** The Git repository is public. Personal email addresses, server IPs, passwords, client secrets, and cookie secrets MUST NEVER be committed.
- **No Pivotcrew GCP/IAP dependency:** Because this is a personal deployment using a `@gmail.com` identity, do not couple it to Pivotcrew's Google Cloud projects, billing, or Cloud SQL.
- **Zero unauthenticated exposure:** Anonymous HTTP requests to `/` must redirect to Google OAuth login; anonymous requests to `/api/*` must receive `401 Unauthorized`.

## Approaches Considered

1. **Approach A (Chosen): Hostinger VPS (Docker + Traefik) + `oauth2-proxy` (Google OAuth)**
   - Runs the existing `db` + `api` + `web` stack behind `oauth2-proxy` (`quay.io/oauth2-proxy/oauth2-proxy:v7.8.1`), which is the only container exposed to Traefik (`websecure` + Let's Encrypt).
   - Uses a free personal Google OAuth Web Client in Testing mode restricted via `OAUTH2_PROXY_AUTHENTICATED_EMAILS_FILE`.
   - Zero architectural rewrite: PostgreSQL, APScheduler crons, and Nginx `/api/` proxying work identically to local dev, with zero extra hosting cost.
2. **Approach B (Rejected): Google Cloud Run + Identity-Aware Proxy (IAP)**
   - Requires rewriting the stateful background scheduler + PostgreSQL setup to Cloud SQL + Cloud Scheduler and incurs business GCP billing.
3. **Approach C (Rejected): Traefik BasicAuth**
   - Simpler to configure, but lacks Google SSO and requires separate password management.

## Architecture

```text
Internet
  │
  ▼ HTTPS (Traefik: websecure + Let's Encrypt + X-Robots-Tag: noindex, nofollow)
  │
  ▼
oauth2-proxy (:4180)
  │  - Provider: Google OAuth (personal Web Client, Testing mode)
  │  - Allowlist: /etc/oauth2-proxy/allowed-emails.txt (no EMAIL_DOMAINS=*)
  │  - API routes (^/api/): 401 when unauthenticated
  │
  ▼ internal Docker network (osint_default) — no published host ports
web (nginx:alpine :80)
  ├── /       → frontend/index.html (v4.5)
  └── /api/*  → api (FastAPI :8000) → db (postgres:16-alpine)
```

## Planned Changes
- `docker-compose.prod.yml`: Production compose stack with `oauth2-proxy`, Traefik labels, `noindex`/security headers, DB healthcheck, and zero published host ports.
- `deploy/allowed-emails.txt.example`, `.env.prod.example`, `deploy/DEPLOY.md`: Templates and operator checklist (real email and `.env.prod` stay gitignored).
- `backend/main.py`: Configurable `CORS_ORIGINS` (defaulting to local `localhost:8088` / `127.0.0.1:8088`), bounded `limit` query (`1..200`) on `/api/events`, and `try/finally` DB connection cleanup.
- `nginx.conf`: Disable `server_tokens` and add `X-Robots-Tag`, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`.
- `docker-compose.yml`: Bind local dev port to `127.0.0.1:8088:80` and pass `CORS_ORIGINS`.
