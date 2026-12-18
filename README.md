# OSINT Command Center v4.5 — Nederlandse CrimeDesk

**NL:** Zelf-gehoste OSINT-dashboard (FastAPI + PostgreSQL + Nginx). De frontend is de v4.5-standaard uit de Gemini Canvas-app
(https://share.gemini.google/VicShUlxaetS), pinned in `docs/upstream/v4.5-canvas.html`.

**EN:** Self-hosted OSINT dashboard. The frontend follows the v4.5 Gemini Canvas app (pinned copy in `docs/upstream/`).

## Self-hosted additions
- **Laag 0** — frontend reads server-collected events from `/api/events` and checks `/api/health` in network diagnostics.
- **GDELT cron** — backend polls GDELT 2.0 every 30 min (same query as the v4.5 Laag 2); RSS queries extended with Tema Port, Duazon and Adebayor topics.
- Shared `classify()` severity rule (ORANJE keywords incl. tema, duazon, aanhouding).
- **€2M Tiproute** — het overzicht bundelt kritieke gaten, nieuwe treffers en bewijs in een kopieerbare briefing met drie concrete vervolgroutes. Prioriteit is een onderzoeksvolgorde, geen uitbetalingskans.
- **Verbeterd ROOD-tipformulier** — live kernzin en volledige politiebriefing, aparte velden voor feitelijke waarneming en onzekerheden, volledigheidscontrole en toetsenbordvriendelijke modals. Tipgegevens worden niet automatisch opgeslagen of verzonden.

## Run
```
cp .env.example .env   # set POSTGRES_PASSWORD
docker compose up -d --build
# open http://localhost:8088
```

The optional Gemini API key (Laag 1) is entered in the UI and stored only in the browser's localStorage.

## Production deployment (`osint.pivotcrew.io`)
See [deploy/DEPLOY.md](deploy/DEPLOY.md) for running behind Traefik + `oauth2-proxy` (`docker-compose.prod.yml`, `.env.prod.example`, `deploy/allowed-emails.txt.example`).

