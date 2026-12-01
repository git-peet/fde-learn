# FastAPI-Learn

A learning workspace. Not a delivery project, not an AgenticLab experiment.

**Goal:** learn Python and database management by making real changes to a real FastAPI application.

- **Curriculum:** [`PBIs.md`](PBIs.md) — 15 PBIs across 7 modules, ordered by concept difficulty.
- **Starting point:** clean `full-stack-fastapi-template` (User + Item, 5 Alembic migrations).
- **Domain:** recipes, chosen because it needs a many-to-many relationship with values on it.
- **Setup instructions:** [`LOCAL-STARTUP.md`](LOCAL-STARTUP.md).

## State

| | |
|---|---|
| Baseline | clean template, no feature work yet |
| Application database | empty template schema (5 migrations) |
| Test database | disposable, created per run by `backend/scripts/test-isolated.sh` |
| `AgenticLab/` | V5.2.0 payload copied in, **not initialized**; inert unless you invoke a command |

## First step

Read `PBIs.md`, PBI 1. It is read-only: run the app, call it, then open `psql` and look at the tables.

## Rules

- Backend tests: `bash backend/scripts/test-isolated.sh`. Never `backend/scripts/test.sh`.
- One new concept per PBI. Concepts before code.
- End each PBI with a short learning review in `notes/`.
