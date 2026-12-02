# FastAPI-Learn

A learning workspace for building an e-commerce application on the clean full-stack FastAPI template.
The product is a learning sandbox, not a real merchant deployment or an AgenticLab experiment.

- **Product brief:** [`SHOP-PLAN.md`](SHOP-PLAN.md) — scope, architecture, business rules and learning goals.
- **Implementation backlog:** [`PBIs-shop.md`](PBIs-shop.md) — small, separately planned and gated tasks.
- **Later AI course companion:** [`AI-SUPPORT-PLAN.md`](AI-SUPPORT-PLAN.md) — gated on shop phases; not an instruction to start it early.
- **Previous curriculum:** [`PBIs.md`](PBIs.md) — the earlier recipe-domain learning curriculum; superseded for the current project.
- **Starting point:** clean `full-stack-fastapi-template` (User + Item, 5 Alembic migrations).
- **Setup instructions:** [`LOCAL-STARTUP.md`](LOCAL-STARTUP.md).

## State

| | |
|---|---|
| Baseline | clean template, no shop feature work yet |
| Database baseline | 5 template migrations; Phase 0 will verify local services and tests |
| Test database | disposable, created per run by `backend/scripts/test-isolated.sh` |
| `AgenticLab/` | V5.2.1 payload initialized; use it for the separately planned/approved shop tasks |

## First step

Read `PBIs-shop.md`, then plan **P0.1 — Establish the baseline**. Do not start catalogue work until the Phase 0 gate passes.

## Rules

- Backend tests: `bash backend/scripts/test-isolated.sh`. Never `backend/scripts/test.sh`.
- One new concept per PBI. Concepts before code.
- End each PBI with a short learning review in `notes/`.
