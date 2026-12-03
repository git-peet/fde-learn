# FastAPI-Learn — a learning shop

A small e-commerce application built on the clean full-stack FastAPI template: catalogue, cart, coupons,
checkout with a mock payment provider, orders, refunds, purchase-verified reviews, admin screens, and a
labelled demo dataset.

This README is for a stranger who has just cloned the repository. It documents how to run the app, how to
run the checks, and — deliberately — what is not real or not finished.

## What this is — and what it is not

It is a learning sandbox: one developer working through a backlog (`PBIs-shop.md`), recording decisions in
`notes/` and progress in `PROGRESS.md`.

It is **not**:

- a real merchant or a deployable storefront;
- a real payment integration — payments go through a **mock provider** whose "4242" card always succeeds and
  whose "0002" card fails at confirmation, and which calls our own webhook back to settle the order;
- customer validation — the **reviews are simulated** for demo purposes, not real customers describing a
  real product;
- production-ready: no PCI scope, no fraud checks, no tax engine, no shipping integration.

There is no real money, no real customer, and no real seller.

## Prerequisites

| Tool | Version used | Why |
|---|---|---|
| Docker + Docker Compose | current | PostgreSQL 18 and Mailpit (mail catcher) |
| [uv](https://docs.astral.sh/uv/) | current | Python environment and dependency lock (`backend/uv.lock`) |
| Python | 3.14 (`.python-version`) | backend runtime |
| [bun](https://bun.sh/) | 1.3.12 | frontend workspace (`bun.lock` at the repository root) |
| Chromium | installed by Playwright | browser suite only |

## One-time setup

```bash
cp .env.example .env            # placeholders only; never commit .env
docker compose up -d db mailpit # PostgreSQL on :5432, Mailpit UI on :8025
cd backend && uv sync && cd ..
bun install                     # installs the frontend workspace
cd backend
uv run alembic upgrade head     # create the schema
uv run python app/initial_data.py  # create the first superuser from .env
uv run python scripts/seed.py   # catalogue and coupons, idempotent
```

`seed.py` is additive: running it twice creates nothing the second time, and it refuses to run unless the
database name contains `test`.

## Run it locally

```bash
# terminal 1 — API on http://localhost:8000 (docs at /docs)
cd backend && uv run fastapi dev app/main.py

# terminal 2 — frontend on http://localhost:5173
bun run dev
```

The API needs `DATABASE_URL` (from `.env`) and, for e-mail flows such as password reset, Mailpit on
`localhost:1025`. The frontend reads `VITE_API_URL`; copy `frontend/.env.example` to `frontend/.env` if you
need a different API address.

## The two runners (and the scripts you must never run)

Both runners create their **own disposable database**, migrate it, run, and drop it. Neither one touches the
application database or deletes a Docker volume.

```bash
bash backend/scripts/test-isolated.sh              # backend suite, disposable DB
bash backend/scripts/test-isolated.sh --migration-check
bash scripts/e2e-disposable.sh                     # browser suite, disposable stack
bash scripts/e2e-disposable.sh tests/cart.spec.ts  # one spec
```

`test-isolated.sh` derives `app_test_<pid>_<random>` from `DATABASE_URL`, refuses the configured database,
`app`, and any name without a `test` marker, and drops the database on every exit path.

`e2e-disposable.sh` uses `app_e2e_test_p16`, starts the API on **:8100**, builds the frontend once and serves
the built app with `vite preview` on **:5273**, then runs Playwright and drops the database. It refuses any
database without a `test` marker or equal to the configured one.

**Never run these.** They exist from the template, they target the application database, and one of them
deletes the database volume:

- `backend/scripts/test.sh` — pytest against the configured database, with `set -x`;
- `backend/scripts/tests-start.sh` — wrapper for the above;
- `scripts/test-local.sh` — runs `docker compose down -v`, which deletes `app-db-data`.

Each of those scripts now prints the same warning at the top. Treat `docker compose stop db mailpit` (not
`down -v`) as the way to stop services.

## Seeded accounts, cards and coupon codes

| What | Value |
|---|---|
| Superuser | `admin@example.com` / the `FIRST_SUPERUSER_PASSWORD` in your `.env` (`changethis` in `.env.example`) |
| Demo customer | `demo@example.com` / `DemoPassword123!` (created only by `scripts/seed_demo.py`) |
| Card that succeeds | `4242 4242 4242 4242` |
| Card that fails at confirmation | `4000 0000 0000 0002` |
| Coupons | `E2E10` (10 %) and `WELCOME10` (10 %, limited uses), both seeded by `seed.py` |

The backend also refuses checkout without a delivery address, stock, and an active cart, and rejects cards
that do not look like card numbers — the mock validates the shape, not a real issuer.

## The demo dataset is labelled

`cd backend && uv run python scripts/seed_demo.py` builds an opt-in demo set **through the real services**
(checkout, signed webhook settlement, fulfilment, review, refund saga, customer cancellation) for
`demo@example.com`:

- one delivered order with two reviews;
- one refunded order (requested and approved);
- one order the customer cancelled.

Labels you will actually see: review bodies start with `[demo]`, and the product page renders a **Demo review**
badge for them. The demo customer's public author name is `Demo` (the API shows the first name of the account).

Orders created by the demo seed also carry a **Demo data** badge, on the list row and in the order's details card. The timeline itself renders event types only, so the label lives on the order, not on each timeline entry.

`uv run python scripts/seed_demo.py --reset` is the only destructive path in the project. It restocks what the
demo consumed by writing compensating stock movements, deletes only demo rows (by entity identity, never by
actor), leaves catalogue products and hand-made rows alone, and refuses any database that is not disposable
or explicitly named `app_demo`.

## Architecture at a glance

```
frontend (React 19 + TanStack Router, generated typed client)
        │  HTTP/JSON, bearer token
backend (FastAPI, SQLModel, Alembic)
        │  one transaction per command
PostgreSQL 18  ←  outbox events + audit log (append-only)
        │
mock payment provider ──signed webhook──► /api/v1/webhooks/payments
```

Details, including why the outbox sequence is an ordering aid rather than a cursor, are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Current test baseline (asserted by CI)

These numbers are **checked mechanically**: `scripts/baseline.json` is the source of truth, and CI runs
`scripts/check-baseline.py` against the real results, including this README. Last true: **2026-12-04**.

| Suite | Command | Result |
|---|---|---|
| Backend | `bash backend/scripts/test-isolated.sh` | **529 backend tests** pass, 0 failed |
| Browser | `bash scripts/e2e-disposable.sh --workers=8 --retries=0` | **127 passed, 4 failed** |

The four failures are pre-existing and accepted, at `admin.spec.ts:21`, `admin.spec.ts:45`,
`admin.spec.ts:69` and `admin.spec.ts:99` (admin user creation, superuser creation, edit, delete). The cause is
**not verified**: `PROGRESS.md` records a working interpretation — a mutation promise that never settles in the
dev-mode cross-origin setup — and no shop PBI has investigated it. They are the comparison point: a new failure,
or one of these four disappearing, is a signal, not noise.

The checker is set-based, not count-based. It compares the exact set of test files and counts per file, the
exact set of failing tests by file/line/title, and the report totals against what the report contains. So a
skipped file, a load error, a missing report, a new failure, a flaky test, or an accepted failure that starts
passing all fail the gate.

## Known limitations

Recorded as found, not hidden. The notes have the details; this is the index:

- no admin review-moderation **screen** (the API exists);
- the refund form stays clickable while a request is in flight;
- development e-mail logs verification tokens instead of only sending them;
- the committed OpenAPI document and client can lag the API until the next deliberate regeneration;
- the product rating aggregate is computed at read time (a scaling limit, fine at this size);
- order timelines only cover orders created after the outbox landed;
- the demo label is not visible on order pages (event types only);
- the browser suite depends on the seeded coupons, so it must run after `seed.py` (the runner does this);
- CI gates backend coverage at 90% (currently 96%); it does not deploy anything or scan dependencies, and the
  first workflow run is the only proof
  the YAML works.

## What I would improve

- Make the four accepted admin failures a real fix or a retry-proof test, so the baseline shrinks to zero.
- Replace the read-time rating aggregate with a maintained counter once write volume matters.
- Add a review-moderation screen and an order-page demo marker instead of a body prefix.
- Split the CI browser job by spec file to keep feedback under a minute.
- Add a real provider sandbox behind the same protocol, keeping the webhook as the only settlement path.

## Repository map and further reading

- `PBIs-shop.md` — the backlog this was built from; `SHOP-PLAN.md` — product and architecture plan.
- `PROGRESS.md` — per-PBI outcomes, including every failure accepted along the way.
- `notes/` — the learning review per PBI, with the traps worth remembering.
- `docs/ARCHITECTURE.md` — request/data path and module responsibilities.
- `CODE-HEALTH.md` — the frontend conventions and the sequencing lesson from P4.12.
- `LOCAL-STARTUP.md` — the older, longer local setup notes.
- `.github/workflows/shop-ci.yml` — the CI that asserts the numbers above.

The template's own `test-backend.yml`, `playwright.yml` and `test-docker-compose.yml` workflows were
**removed**: all three ran `docker compose down -v` (and two targeted a `master` branch), which contradicts the
isolation rules above. If you are looking for them, they are gone on purpose; `shop-ci.yml` replaces them.
Other template housekeeping workflows remain and are not used by this project.

## License

MIT, as inherited from the template. See [`LICENSE`](LICENSE).
