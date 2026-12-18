# Action Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade OSINT Command Center v4.5 with PostgreSQL-backed operational state, per-gap Drive/GDELT/RSS scans, evidence promotion, editable watchlist, and Telegram actions.

**Architecture:** `backend/actions.py` encapsulates gap seeding, Drive FTS + GDELT + RSS gap scanning, finding deduplication, and sanitized Telegram delivery. `backend/main.py` exposes REST endpoints protected by `GAP_SCAN_LOCK` and runs an hourly open-gap scan cron. `frontend/index.html` syncs Tabs 1–6 with PostgreSQL while keeping offline fallback.

**Tech Stack:** FastAPI, PostgreSQL 16 (GIN FTS), APScheduler, httpx, feedparser, Pytest, Vanilla JS + Tailwind.

**Spec:** `docs/superpowers/specs/2026-12-18-action-engine-design.md`

---

- [ ] **Task 1:** Add `app_settings`, `intelligence_gaps`, `gap_findings`, and `evidence_vault` tables to `init.sql` and isolated `startup_event` blocks in `backend/main.py`.
- [ ] **Task 2:** Implement `backend/actions.py` (seeders, Telegram helper, Drive/GDELT/RSS gap scanner, briefing builder) and update `backend/Dockerfile`.
- [ ] **Task 3:** Add action-engine endpoints, `GAP_SCAN_LOCK`, and `cron_scan_open_gaps` to `backend/main.py`.
- [ ] **Task 4:** Wire `frontend/index.html` Tabs 1, 3, 4, 5, 6 to PostgreSQL state, per-gap scans, finding actions, vessel CRUD, and Telegram briefing.
- [ ] **Task 5:** Expand `backend/test_main.py`, run `pytest`, rebuild local stack, verify live Postgres & headless UI, open PR, review, merge, and deploy to VPS.
