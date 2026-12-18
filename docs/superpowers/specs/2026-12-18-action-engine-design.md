# Action Engine Design — Operational OSINT Actions (PostgreSQL + Targeted Scans + Telegram)

**Date:** 2026-12-18  
**Approved Approach:** Option A — Operational Action Engine on VPS

## Goals
1. **Shared PostgreSQL state across devices:** Persist `stoplicht`, the 10 intelligence gaps (status, notes, custom `scan_queries`), `gap_findings`, `evidence_vault` (SHA-256 + Admiralty), `check_runs` logbook, and editable `watchlist_vessels`.
2. **Per-gap targeted scans:** Trigger server-side searches (`POST /api/gaps/{id}/scan`, `POST /api/gaps/scan-all`, plus hourly `cron_scan_open_gaps`) across indexed Drive FTS documents (`dossier_documents`), GDELT 2.0, and Google News RSS.
3. **One-click follow-up actions:** Promote findings to `evidence_vault`, dismiss irrelevant findings, open Drive full-text documents in `#modal-doc-reader`, and send structured Telegram briefings/alerts.
4. **Server-side OSINT check:** Connect "Draai OSINT-Check" directly to `POST /api/run-check` (RSS + GDELT + OpenSky + Drive sync) in addition to browser checks.

## OPSEC & Security
- Public repository: zero secrets, tokens, emails, folder IDs, or private Drive text committed.
- `send_telegram_message` never embeds `TELEGRAM_BOT_TOKEN` in exceptions or logs.
- All endpoints sit behind `oauth2-proxy` (`^/api/` returns `401` anonymously).
