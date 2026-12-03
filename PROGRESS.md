# Progress — Shop on the FastAPI Template

**Workspace:** `/home/peet/Projects/FastAPI-Learn`
**Purpose:** learning record for the shop work. Phase gates are recorded here; per-PBI learning reviews go in `notes/`.
**Last updated:** 2026-12-02
**Baseline commit when this record was written:** `a8a689a` (`docs: record AI support assistant course plan`), clean working tree before Phase 0 changes.

Status vocabulary: **verified** (a command produced this), **observed** (seen in output but not the goal of the check), **assumed** (not yet verified), **blocked**.

## Phase 0 — baseline

### P0.1 Baseline environment (verified)

Toolchain actually used for this baseline:

| Tool | Version | Pinned by |
|---|---|---|
| Python | 3.14.8 | `.python-version` (`3.14`), `backend/pyproject.toml` (`>=3.14,<4.0`) |
| uv | 0.13.7 | mise; workspace root `pyproject.toml` + `uv.lock` |
| pytest | 9.1.1 | `backend/pyproject.toml` dev group |
| FastAPI | 0.141.1 | `backend/pyproject.toml` |
| SQLModel | 0.0.47 | `backend/pyproject.toml` (`>=0.0.46`) |
| SQLAlchemy | 2.0.51 | transitive via SQLModel |
| Alembic | 1.20.0 | `backend/pyproject.toml` |
| psycopg | 3.3.6 | `backend/pyproject.toml` |
| Pydantic | 2.13.5 | `backend/pyproject.toml` |
| Node | v26.13.0 | mise |
| bun | 1.4.4 | mise; `package.json` workspaces (`frontend`, `packages/*`) |
| React / React DOM | 19.3.0 | `frontend/package.json` |
| Vite | 8.3.1 | `frontend/package.json` |
| TanStack Router / Query | 1.170.39 / 5.104.0 | `frontend/package.json` |
| Tailwind CSS | 4.3.3 | `frontend/package.json` |
| TypeScript | 6.0.3 | `frontend/package.json` |
| Biome | 2.5.14 | `frontend/package.json` (lint/format; there is no ESLint) |
| Playwright | 1.63.0 | `frontend/package.json` (cached browsers: chromium revision 1243) |
| `@hey-api/openapi-ts` | 0.97.3 | generated client in `frontend/src/client` |
| Docker | 29.9.2 | host |
| Docker Compose | 5.6.1 | `compose.yml`, `compose.override.yml` |
| psql client | 18.6 | host |
| PostgreSQL (container) | `postgres:18` | `compose.yml` |
| Mailpit (container) | `axllent/mailpit` | `compose.override.yml` |

Dependencies were installed for this baseline with `uv sync` in `backend/` and `bun install` in `frontend/`. `uv.lock` and `bun.lock` were unchanged by both (verified with `git status --porcelain`).

### Baseline results

| Check | Command | Result |
|---|---|---|
| Backend test suite | `bash backend/scripts/test-isolated.sh` | **58 passed**, 0 failed, 55 warnings, 8.58 s. Disposable database `app_test_<pid>_<random>` created, migrated, tested, dropped. |
| Backend guards | same script with a 60-character database name / an unreachable port | Refusal path exits `2` with the reason; unreachable PostgreSQL exits `1` with `start it with: docker compose up -d db mailpit`. No connection string printed. |
| Browser suite | `cd frontend && PLAYWRIGHT_BASE_URL=http://localhost:5273 VITE_API_URL=http://localhost:8100 MAILPIT_HOST=http://localhost:8025 bun run test` | **58 passed, 4 failed** of 62 (15.7 s, 8 workers): `tests/admin.spec.ts` lines 21, 45, 69, 99. |
| Services | `docker compose up -d db mailpit` … `docker compose stop db mailpit` | Both healthy; stopped afterwards; volume kept. |
| Lab application database | `docker compose up -d db mailpit` created volume `fastapi-learn_app-db-data` | The `app` database held **0 tables** before and after this phase. It was never migrated, seeded or written to. |

Backend warnings are pre-existing and recorded, not fixed: `SECRET_KEY`, `DATABASE_URL` password and `FIRST_SUPERUSER_PASSWORD` are still the documented `changethis` placeholders (the settings module warns in development mode), the JWT HMAC key is 10 bytes, and `backend/app/frontend` does not exist yet (no built frontend).

#### The four browser failures (recorded, not fixed)

All four are admin toast/latency assertions after a successful user mutation (`Create a new user successfully`, `Create a superuser`, `Edit a user successfully`, `Delete a user successfully`):

```
Error: expect(locator).toBeVisible() failed
Locator: getByText('User created successfully')
Expected: visible / Error: element(s) not found / Timeout: 5000ms
```

Evidence gathered:

- The backend access log for the run shows `POST /api/v1/users/ 200 OK`: the API call succeeds.
- Playwright's failure snapshot shows the `Add User` dialog still open with the submitted values and `Save` disabled (`mutation.isPending`), and the sonner notifications region empty. `frontend/src/components/Admin/AddUser.tsx` only closes the dialog and shows the toast in `onSuccess`.
- Reproduced with `--workers=1` and a trace, so it is not worker parallelism.
- Not investigated further: Phase 0 records the pre-change state and must not silently fix template behaviour.

Working interpretation (assumed, not verified): the mutation promise never settles in the browser in this dev-mode, cross-origin setup (`:5273` → `:8100`), unlike the template's supported same-origin Compose path where the built frontend is served by FastAPI.

**Accepted as the pre-change baseline (decided 2026-12-02):** these four `admin.spec.ts` tests (lines 21, 45, 69, 99) are **known-failing** and are **not to be fixed in Phase 1**. They are the comparison point for later work: any additional browser failure, or any change in these four, is a new signal. Revisit only if a shop PBI touches the admin user-management screens.

#### Execution notes

- The disposable e2e database needed `uv run alembic upgrade head` **before** `uv run python app/initial_data.py`; seeding a fresh database first fails with `relation "user" does not exist`. Recorded because it looks like a code defect but is only an ordering mistake.
- Playwright was run against a dev-mode Vite server on `:5273` and a backend on `:8100`, because `PLAYWRIGHT_BASE_URL` suppresses Playwright's own `webServer` and the template's Compose `playwright` service targets the application database.
- No HTML Playwright report was produced: the runs used `--reporter=list`. Failure artifacts are in `frontend/test-results/`.

### P0.2 Template differences from the plan's assumptions

- Stack is **newer than the PBI prose**: Vite 8, TypeScript 6, React 19.3, Tailwind 4, TanStack Router 1.170, FastAPI 0.141.1, SQLModel 0.0.47.
- **Biome replaces ESLint** for the frontend; `bun run lint` runs `biome check --write --unsafe`.
- **No Vitest.** The only frontend test runner is Playwright, so `SHOP-PLAN.md`'s "Vitest if present; otherwise skip" resolves to skip.
- **Python 3.14** is required by `backend/pyproject.toml`, not merely present.
- **uv workspaces** (root `pyproject.toml` member `backend`) and **bun workspaces** (`frontend`, `packages/*`) mean `.venv/` and `node_modules/` live at the repository root, not inside `backend/` or `frontend/`.
- Typing is split between **mypy (strict)** and **`ty`**; the template ships both.
- `Item` and `User` are the only models; **five** Alembic revisions exist (`e2412789c190` … `fe56fa70289e`).
- The template serves a built frontend from `backend/app/frontend` via `app.frontend("/", directory=...)`; that directory is absent in a source checkout.
- Mailpit is not in `compose.yml`; it lives in `compose.override.yml`, so it exists only when the override file is used.
- `docs/` did not exist before this phase; `notes/README.md` describes the per-PBI learning-review format.
- `README.md` already stated the test database is "created per run by `backend/scripts/test-isolated.sh`" while that file did not exist. It now does, and the statement is true.

### P0.3 `.env.example` review (no files edited)

`backend/app/core/config.py` loads `../.env` with pydantic-settings (`extra="ignore"`), so a process environment variable takes precedence over the file value.

Documented in `.env.example`: `PROJECT_NAME`, `SECRET_KEY`, `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD`, `DATABASE_URL`, `STACK_NAME`, `DOMAIN`, `POSTGRES_PASSWORD`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAILS_FROM_EMAIL`, `SENTRY_DSN`, `VITE_API_URL`.

Accepted by the code but **not documented in the template**:

- `FASTAPI_ENV` — required to run locally with the `changethis` placeholders (otherwise `_enforce_non_default_secrets` raises) and to mount `backend/app/api/routes/private.py`. `compose.override.yml` sets it; a host-run backend must set it explicitly.
- `ACCESS_TOKEN_EXPIRE_MINUTES`, `FRONTEND_HOST` (CORS allow-list, default `http://localhost:5173`), `EMAILS_FROM_NAME`, `EMAIL_RESET_TOKEN_EXPIRE_HOURS`, `EMAIL_TEST_USER`, `SMTP_TLS`, `SMTP_SSL`, `API_V1_STR`.

Other observations:

- `frontend/.env.example` is **byte-identical** to the root `.env.example`; it is not a frontend-only template. The frontend reads only `VITE_API_URL` (`frontend/src/main.tsx`).
- The local `.env` still uses the documented `changethis` placeholders. That is acceptable only for this local lab and must never be reused for a deployment or published.
- `SMTP_TLS` defaults to `True` in code, but Mailpit does not offer STARTTLS; the Compose backend sets `SMTP_TLS=false`. A host-run backend must do the same.

### P0.4 Product context (hypothetical)

**This is a simulation, not customer discovery or validation.** No real merchant, customer or feedback exists; any "feedback" in this project is invented for learning.

- **Imagined seller:** *Kade Koffie*, a small Amsterdam coffee roaster selling beans and home brewing equipment. Someone roasts, packs and ships by hand, and answers support mail personally.
- **Imagined customer:** *Sanne*, a home barista who buys beans every few weeks and occasionally a piece of equipment. She shops on her phone, expects to see stock and delivery information, and wants a refund to be simple if an order arrives damaged.
- **First important workflow:** browse the catalogue → open a product → add it to the cart → check out with the mock payment provider → see an order confirmation → (admin) ship the order → (customer) request a refund, which an admin approves or rejects with a recorded reason.
- **What "useful" means:** a stranger can complete that purchase end to end from a clean clone with one command plus a seed command, and an admin can reverse the money movement while every state change is visible in an audit trail. Useful is measured against that workflow, not against simulated enthusiasm.

### Phase 0 gate status

- Backend baseline: **green** (58 passed) through the isolated runner.
- Browser baseline: **accepted baseline** — 58 passed, 4 known-failing `admin.spec.ts` tests recorded above and accepted on 2026-12-02 as the pre-change state. They are not fixed in Phase 0 or Phase 1.
- Structure/architecture notes: written in `docs/ARCHITECTURE.md`.
- Decision taken: the four failures are recorded and adapted to, not investigated further. Phase 0 does not fix template behaviour.

## Phase 1 — Catalogue

### P1.1 Category and Product tables (migration `b7d41c9f2a3e`)

- **Models:** new `backend/app/catalog/models.py` with `CategoryBase`/`Category` and `ProductBase`/`Product`. `backend/app/models.py` is untouched; `backend/app/alembic/env.py` gained one import so Alembic sees the module's metadata.
- **Migration:** `backend/app/alembic/versions/b7d41c9f2a3e_add_category_and_product.py`, `down_revision = "fe56fa70289e"`, written by hand (autogenerate would connect to the app database). Creates `category` and `product` with UUID primary keys (generated in Python), unique slug indexes (`ix_*_slug`), bounded `VARCHAR` names/slugs, unbounded `TEXT` description, FK `product.category_id → category.id` and self-FK `category.parent_id → category.id`, both `ON DELETE RESTRICT`, CHECK constraints `ck_product_price_cents_non_negative`, `ck_product_stock_qty_non_negative`, `ck_product_currency_eur`, and non-null `created_at`/`updated_at` with `now()` server defaults.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **72 passed** (58 template + 14 new) in 8.6 s; `bash backend/scripts/test-isolated.sh --migration-check` → `alembic check` reported *No new upgrade operations detected*, then `downgrade b7d41c9f2a3e → fe56fa70289e` and `upgrade` back both succeeded, tests still 72 passed; `uv run bash scripts/lint.sh` → mypy, `ty check` and ruff clean (21 files).
- **Learning observation:** SQLModel **table** models do not enforce `Field(ge=...)`, `min_length` or `max_length` when an object is constructed; only non-table schema classes validate. Until P1.2 adds API schemas, the database CHECK/UNIQUE/FK constraints are the only guard, so the tests assert them — including raw SQL inserts that bypass the model.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core backend/app/api` exits 0); the four known-failing `admin.spec.ts` tests stayed as accepted and no browser run was needed for this PBI; no dependency, seed, UI or API changes.
- **Not done yet:** catalogue read endpoints and schemas (P1.2), admin CRUD (P1.3), stock movements (P1.4), seed data (P1.5).

### P1.2 Public catalogue read endpoints

- **Endpoints (all public, no token):** `GET /api/v1/categories` (all categories ordered by name, total count); `GET /api/v1/products` (`category` slug, `min_price_cents`, `max_price_cents`, tri-state `in_stock`, `q` text search, `sort`, `skip`, `limit`); `GET /api/v1/products/{slug}`.
- **Defaults and bounds:** `skip` ≥ 0 (default 0), `limit` 1–100 (default 20), prices ≥ 0, `min_price_cents > max_price_cents` → 422, `sort` ∈ {`newest` (default), `price_asc`, `price_desc`, `name_asc`} with an `id` tie-break for determinism, unknown `sort` → 422.
- **Public rules enforced:** only `is_active` products are listed, and an inactive product returns **404** by slug exactly like a missing one; the response schemas (`backend/app/catalog/schemas.py`) expose no `is_active` or `updated_at`, and a test asserts the exact key set so nothing leaks.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **104 passed** (58 template + 14 P1.1 + 32 P1.2) in 9.0 s; `cd backend && uv run bash scripts/lint.sh` → mypy (23 files), `ty check` and ruff clean.
- **No schema change:** P1.1's columns cover every filter, sort and field, so there is no migration in this PBI. Text search is `ILIKE '%term%'` (metacharacters escaped, so `%`/`_` match literally) and cannot use the existing btree indexes — a sequential scan over a 30-product catalogue, with the trigram index left as the documented stretch.
- **Client regeneration deferred (explicit deviation from operating rule 6):** the OpenAPI surface changed but `scripts/generate-client.sh` was **not** run, because nothing consumes these endpoints until the storefront lands and regenerating now would add an unused diff plus a `bun run lint` pass over generated files. **P1.6 is the single point where `frontend/src/client` is regenerated for the P1.2–P1.4 API changes**; until then `frontend/openapi.json` and the client are stale by design.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0); the only template edit is two wiring lines in `backend/app/api/main.py`; the four known-failing `admin.spec.ts` tests stay as accepted.
- **Not done yet:** admin CRUD (P1.3), stock movements (P1.4), seed data (P1.5), storefront UI and the client regeneration above (P1.6).

### P1.3 Superuser-only admin catalogue CRUD

- **Endpoints (all methods require an active superuser via a router-level dependency):** `POST`/`PUT`/`DELETE /api/v1/admin/categories` and `POST`/`PUT`/`DELETE /api/v1/admin/products`.
- **Status contract:** 201 on create; 200 on update and delete (delete returns `{"message": …}`); 409 for a taken slug or a delete blocked by `ON DELETE RESTRICT`; 400 for an unknown category reference, an explicit null `category_id`, or a one-nesting-level violation; 404 for a missing resource; 403 for a non-superuser; 401 anonymous; 422 for schema violations.
- **Validation lives in non-table schemas** (`CategoryCreate`/`CategoryUpdate`, `ProductCreate`/`ProductUpdate`): name lengths, slug pattern `^[a-z0-9]+(?:-[a-z0-9]+)*$`, `price_cents`/`stock_qty` ≥ 0, `currency` must be `EUR`, `image_url` ≤ 500 chars. Null is rejected for `category_id` on update, because a product always belongs to a category.
- **One nesting level is enforced in the handlers:** unknown parent, a parent that already has a parent, self-parent, and giving a parent to a category that has children all return 400.
- **Refusals destroy nothing:** deleting a category that still has products or child categories returns 409 with a count/message; the test asserts the category and its products are still there afterwards.
- **`updated_at` is set by the handlers** (no database trigger); `IntegrityError` is always rolled back and mapped to 409, so a constraint never surfaces as 500.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **145 passed** (58 template + 14 P1.1 + 32 P1.2 + 41 P1.3); `cd backend && uv run bash scripts/lint.sh` → mypy (24 files), `ty check` and ruff clean.
- **No schema change** and **no migration**: the P1.1 columns, unique slug indexes and `RESTRICT` foreign keys already support every write. No dependency change.
- **Client regeneration still deferred** to P1.6 (prior decision): `frontend/src/client` remains stale for P1.2–P1.4.
- **Known gaps recorded:** there is no admin **read/list** endpoint, so P1.6's admin product table will need `GET /admin/products` or an `include_inactive` parameter; and an initial `stock_qty` on create writes no `StockMovement`, because that table arrives in P1.4.
- **Not done yet:** seed data (P1.5), admin UI and client regeneration (P1.6).

### P1.4 Stock adjustments with an append-only ledger

- **Model and migration:** new `StockMovement` table (`stock_movement`) via migration `c4e5d6f7a8b9` (`down_revision b7d41c9f2a3e`). Columns: `id`, `product_id` (FK → `product.id` `ON DELETE RESTRICT`), `delta` (CHECK `<> 0`), `reason VARCHAR(32)`, nullable `order_id`, `created_at` timestamptz. **No `updated_at`** and no update/delete routes: append-only by construction.
- **Endpoint:** `POST /api/v1/admin/products/{product_id}/stock` (superuser only, 201) with `{"delta": ±N, "reason": "manual_adjustment"}`. Negative deltas are allowed; `delta == 0` is a 422; `|delta| > 1_000_000` is a 422; an unknown reason is a 422.
- **Atomicity:** one statement — `UPDATE product SET stock_qty = stock_qty + delta, updated_at = now() WHERE id = :id AND stock_qty + delta >= 0 RETURNING stock_qty` — then the `stock_movement` insert in the same transaction. No row returned means the result would be negative: **409**, nothing written. The new quantity comes from `RETURNING`, so there is no read-modify-write window even for concurrent requests.
- **Delete interaction:** because of the `RESTRICT` foreign key, a product with movement history can no longer be hard-deleted; the P1.3 handler already returns 409 for that and the product survives.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **163 passed** (58 template + 14 P1.1 + 32 P1.2 + 41 P1.3 + 18 P1.4); `bash backend/scripts/test-isolated.sh --migration-check` → *No new upgrade operations detected*, `downgrade c4e5d6f7a8b9 → b7d41c9f2a3e` and `upgrade` back both succeeded, 163 passed again; `cd backend && uv run bash scripts/lint.sh` → mypy (24 files), `ty check` and ruff clean.
- **Known gaps recorded:** an initial `stock_qty` set in P1.3 still writes no opening movement; `order_id` has no foreign key until an `Order` table exists (P2/P3) and the endpoint does not accept it; there is no ledger read endpoint; `reason` has no database CHECK, so the API enum is the gate until later phases add reasons.
- **Not done yet:** admin UI and client regeneration (P1.6).

### P1.5 Deterministic catalogue seed

- **Script:** new `backend/scripts/seed.py` with **no new dependency**. Faker is neither declared nor installed, so content is built from per-product hand-authored fact sets plus a seeded choice of extra sentences (`random.Random(20260101)` per product slug). Run it from `backend/` with `uv run python scripts/seed.py`.
- **Payload:** 6 categories and 30 products (8 beans, 4 espresso, 6 brewers, 5 grinders, 4 filters, 3 accessories), all active; prices 500–40 000 cents with both extremes present; stock 0–100 with exactly three zeros and one 100; all 30 descriptions distinct, 80–200 words, with three deliberately incomplete specifications.
- **Idempotency:** rows are matched by slug — missing ones are inserted, existing ones are skipped and never updated, so a re-run reports `created=0` and leaves admin edits intact. Changing a slug in the seed would create a second row rather than rename.
- **Ledger:** each newly created product with `stock_qty > 0` gets one `stock_movement` with `reason="opening_stock"` and `delta = stock_qty` in the same transaction, closing P1.4's initial-stock gap. Zero-stock products get none (`delta <> 0` is a CHECK). `opening_stock` is outside the API `StockReason` enum, which is fine because the column is a plain string.
- **Safety:** `main()` refuses to run unless the connected database name contains `_test_`, so the `app` database cannot be seeded. There is no `--seed` runner flag; the seed is validated inside the pytest suite instead, which keeps the P1.2 count assertions on an empty catalogue.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **175 passed** (163 + 12 seed tests, including a subprocess CLI run and a second idempotent run); `cd backend && uv run ruff check scripts && uv run ruff format --check scripts` → clean (the project's ruff rules ban `print`, so the two CLI outputs carry a scoped `# noqa: T201`); `cd backend && uv run bash scripts/lint.sh` → mypy (24 files), `ty check` and ruff clean; `git diff --exit-code -- backend/app` → no application change.
- **No migration** (the existing tables carry every seeded field) and **no client regeneration** (P1.6).
- **Known gaps:** the `_test_` guard means P1.6/P5.3 need an approved relaxation (an explicit opt-in) before seeding a development database; the seed creates no users, orders, reviews, coupons or images; the prose is generated from fact sets rather than bespoke copy.
- **Not done yet:** admin UI and client regeneration (P1.6).

### P1.6 Storefront, admin product table, and the client regeneration

- **Client regeneration (closes the P1.2–P1.4 deferral):** `scripts/generate-client.sh` was **not** run as-is; its three documented steps were run instead (dump the OpenAPI document with `FASTAPI_ENV=development`, move it to `frontend/`, `bun run generate-client`), because the script ends with `bun run lint`, which rewrites unrelated files. The generated client lives in `frontend/src/client/**` and the generated route tree in `frontend/src/routeTree.gen.ts` (the plan said `frontend/src/routes/routeTree.gen.ts`; the real path is one directory up). Nothing under either path was hand-edited.
- **Scope growth beyond P1.3 (recorded deliberately):** `GET /api/v1/admin/products` was added in P1.3's router — superuser-only, `skip`/`limit`/`is_active`, ordered by name, returning `ProductsAdmin {data, count}`. P1.3 deliberately shipped create/update/delete with **no admin read route**, and the admin table cannot manage inactive products through the public list, so this PBI adds exactly that one read endpoint. It is a conscious extension of P1.3's scope, not a correction of it.
- **Navigation contract changed (recorded deliberately):** `/` is now the public storefront. The dashboard moved to `/dashboard`, the sidebar links to it, and the superuser-only `/admin/products` page sits beside `/admin`. This **replaces the template's dashboard-at-root navigation contract**: after login you land on the shop, not on the dashboard, and the sidebar is only present on authenticated pages. The post-login redirect still targets `/`, so URL expectations elsewhere stay valid.
- **Template tests encoded the old UX:** `frontend/tests/utils/user.ts` (`logInUser`) and `frontend/tests/login.spec.ts` asserted the dashboard greeting at `/`. Those four assertions now assert the storefront heading, and the two logout tests navigate to `/dashboard` before using the account menu. The assertions changed because D2 intentionally replaced that UX; the product behaviour did not change to satisfy the tests.
- **Storefront routes** (all public, under a pathless `_storefront` layout): `/` (hero, category links, featured products), `/products` (category, price, in-stock, literal text search, sort, pagination — all encoded in URL search params, page size 12), `/products/$slug` (price, stock badge, description; unknown or inactive slug shows a not-found state). Loading skeletons, empty states and error alerts with retry on every data screen; controls labelled; 1/2/3-column layout verified at 390 px.
- **Admin UI:** `/admin/products` (guarded by the same superuser check as `/admin`) lists active and inactive products with name, slug, price, stock and status, and offers **Add Product** and **Adjust stock** dialogs; no edit/delete UI in this PBI. To make the child route render, `_layout/admin.tsx` became a guarded layout and the users table moved to `_layout/admin/index.tsx`; `/admin` still shows Users and Add User, so the accepted `admin.spec.ts` baseline is untouched.
- **Browser validation:** new `scripts/e2e-disposable.sh` creates `app_e2e_test_p16`, applies migrations, runs `initial_data.py` and the seed, serves the backend on `:8100` and Vite on `:5273`, runs Playwright, then drops the database and kills both servers (never starts Docker, never touches `app`).
- **Results:** `bash backend/scripts/test-isolated.sh` → **182 passed** (175 + 7 admin-list tests); `cd backend && uv run bash scripts/lint.sh` → mypy, `ty check` and ruff clean; `cd frontend && bunx biome check src tests` → clean; `bunx tsc -p tsconfig.build.json --noEmit` → clean; `bash scripts/e2e-disposable.sh tests/catalogue.spec.ts tests/admin-products.spec.ts` → **14 passed**; full baseline `bash scripts/e2e-disposable.sh` → **71 passed, 4 failed**, the failures being exactly the accepted `frontend/tests/admin.spec.ts` lines 21, 45, 69 and 99.
- **Diagnosed flake:** `reset-password.spec.ts:32` failed once during the intermediate baseline run and passed in the final run; it does not use the login helper, so it is recorded as a transient Mailpit-timing flake rather than a regression.
- **No migration and no new dependency.** The storefront uses only existing UI primitives, `lucide-react`, TanStack Query and TanStack Router.
- **Known gaps:** the admin table loads up to 100 products and paginates client-side, so a larger catalogue needs a server-paginated table; there is still no admin edit/delete UI; products have no images (deterministic placeholder art); the seed's `_test_` guard still blocks seeding a development database.

## Phase 2 — Cart and checkout foundations

### P2.1 + P2.2 Addresses, cart, cart items and coupons

- **One migration** (`d9f2a7c41e58`, `down_revision c4e5d6f7a8b9`) creates `coupon` → `cart` → `cart_item` → `address`, because the four tables form one dependency chain inside one PBI; a second migration would not add anything.
- **One open cart per user** is guaranteed by a **partial unique index** (`ix_cart_open_per_user` on `cart(user_id) WHERE status = 'open'`), not by application code, so two concurrent adds cannot create two carts. `status` also allows `checked_out` so Phase 3 can close a cart and keep history.
- **`GET /cart` never mutates:** without an open cart it returns a synthetic payload with `id: null`; a test asserts no cart row is created.
- **Endpoints (all authenticated):** address `GET`/`POST`/`PUT`/`DELETE /addresses`; `GET /cart`, `POST /cart/items`, `PATCH /cart/items/{id}`, `DELETE /cart/items/{id}`, `POST /cart/coupon`, `DELETE /cart/coupon` (the last one is added beyond SHOP-PLAN's table so a coupon can be removed before the UI needs it).
- **Owner isolation:** every query filters by the caller; another user's address or cart item returns 404, never 403.
- **Validation:** quantity 1–99 per line (schema + DB CHECK), combining adds above 99 → 409, inactive product → 409, unknown product → 404, unknown coupon code → 400, coupon outside its window or used up → 409.
- **Money:** totals are integer cents computed in pure functions (`app/shop/pricing.py`): `subtotal`, percent discount floored, amount discount clamped to the subtotal, `total = subtotal - discount` and never negative. Cart prices come from the product at read time and are **not frozen** — checkout recomputes and freezes them in Phase 3.
- **Stock is advisory at cart time:** adding more than `stock_qty` is accepted and `stock_qty` is reported so the UI can warn; the authoritative locked check belongs to checkout.
- **Coupons are NOT reserved at cart time** (decision D1): applying a coupon stores `cart.coupon_id` only, and `used_count` is untouched — a test asserts it stays 0 (or 1 for the pre-exhausted fixture) across apply, re-apply, quantity changes, removal and reads. The guarded `UPDATE coupon SET used_count = used_count + 1 WHERE id = :id AND (max_uses IS NULL OR used_count < max_uses)` with an affected-row check ships as the tested helper `reserve_coupon_use` in `app/shop/coupons.py`; **P3 checkout is its only caller**, because a cart has no expiry and reserving at cart time would let one shopper hold the last use of a limited coupon indefinitely.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **251 passed** (182 + 69 new: pricing, coupon rules, table constraints, address CRUD/isolation, cart lifecycle/coupon application); `bash backend/scripts/test-isolated.sh --migration-check` → *No new upgrade operations detected*, `downgrade d9f2a7c41e58 → c4e5d6f7a8b9` and `upgrade` back both succeeded, 251 passed again; `cd backend && uv run bash scripts/lint.sh` → mypy (31 files), `ty check` and ruff clean.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0); the only template edit is the router wiring in `backend/app/api/main.py`. No UI, no client regeneration (P2.5), no dependency, no seed change.
- **Known gaps:** no admin coupon endpoint exists in any PBI yet (coupons are created directly in tests, later by the P5 seed); shipping cost and the €50 free-shipping rule arrive with checkout; an abandoned cart keeps its coupon attached but reserves nothing, which is intentional; `alembic check` accepted the partial unique index without drift.

## Phase 3 — Checkout and payments

### P3.1 Payment-provider boundary, Payment and ProcessedWebhookEvent

- **Boundary:** `backend/app/payments/base.py` defines `PaymentProvider` with exactly `create_payment`, `confirm` and `refund_payment`, typed status enums (`PaymentStatus`, `ConfirmationStatus`, `RefundStatus`) and frozen result dataclasses. Refunds take no amount because only full refunds exist.
- **Mock:** `backend/app/payments/mock.py` is deterministic and idempotent on all three operations — per order id (`mockpay_<order_id>`, same amount/currency required), per provider event id (`confirm` returns the stored result with `already_processed=True` and nothing changes twice) and per refund-request id (one full refund per payment; a second request reports `already_refunded`). Unknown references report `unknown_payment`; refunding a failed payment fails.
- **Test cards:** `4242424242424242` confirms as `succeeded`; `4000000000000002` confirms as `failed`; the card value is only read to choose an outcome and never stored.
- **Out-of-transaction rule (recorded as knowledge):** the provider is **never** called while a database transaction is open. The package docstring and `docs/ARCHITECTURE.md` state the caller sequence (commit the pending order → call the provider → persist in a new transaction), and the rule has a structural guard: `backend/app/payments/base.py`, `mock.py` and `__init__.py` import no database or ORM code, and `backend/tests/payments/test_boundary.py` parses their imports with `ast` and fails if that changes. Only `app/payments/models.py` may know about the ORM.
- **Tables (one migration `e3b8c5d92f16`, `down_revision d9f2a7c41e58`):** `payment` (`order_id` unique, `provider_reference` unique, `status`/`amount_cents`/`currency` CHECKs, timestamps) and `processed_webhook_event` (append-only, composite unique `(provider, provider_event_id)`, `received_at`).
- **Deferred on purpose:** `payment.order_id` has **no foreign key** because no `order` table exists until P3.2; nothing can insert a payment before checkout exists, and P3.2's order migration adds the constraint. A model test asserts the absence so the gap stays visible.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **283 passed** (251 + 32 new: provider contract/idempotency, the boundary import test, table constraints); `bash backend/scripts/test-isolated.sh --migration-check` → *No new upgrade operations detected*, `downgrade e3b8c5d92f16 → d9f2a7c41e58` and `upgrade` back both succeeded, 283 passed again; `cd backend && uv run bash scripts/lint.sh` → mypy (35 files), `ty check` and ruff clean.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0); no API route or router wiring; no UI, no client regeneration, no dependency, no config change.
- **Known gaps:** no settings-based provider selection (the factory returns the mock); the mock's state is per process, so a restart forgets payments while the database's unique `order_id`/`provider_reference` remains the durable guard; provider timeouts/retries are P3.2's concern.

### P3.2 Orders and checkout

- **Tables, one migration (`f5a1d7e38b24`, `down_revision e3b8c5d92f16`):** `order` (quoted reserved word) and `order_item`, plus the deferred `fk_payment_order_id`. One revision because the FK needs the order table and both belong to this PBI. `order` freezes totals, coupon, shipping address and item snapshots; `order_item` snapshots name and unit price and is unique per `(order_id, product_id)`.
- **Checkout (authenticated, `POST /api/v1/checkout`, `Idempotency-Key` header, `{address_id, payment_method}`):** transaction 1 locks the cart's product rows with `SELECT … FOR UPDATE` in ascending id order, re-verifies active/stock, computes totals from the **locked** prices, inserts the pending order plus snapshots, decrements stock with `order_reserved` movements, reserves the coupon with `reserve_coupon_use`, and commits. The provider `create_payment` then runs **outside any transaction**. Transaction 2 either persists the `payment` row or, on provider failure, cancels the order, restocks with `order_cancelled` movements, releases the coupon and returns 502.
- **Totals:** integer cents; `total = subtotal − discount + shipping`; shipping is **495** and becomes **0** when the subtotal **after discount** is **≥ 5 000**; the client never sends money and the DB CHECKs the arithmetic.
- **Idempotency:** unique `(user_id, idempotency_key)`; a new order returns 201, a replay 200 with the same order, a same-key pending order **without** a payment resumes provider creation for that order (crash resume, no second order), and a cancelled order replays as cancelled. A concurrent same-key race is settled by the unique index: the loser rolls back, re-reads the winner and returns the replay response.
- **Recorded risk (approved):** the cart is deliberately **left open** in this PBI so a provider failure loses nothing, which means a customer can submit a **second checkout with a different `Idempotency-Key` and get a duplicate pending order for the same items**. The exposure is intentional and bounded to the window between P3.2 and P3.3; **P3.3 owns clearing or marking the cart converted when payment is confirmed**, and P3.4's expiry worker is the backstop for stale pending orders. A checkout test pins the current behaviour (`test_different_idempotency_keys_create_separate_orders`) so the change in P3.3 is visible.
- **Status values:** the `order.status` CHECK already allows the full planned state machine (`pending`, `paid`, `cancelled`, `shipped`, `delivered`, `refund_requested`, `refunded`) so later phases need no migration per status; this PBI only writes `pending` and `cancelled`, and P4.1 owns transitions.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **322 passed** (283 + 39 new: checkout, idempotency, resume, concurrency, totals, coupons, provider failure, order constraints); `bash backend/scripts/test-isolated.sh --migration-check` → *No new upgrade operations detected*, `downgrade f5a1d7e38b24 → e3b8c5d92f16` and `upgrade` back both succeeded, 322 passed again; `cd backend && uv run bash scripts/lint.sh` → mypy (41 files), `ty check` and ruff clean.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0); the only API change is the checkout router include. No UI, no client regeneration, no dependency.
- **Known gaps:** no cancelled-order reason column (a cancellation reason is only in the movement/text), no order read endpoints yet (P4.3), and the mock provider's in-memory state means a process restart before the payment row is written can only be recovered by the resume path keyed on the order id.

### P3.3 Signed, replay-safe payment webhooks

- **Endpoint:** `POST /api/v1/webhooks/payments` with an `X-Mock-Signature` header holding `sha256=` plus the hex digest of the **raw** body (captured before FastAPI parses it). Signature helpers are DB-free (`app/payments/signatures.py`) so the payments-package import boundary still holds; `MOCK_WEBHOOK_SECRET` is a public mock value, explicitly not a credential. Missing or invalid signatures return 400, malformed payloads 422.
- **Order of operations:** verify, read payment and order and **end the read transaction**, then provider `confirm` (and `refund_payment` for a late success) with **no transaction open**, then one write transaction: processed-event marker, payment/order status, cart conversion or cancellation, audit row, commit.
- **Replay safety:** the `processed_webhook_event` insert is the first write and the unique `(provider, provider_event_id)` constraint is the gate; a violation rolls the whole transaction back and returns 200 `ignored`. Marker and effects therefore commit together or not at all.
- **Paid:** payment `succeeded`, order moves from `pending` to `paid`, and the cart is **converted** (`checked_out`, coupon cleared, items deleted) in the same transaction. This closes the duplicate-order window recorded in P3.2: after confirmation there is no open cart to check out again. The P3.2 test that documents the pre-confirmation behaviour is unchanged.
- **Failed:** payment `failed`, order cancelled through `apply_cancellation` (restock with `order_cancelled` movements plus coupon release), committed together with the marker.
- **Late success on a cancelled order:** refunded idempotently with a refund request id derived as uuid5 of the payment id, payment `refunded`, order **stays cancelled**, and one `late_payment_refunded` audit row. A replay is ignored; a different event id for an already-refunded payment changes nothing.
- **Ordering safety:** success-then-failure cannot cancel a paid order (a failure only cancels `pending`); unknown payment references are ignored with a marker stored.
- **`audit_log` arrives here, earlier than the plan's P4.2**, because the late-success refund needs a permanent audit row and no existing table can hold it. P4.2 **extends** this table (transactional audit for every transition, plus outbox events) rather than creating it; this PBI writes only the late-refund row.
- **State handling vs P4.1:** three explicit local guards in one function (`pending` to `paid`, `pending` to `cancelled`, `cancelled` plus late success to refund only); there is intentionally **no transition table or generic helper** here, and P4.1 introduces the general state machine that this service will then call.
- **Validation:** `bash backend/scripts/test-isolated.sh` produces **343 passed** (322 + 21 new: signature units, webhook behaviours, audit table); `bash backend/scripts/test-isolated.sh --migration-check` reports *No new upgrade operations detected*, `downgrade a7c4e9d15f32` back to `f5a1d7e38b24` and `upgrade` forward both succeeded, 343 passed again; `cd backend && uv run bash scripts/lint.sh` passes mypy (47 files), `ty check` and ruff.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0); the only API change is the webhook router include. No UI, no client regeneration, no dependency, no config change.
- **Known gaps:** the late-payment refund is the only audited action (P4.2 retrofits the rest); `payment.status` has no `cancelled` state for an order cancelled while the payment was pending; the mock's in-memory payment store means the webhook needs the process that created the payment, which a real provider would not.

### P3.4 Expiring pending orders

- **Command:** `python -m app.orders.expiry` runs `expire_pending_orders(session)`, which finds pending orders older than `PENDING_ORDER_TTL` (15 minutes), then for each candidate takes `SELECT ... FOR UPDATE` on the order row in its own transaction, rechecks status and age, calls `apply_cancellation` (restock with `order_cancelled` movements plus coupon release), writes an `order_expired` audit row and commits. A locked row that is no longer pending is counted as skipped, which is what resolves the race with the payment webhook.
- **Idempotent:** a second run finds no candidates and changes nothing; the report is `examined`/`expired`/`skipped`, logged at INFO (no prints in `app/`).
- **Worker:** a new `expiry-worker` service in the base `compose.yml` uses the `backend:latest` image, waits for a healthy `db`, and runs the command in a loop every 60 seconds (same environment block as `backend`, no ports or volumes). A full `docker compose up` therefore starts it alongside the API; the lab workflow (`docker compose up -d db mailpit`) does not.
- **Webhook hardening (race):** the webhook's write phase now takes `FOR UPDATE` on the order row and branches only on the locked status. If a succeeded confirmation meets a cancelled order before any refund was issued (the order was cancelled between the read and the write), the transaction is rolled back **including the marker**, the payment is refunded outside the transaction with the existing `uuid5` key and the settlement is retried once. The order can only move `pending -> paid` or `pending -> cancelled`, so the retry is stable and the final state is always consistent.
- **Cart state on expiry:** left untouched (`open`, items intact, coupon still attached) with the coupon use released, so the customer can retry; only a confirmed payment converts the cart. A test asserts that state.
- **No new tables and no migration.** `audit_log`, `stock_movement`, `payment`, `order`, `apply_cancellation` and `release_coupon_use` already cover the behaviour; the audit action is `order_expired`.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **353 passed** (343 + 10 new: expiry, idempotency, coupon return, cart state, already-cancelled skip, the expiry-vs-webhook race twice, and the module CLI as a subprocess); `bash backend/scripts/test-isolated.sh --migration-check` → *No new upgrade operations detected* and the latest downgrade/upgrade cycle passed, 353 passed again; `cd backend && uv run bash scripts/lint.sh` → mypy (48 files), `ty check` and ruff clean; `docker compose config --quiet` → exit 0 (no output, so no interpolated secret is printed).
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0) and no API changes (`git diff --stat -- backend/app/api` empty). No UI, no client regeneration, no dependency or config change.
- **Known gaps:** an expired order's cancellation has no dedicated reason column (the audit row carries it); the worker logs to container stdout and has no metrics or alerting; expiry only releases stock and coupons, it does not notify the customer.

### P3.5 Cart and checkout in the browser

- **Declared backend addition:** `GET /api/v1/orders/{order_id}` (authenticated, owner-scoped, 404 for another user's or an unknown order, no list endpoint) so the confirmation page survives a reload. Four tests, and the API diff is only `main.py` plus that new router.
- **Client regenerated** from the current API with the three documented steps; `CartService`, `CheckoutService`, `AddressesService`, `OrdersService` are present and `WebhooksService` exists but is never called (openapi-ts has no tag exclusion). No generated file was hand-edited.
- **Add to cart:** the product detail page gained the missing control — one unit per click, toast, `["cart"]` invalidation, disabled when out of stock, and a log-in link for anonymous visitors. The plan did not list it; it was added under an approved one-path amendment because without it nothing could fill the cart from the browser.
- **Cart page** (`/cart`, public with a log-in prompt): line items with quantity stepper and remove, coupon apply/remove, subtotal/discount/total, and a note that shipping is calculated at checkout. Loading, empty and error states via `QueryState`.
- **Checkout page** (`/checkout`, login-gated): address selection or inline creation, read-only summary with a client-side shipping estimate (495, free at 5 000 after discount), mock card field, **one `Idempotency-Key` per attempt** (regenerated after a failure), 409/502 details surfaced as alerts, and navigation to the confirmation page on success.
- **Confirmation page** (`/orders/$id/confirmation`, login-gated): loads the order by id and shows status, items, totals and the address snapshot, with a note that the mock provider confirms asynchronously.
- **Header cart count** from the server cart, shown only when logged in.
- **Browser validation:** `scripts/e2e-disposable.sh` now creates an `E2E10` coupon (10%, unlimited) in the disposable database so the coupon UI is testable without a seed change. New specs: `tests/cart.spec.ts` (7) and `tests/checkout.spec.ts` (4). They mutate one user's server-side cart, so they are run with `--workers=1`; all 12 pass.
- **Baseline:** the existing specs, run at the default worker count without the two new ones, give **71 passed, 4 failed** — exactly the accepted `admin.spec.ts` lines 21, 45, 69, 99. Running the whole suite serially makes three of those four pass (they are order/timing dependent), so the accepted comparison stays the parallel run.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **357 passed** (353 + 4 order-read tests); `--migration-check` → *No new upgrade operations detected* and the latest downgrade/upgrade cycle passed; `cd backend && uv run bash scripts/lint.sh` → mypy (49 files), `ty check` and ruff clean; `cd frontend && bunx biome check src tests` → clean; `bunx tsc -p tsconfig.build.json --noEmit` → clean.
- **Phase 3 gate:** the backend behaviours the gate names (last-item concurrency, idempotency, expiry, late payment, provider retry) are covered by the P3.1–P3.4 suites, and the browser happy path plus the failed-payment path are covered here; the gate decision itself is the human's.
- **Untouched:** template core (`git diff --exit-code -- backend/app/models.py backend/app/core` exits 0). No migration, no seed change, no dependency, no client hand-editing.
- **Known gaps:** an order stays `pending` in the browser until a provider webhook confirms it, and nothing in the UI sends one (the mock decline only happens at confirmation, so the failing card produces a pending order rather than a visible error); the cart is not cleared until confirmation; there is still no order list (P4.3) or admin order screen (P4.4).

### P3.6 Mock-provider self-callback

- **Gap closed:** after a browser checkout the order stayed `pending` forever because nothing ever delivered a webhook. The mock provider now posts its own signed callback, so a purchase completes without a manual step.
- **Flow:** checkout transaction 1 (reserve) → provider `create_payment` outside any transaction → transaction 2 (`record_payment`) **commits** → the route asks the provider to deliver (`deliver_confirmation_if_supported`, an optional capability, so the `PaymentProvider` protocol is unchanged) → the existing `POST /api/v1/webhooks/payments` route verifies the signature, writes its replay marker and settles the order. **The webhook route remains the only path that grants `paid`**; no settlement logic moved.
- **Delivery guarantees:** the event id is deterministic (`mockevt_<payment_reference>`), so a duplicate delivery is rejected by the processed-event marker and settles once. Delivery failures (connection error, timeout, non-2xx) are logged at WARNING with the payment reference only — never the signature or body — and the checkout still returns its pending order, which the P3.4 expiry worker reclaims after 15 minutes.
- **Transport:** `backend/app/payments/callbacks.py`, stdlib `urllib` with a 5 second timeout, returning `bool`. It imports no database or ORM code and was added to the import-boundary test alongside `base.py`, `mock.py` and `__init__.py`.
- **Configuration (declared exception):** one new settings field `MOCK_PAYMENT_WEBHOOK_URL` in `backend/app/core/config.py` with the localhost default `http://localhost:8000/api/v1/webhooks/payments`, documented in `.env.example` as mock-only with an empty value disabling the callback. The disposable e2e stack sets it to `http://localhost:8100/api/v1/webhooks/payments` so it can never reach the lab stack on port 8000.
- **Accepted trade-off (recorded):** delivery is synchronous after commit with a 5 s timeout, so a dead callback endpoint can add up to 5 s to a checkout response. The operator accepted this for an MVP mock; a background task remains the alternative.
- **Failing card:** the client still receives a pending order; the callback then delivers the decline, so the order becomes `cancelled` with stock and coupon released (the pending-then-cancelled path).
- **No API schema change**, so the client was not regenerated. P3.5's checkout spec was updated: the success card now ends on `Paid` with the cart converted, and the declined card ends on `Cancelled` with the cart intact.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **366 passed** (357 + 9 new: transport units, self-callback flows, the extended boundary check); `--migration-check` → *No new upgrade operations detected* and the latest cycle passed; `cd backend && uv run bash scripts/lint.sh` → mypy (50 files), `ty check` and ruff clean; `bash scripts/e2e-disposable.sh tests/checkout.spec.ts --workers=1` → **5 passed**; `bash scripts/e2e-disposable.sh tests/cart.spec.ts --workers=1` → **8 passed**; the pre-existing baseline at default workers → **71 passed, 4 failed**, exactly the accepted `admin.spec.ts` failures; `bunx tsc -p tsconfig.build.json --noEmit` clean; `git diff -- backend/app/core/config.py` shows exactly the one added field and `backend/app/models.py` is untouched.
- **Known gaps:** the callback is fire-and-forget with no retry, so a temporarily unreachable shop relies on the expiry worker instead of a retry; the mock cannot model a provider that calls back *later* rather than in the same request; and a real provider will need configured credentials rather than the public mock secret.

### P3.7 Checkout explains why it is blocked

- **Defect 1 (stock):** the cart stepper stopped at 99, so a line could exceed `stock_qty` and the conflict appeared only as a 409 after pressing pay. **+** now stops at `min(99, stock_qty)`, so the browser never sends a quantity above stock.
- **Existing over-stock lines are not rewritten.** A line that is already above a reduced stock keeps its quantity and shows the truthful “only N in stock” note; the shopper decides whether to reduce it.
- **Defect 2 (silent conditions):** `canSubmit` hid four conditions with no message. A new `CheckoutBlockers` alert (“Before you can pay”) renders above the pay button whenever it is disabled and lists every unmet condition in plain language: choose an address, card must be 16 digits (with the count entered), each line over stock with product name and available quantity, and an empty cart. Stock conflicts use the destructive variant and add a “Back to cart” link.
- **The stock condition is part of `canSubmit`**, so the button and the explanation cannot disagree.
- **UI-only:** no backend, migration, schema, client-regeneration or dependency change; `git diff --exit-code -- backend/` is clean. Stock remains advisory at cart time and authoritative at checkout, and the existing 409/502 handling is untouched.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **366 passed** (unchanged, proving no backend drift); `bash scripts/e2e-disposable.sh tests/cart.spec.ts tests/checkout.spec.ts --workers=1` → **15 passed** (including the new cap, address/card-condition and stock-conflict tests); the pre-existing baseline at default workers → **71 passed, 4 failed**, exactly the accepted `admin.spec.ts` failures; `cd frontend && bunx biome check src tests` and `bunx tsc -p tsconfig.build.json --noEmit` both clean.
- **Known gaps:** an inactive product in the cart is still explained only by the 409 after clicking pay (it is not in the blockers list); a stock conflict created after the page loaded still surfaces as a 409 rather than the alert until the page reloads; and the e2e runner can leave its servers bound to 8100/5273, which makes the next run fail at the auth setup instead of reporting a port conflict (two runs in this session, each fixed by rerunning once the processes had exited).

### P3.8 Cart-aware product page

- **Defect:** with 1 in stock, the product detail page still offered **Add to cart** on every click; it posted `quantity: 1` per click and disabled only at `stock_qty <= 0`, while `POST /cart/items` adds to the existing line. P3.7 capped only the cart page's stepper, so this path accumulated past stock.
- **Fix:** the page reads the signed-in user's cart through the shared `["cart"]` query key with `enabled: loggedIn`, computes `cartQuantity` for this product and `remaining = max(0, stock_qty - cartQuantity)`. **Add to cart** is disabled at `remaining <= 0`, with "Out of stock." for zero stock and "All available stock is already in your cart." plus a **View cart** link otherwise; the hint otherwise shows "N more can be added.".
- **Quantity stepper (preferred option):** capped at `remaining`, so one add can reach the ceiling; it posts the chosen quantity, resets to 1 on success and re-derives after the cart invalidation.
- **Anonymous visitors** keep the log-in link and never issue a cart request. An **existing over-stock line is never rewritten** — `remaining` clamps to 0 and the link leads to the cart where the P3.7 warning explains it.
- **UI-only:** no backend, migration, schema, client-regeneration or dependency change; `git diff --exit-code -- backend/` clean, and stock remains advisory at cart time and authoritative at checkout.
- **New spec `frontend/tests/product-stock.spec.ts`:** stock-1 hint and disabled button, stock-5 cap with the sixth unit impossible, a chosen quantity reaching the cart, out-of-stock unchanged, and anonymous log-in with no `/api/v1/cart` request. The cap test calls `ensureStock()` (admin stock endpoint) because **Playwright did not honour the CLI file order**: `checkout.spec.ts` ran first and its conflict test had already reduced `espresso-tamper-51mm` from 5 to 1, which broke the first attempt (18 passed, 2 failed).
- **Validation:** `bash scripts/e2e-disposable.sh tests/product-stock.spec.ts tests/cart.spec.ts tests/checkout.spec.ts --workers=1` → **20 passed**; the pre-existing baseline at default workers → **71 passed, 4 failed**, exactly the accepted `admin.spec.ts` failures; `bash backend/scripts/test-isolated.sh` → **366 passed** (unchanged); `bunx biome check src tests` and `bunx tsc -p tsconfig.json --noEmit` clean.
- **Port hygiene:** ports 8100/5273 were still bound by the previous run's `fastapi dev`/`vite` children; they were stopped by their exact patterns before the runs, and both browser runs then started clean.
- **Known gaps:** `remaining` is a page-load snapshot (a later stock change still surfaces as the checkout 409); no live refetch while the page sits open; a pre-existing over-stock line is reported, not repaired.

### P4.1 Order state machine as a pure module

- **New pure module `backend/app/orders/state.py`:** the status constants, `ORDER_STATUSES`, `ALLOWED_TRANSITIONS`, `REFUND_REJECTION_TARGETS`, `allowed_targets`, `can_transition`, `require_transition`, `is_refund_rejection_target` and `order_status_check`. It imports no ORM, session, database or provider code.
- **The table:** `pending → paid | cancelled`; `paid → shipped | cancelled | refund_requested`; `shipped → delivered | refund_requested`; `delivered → refund_requested`; `refund_requested → refunded` or back to the stored previous status in `{paid, shipped, delivered}`; `cancelled` and `refunded` are terminal.
- **P3.3 guards routed through it, no behaviour change:** the webhook paid branch validates pending → paid inside its "settlement applies only to pending" policy; the failure branch cancels through `apply_cancellation`, which now validates pending → cancelled before restocking; expiry keeps its pending-only candidate selection and the same helper; checkout compensation is otherwise untouched. The existing 366 tests pass unmodified, including late-payment refund, success-then-failure and the expiry-vs-webhook race.
- **409 through the existing conflict path:** `CheckoutConflict` moved into `state.py` and `InvalidTransition` subclasses it, so `api/routes/checkout.py`'s existing `except CheckoutConflict` mapping answers 409 with no new handler and no route edit.
- **Validation precedes mutation:** `apply_cancellation` consults the table first, so a forbidden cancellation raises before any restock, coupon release or status write (proven with a recording mock session).
- **One source for the CHECK:** `models.py` re-exports the statuses and derives `ck_order_status` from `ORDER_STATUSES` via `order_status_check()`; the rendered string is identical to the previous literal, so `--migration-check` reports no new upgrade operations and **no migration was added**.
- **Refund rejection is pinned, not implemented:** the stored previous status lives on `RefundRequest` (P4.5), so the module publishes the legal restore targets and the tests pin them; no refund flow was added. No admin endpoints (P4.4), no audit/outbox change (P4.2), no UI, no API schema change, no client regeneration, no new dependency.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **384 passed** (366 existing + 18 new); `--migration-check` → *No new upgrade operations detected* and the latest downgrade/upgrade cycle passed; `cd backend && uv run bash scripts/lint.sh` → mypy, `ty check`, ruff check and format clean; `git diff --stat -- backend/app/api` empty.
- **Two draft mistakes caught by the tests before recording:** the first table omitted `paid`/`shipped → refund_requested`, and the no-I/O service test used a `paid` order although `paid → cancelled` is legal (it now uses `shipped`).

### P4.2 Transactional audit and outbox events

- **New `backend/app/outbox/` package:** `OutboxEvent` (UUID `id`, bigint identity `sequence`, `event_type`, `entity`/`entity_id`, JSONB `payload`, `created_at`, index on entity), the event vocabulary in `events.py` (eight names, `PUBLISHED_EVENT_TYPES` for the three that exist) and `record_outbox_event`, which adds only and never commits — the same contract as `record_audit`.
- **One migration** (`b8f3c14a9d62`, `outbox_event` only) plus the `app.outbox.models` import in `alembic/env.py`; `audit_log` is unchanged.
- **Same-transaction guarantee:** checkout writes `order_created`, the webhook paid branch writes `order_paid` after its lock/recheck, and `apply_cancellation` writes `order_cancelled` with a required `reason` (`payment_failure`, `expiry`; `customer`/`admin` reserved). An injected writer failure rolls back order, stock, audit row and event (test asserts unchanged counts, stock and cart).
- **Audit rows** land with each transition in the same transaction; the cancellation audit stays with its caller so expiry keeps its richer `order_expired` row.
- **Sequence is an ordering aid, not a cursor:** identity values can gap after rollback and commit order can differ from sequence order; documented in the model, `docs/ARCHITECTURE.md` and pinned by a test.
- **Declared but unpublished:** `order_shipped`, `order_delivered`, `refund_requested`, `refund_approved`, `refund_rejected` wait for P4.4/P4.5. No consumer, no polling API, no backfill, no refund flow, no admin endpoints, no UI, no API schema change, no dependency.
- **Payloads** carry ids, amounts, statuses and reasons only.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **395 passed** (384 + 11 new); `--migration-check` → *No new upgrade operations detected* with a clean `b8f3c14a9d62` cycle; `uv run bash scripts/lint.sh` clean (55 files); `git diff --stat -- backend/app/api` empty.
- **Scope amendment:** two exact-list assertions in `backend/tests/orders/test_expiry.py` now expect `["order_created", "order_expired"]`; the expiry behaviour itself is unchanged. A project-wide `ruff --fix` briefly touched three out-of-scope test files and was reverted to the approved baseline.

### P4.3 Customer order list, detail timeline and cancellation

- **`GET /api/v1/orders?skip=0&limit=20`** returns only the caller's orders, newest first with `id DESC` as a stable tie-break; bounds `skip >= 0` and `1 <= limit <= 100` follow the catalogue convention. Anonymous callers get 401.
- **`GET /api/v1/orders/{id}`** keeps its owner-scoped 404 (never 403) and additively gains a `timeline` of `{event_type, created_at}` derived from the P4.2 outbox rows for the order. No timeline table, no backfill: pre-P4.2 orders return `[]` and keep their `created_at`/`status`. The generated client keeps working because the field is additive.
- **`POST /api/v1/orders/{id}/cancel`** locks the order row, 404s for a foreign order, answers **409 unless the order is pending**, and otherwise reuses `cancel_order(reason="customer")`: `apply_cancellation` restocks with `order_cancelled` movements, releases the coupon use and publishes the `order_cancelled` outbox event, and `cancel_order` writes the audit row with the actor and `reason: customer`. It returns the order with the new timeline entry.
- **Repeat cancel returns 409**, and paid/shipped return 409 with no state change. A parallel double cancel yields exactly one 200 and one 409 with one restock movement.
- **Deliberate deviation from PBI wording (D4):** the PBI mentions paid-order cancellation with restock; this PBI implements pending-only, because a customer cancelling a paid order is money movement that belongs to admin cancellation plus the P4.5 refund flow - an unreconciled customer paid-cancel would leave a paid order marked cancelled with no refund.
- **Backend only (D6):** no UI and no client regeneration; the customer order UI is deferred so the client is regenerated once against the final order contract after P4.4/P4.5. No migration, no new dependency; the frontend diff is empty.
- **Test-helper fix (scope amended):** `audit_actions()` in `backend/tests/orders/test_expiry.py` read audit rows without ordering, which flipped once the new fixtures freed slots; it now orders by `created_at`, assertions unchanged.
- **Validation:** `bash backend/scripts/test-isolated.sh` gives **408 passed** (395 + 13 new); `--migration-check` reports *No new upgrade operations detected* with a clean `b8f3c14a9d62` cycle; `uv run bash scripts/lint.sh` is clean (56 files).
- **Known gaps:** a pending `Payment` row is untouched by a customer cancel (no settlement occurred; `Payment` has no cancelled state), and the timeline only covers orders created after P4.2.

### P4.4 Admin fulfilment and event feeds

- **Superuser-only admin order API:** `GET /api/v1/admin/orders` (status filter validated against `ORDER_STATUSES`, invalid to 422; `skip`/`limit`; newest first with an id tie-break; `OrderAdminPublic` with `user_id`/`user_email`), `POST /admin/orders/{id}/ship` (`paid -> shipped`), `/deliver` (`shipped -> delivered`), `/cancel` (`paid -> cancelled`). Every other predecessor is 409 through the state machine; each action takes `SELECT ... FOR UPDATE`; anonymous is 401 and a non-superuser 403 via the router-level dependency.
- **First publication of `order_shipped` and `order_delivered`:** `PUBLISHED_EVENT_TYPES` grows to five, and each transition writes exactly one audit row (actor = admin) and one outbox event in the caller's transaction, with `action == event_type`.
- **Admin cancel** restocks exactly once (`order_cancelled` movement), releases the coupon use and publishes `order_cancelled` with `reason: admin`; it is `paid`-only, because `pending -> cancelled` belongs to the customer route.
- **Read-only admin feeds:** `GET /api/v1/admin/audit` and `GET /api/v1/admin/events`, filtered by entity/action/type, paginated (limit <= 100) and newest first, superuser-only, so P4.6 needs no new backend surface.
- **Recorded gap (explicit):** admin cancellation from `paid` restocks but does not refund, because refunds arrive in P4.5. The audit row records `payment_status: "succeeded"` so the unreconciled money is visible; P4.5 attaches the refund to the same surface. This is the counterpart of P4.3's rule that a customer paid-cancel is refused.
- **Backend only (D1):** no admin screens, no client regeneration and no browser validation; the frontend work is deferred to P4.6, which the operator asked to split into two PBIs rather than one oversized one. No migration, no new dependency; the frontend diff is empty.
- **Validation:** `bash backend/scripts/test-isolated.sh` gives **431 passed** (408 + 23 new); `--migration-check` reports *No new upgrade operations detected* with a clean `b8f3c14a9d62` cycle; `uv run bash scripts/lint.sh` is clean (61 files).

### P4.5 Retryable full refunds

- **One migration was genuinely required:** `RefundRequest` was never created (verified across `backend/app` and the 12 prior revisions), contrary to the PBI premise. Migration `c3d9e5f14a28` creates `refund_request` only, with a partial unique index (`WHERE status IN ('requested','approving')`) for one active request per order.
- **Customer** `POST /api/v1/orders/{id}/refund-requests`: owner-scoped 404, 409 unless the order is `paid`/`shipped`/`delivered` or when an active request exists, stores `previous_order_status` and the full payment amount, moves the order to `refund_requested`, publishes `refund_requested`.
- **Approval is a retryable saga:** Tx1 locks the request, sets `approving`, records the admin and one `refund_approval_started` audit row; `refund_payment` is called outside any transaction with `refund_request.id` as the provider idempotency key; Tx2 on `succeeded`/`already_refunded` sets request `approved`, payment `refunded`, order `refunded` and writes `refund_approved` audit + event. On failure the request stays `approving` with `last_error` from a closed set (`provider_error`, `refund_failed`, `unknown_payment`), the order stays `refund_requested`, the response is 502 and retry is allowed; re-approving an approved request returns 200 without calling the provider.
- **Rejection** requires a 1-500 character reason, sets `rejected`, restores the stored `previous_order_status`, publishes `refund_rejected`; a decided request is 409. A read-only `GET /admin/refund-requests` (status filter, pagination) is superuser-only so P4.6 needs no new backend.
- **P4.4's gap is closed:** admin cancel of a paid order whose payment is `succeeded` now answers 409 pointing at the refund flow, with no restock and no `order_cancelled` event; the restock-cancel path remains only for a paid order without a settled payment.
- **Validation:** `bash backend/scripts/test-isolated.sh` gives **453 passed** (431 + 22 new); `--migration-check` applies `b8f3c14a9d62 -> c3d9e5f14a28` and reports *No new upgrade operations detected* with a clean downgrade/upgrade; `uv run bash scripts/lint.sh` is clean (66 files).
- **Known limitations:** refunds are full only, there is no restocking on refund and returns stay out of scope, so a refunded `paid` order that never shipped keeps its stock decrement.

### P4.6a Admin screens and client regeneration

- **Client regenerated** with the documented steps (dump `openapi.json`, then `bun run generate-client`); generated files were never hand-edited. The dump needs `FASTAPI_ENV=development`, otherwise importing `app.main` fails on the missing `backend/app/frontend` directory.
- **Three admin screens** under the existing superuser-guarded layout, with sidebar entries: `/admin/orders` (status filter, pagination, Ship/Deliver/Cancel offered only for legal predecessors, inline 409 alert with the server message), `/admin/refunds` (status tabs, Approve which doubles as Retry, Reject through a required 1-500 character reason dialog, clear 502 message), and `/admin/events` (audit and outbox tabs with filters and payload previews). All use `QueryState` for loading/empty/error and label their controls.
- **Generated names read, not guessed:** `AdminOrdersService.ordersListOrders/ordersShip/ordersDeliver/ordersCancel`, `AdminRefundsService.refundsListRefundRequests/refundsApprove/refundsReject`, `AdminEventsService.eventsListAudit/eventsListEvents`.
- **No backend change** (empty backend diff), no migration, no new dependency.
- **Validation:** `bash scripts/e2e-disposable.sh tests/admin-orders.spec.ts tests/admin-refunds.spec.ts tests/admin-events.spec.ts --workers=1` gives **8 passed**; the eight pre-existing specs at default workers give **71 passed, 4 failed** (exactly `admin.spec.ts` 21/45/69/99, unchanged by the new routes); `bunx tsc -p tsconfig.json --noEmit` and `bunx biome check src tests` are clean.
- **Known limits:** the provider-failure retry is not UI-drivable and stays covered by backend tests; the orders screen pages 50 at a time without a total count.

### P4.7 Full product control in the admin UI

- **Observed gap closed without touching the backend:** `PUT /admin/products/{id}` already accepted every field, so the admin products table gained an **Edit** dialog (name, description, price, category, image URL, active flag), a pessimistic **Deactivate/Reactivate** toggle and a **Delete** confirm dialog. Add Product and Adjust stock keep working.
- **Slug stays read-only, documented limitation:** editing it would break public storefront URLs and there is no redirect layer yet.
- **Delete of a referenced product** surfaces the existing 409 as plain language ("orders or stock history still refer to it") with a working **Deactivate instead** action; an unreferenced product deletes normally.
- **A deactivated product** disappears from public listings (the catalogue already filters `is_active`) and stays in the admin table marked `Inactive`.
- **Test hygiene fix:** the new `Aaa …` spec products pushed the seeded out-of-stock product off page one and broke `catalogue.spec.ts`; every product-creating case now removes its product through the API, restoring the accepted baseline. Mutating admin specs must clean up after themselves.
- **Validation:** `bash scripts/e2e-disposable.sh tests/admin-products.spec.ts --workers=1` gives **8 passed**; the pre-existing baseline at default workers gives **75 passed, 4 failed** (exactly `admin.spec.ts` 21/45/69/99); `bunx tsc -p tsconfig.json --noEmit` and `bunx biome check src tests` are clean; the backend diff is empty.

### P4.8 Keep admin list position across actions

- **Root cause confirmed:** `DataTable` owned pagination internally and TanStack's `autoResetPageIndex` defaults to true, so every query invalidation after a mutation reset the list to page one.
- **Fix:** `DataTable` gained optional controlled pagination (`pagination` + `onPaginationChange`) and disables `autoResetPageIndex` only when controlled; the uncontrolled path is unchanged for every other caller. The admin products, orders and events routes now hold their page in `validateSearch`, so actions keep the page and deep links work.
- **Deliberate behaviour:** a filter change navigates with `page: 1`; an out-of-range page clamps to the last page. Products clamps from the loaded rows; orders steps back one page when a server page comes back empty because the API exposes no total (recorded limit). Refunds is excluded because it does not paginate today.
- **Validation:** `tests/admin-pagination.spec.ts` gives **7 passed**; `admin-products` **8 passed**; the events/orders/refunds specs **8 passed**; baseline **75 passed, 4 failed** (exactly `admin.spec.ts` 21/45/69/99); tsc and biome clean (101 files); backend diff empty.
- **Known follow-up:** the customer-facing storefront `/products` filter has the same latent page-reset issue and is out of scope.

### P4.11 Make the browser suite deterministic

- **Cart 409 verdict: test-state interference, not a production bug.** Backend tests reproduce the exact sequence (add → read cart → checkout) and a refill after a settled order, both 201; `GET /cart` and checkout share the same open-cart predicate and the partial index has no drift. The real cause: `_convert_cart` closes and empties the paying user's cart, and every spec shared the superuser account, so one spec's settle emptied another's cart between its add and its checkout. `orders.spec.ts` alone passed 10/10 while the full suite failed.
- **Per-spec isolation:** new `frontend/tests/utils/shop.ts` gives each mutating spec its own shopper (`POST /users/signup`), its own products (names prefixed `Zz E2E`, removed after each test) and its own stock, so no cart, order, stock level or user is shared. Admin specs create orders through a shopper but keep the superuser session for the admin UI; catalogue and admin-pagination assertions no longer hard-code the page total.
- **Honest baseline (replacing the retracted 80/4 subset figure):** full suite at default workers → **121 passed, 4 failed** (identical across three runs); `--workers=1` → **124 passed, 1 failed** (`admin.spec.ts:21` only). The only accepted failures are the four `admin.spec.ts` user-management cases (lines 21/45/69/99), pre-existing and parallelism dependent. Backend suite **465 passed**.
- **Side finding:** the new backend reproduction test initially leaked a `processed_webhook_event` row counted by a callback test; it now cleans up in a `finally`.

### P4.6b Customer order and refund UI

- **One owner-scoped backend read was added** because the customer could not read their own refund request: `GET /api/v1/orders/{order_id}/refund-requests` returns the caller's requests newest first, reusing `RefundRequestPublic` (no migration), with tests for the own read, owner isolation (foreign order 404), the empty case and the multiple-request history order. The client was regenerated for it.
- **Storefront pages:** `/orders` lists the caller's orders (status, total, date) with URL pagination and a step-back clamp; `/orders/{id}` shows line items, totals, coupon, shipping address, the outbox-derived timeline, a confirmed Cancel for pending orders only and a refund panel that offers a request for paid/shipped/delivered orders with no active request and shows the current state plus the rejection reason. The header gained an Orders link.
- **Pending-cancel coverage:** the disposable stack settles checkout synchronously, so no real pending order exists in the browser; that case is stub-driven and the real transition and 409s stay covered by backend tests. Recorded in the log and notes.
- **Validation:** backend **458 passed** (453 + 5) with `--migration-check` reporting *No new upgrade operations detected*; `tests/orders.spec.ts` **7 passed**; cart+checkout **15 passed**; baseline **80 passed, 4 failed** (exactly `admin.spec.ts` 21/45/69/99); tsc and biome clean (108 files).

### P4.10 Close the customer refund loop

- **Signposting:** a `refund_requested` order now reads **Refund under review** on the badge, carries a row note in the orders list, and shows a dated alert on the detail page sourced from the newest `refund_requested` timeline entry (generic fallback for pre-outbox orders).
- **Withdrawal:** `POST /api/v1/orders/{order_id}/refund-requests/{request_id}/withdraw` withdraws a request that is still `requested`, restores the stored `previous_order_status`, writes exactly one audit row and publishes the new `refund_withdrawn` event. It is owner-scoped (foreign/unknown 404) and answers 409 for `approving`, `approved`, `rejected` or already `withdrawn` requests. A Withdraw button appears in the Refund card while under review.
- **Rejection recourse and cap:** a rejected request shows its reason plus "You can request a new refund"; the server caps an order at **two refund requests**, counting withdrawn and rejected attempts, so the second is accepted and the third is refused with a support message. Withdrawal does not reset the count. Beyond the cap the recorded remedy is out-of-band support, which this build does not implement.
- **One migration was genuinely required** (`d7a1c4e83b56`): withdrawal adds the `withdrawn` status and `ck_refund_request_status` had to be recreated; no columns changed and the model now derives the CHECK from `REFUND_STATUSES`.
- **Admin:** the refunds tabs gain a `withdrawn` tab (no attempt-count column — that needs an aggregate the list does not return; recorded as optional and skipped).
- **Validation:** backend **463 passed** (458 + 5) with the new revision applied and *No new upgrade operations detected*; `tests/orders.spec.ts` **10 passed**; cart+checkout **15 passed**; baseline **80 passed, 4 failed**; tsc and biome clean (108 files). The local preview on 8100/5273 was taken down before validation.

### P4.12 Code health pass

- **Refund state has one source:** the order detail owns the `GET /orders/{id}/refund-requests` query and passes the rows to `RefundPanel`; the under-review notice reads the newest request's `created_at`, and the timeline derivation is deleted. The request row is the record (status, reason, timestamp); the outbox timeline is the notification history. No backend field was needed.
- **One error path:** new `frontend/src/lib/errors.ts` (`apiDetail`, `errorMessage`) replaces four local `errorDetail` helpers and three hand-rolled ternaries; `handleError` and `QueryState` delegate with their existing fallback copy.
- **One mutation path:** new `frontend/src/hooks/useAppMutation.ts` owns invalidate + success toast + error reporting, with `onError` for inline alerts. Eleven components converted; `invalidateQueries` call sites fell from 23 in 22 files to 15 in 13. `Admin/OrdersTable` and `Admin/EditProduct` keep `useMutation` because they route a server detail inline and everything else to a toast — both now use the shared helpers, and the exception is recorded.
- **Spec helpers live in `tests/utils/shop.ts`:** `addFromDetail`, `selectOrCreateAddress` and `paidOrderFor` moved there; the five local copies are deleted.
- **`CODE-HEALTH.md`** lands at the repo root with the inventory, the before/after table, five rules and the deliberate exceptions.
- **Zero behaviour change:** backend **465 passed**; browser **121 passed / 4 failed**, exactly `admin.spec.ts` 21/45/69/99 — identical to before. No backend change, no migration, no new dependency; `git diff --stat -- backend/` is empty.

### P5.1 Purchase-verified reviews

- **New `review` table** (migration `e5b2d84c1a37`): one review per order item enforced by the unique index `uq_review_order_item_id`, plus `product_id`/`user_id` FKs, rating 1–5 and body 1–2000 CHECKs, and the moderation fields `hidden_at`/`hidden_by_user_id`/`hidden_reason` with a CHECK that a hidden row carries a reason. The premise that a Review table already existed was false: no model and no migration were present.
- **Delivered-only:** a review is accepted only when the order is `delivered`; `pending`, `paid`, `shipped` and `cancelled` answer 409, because a shipped order can still arrive damaged or be returned and reviewing at shipped would rate something unused.
- **Ownership and uniqueness:** the order item must belong to the caller (404 otherwise); a second review answers 409 from the unique constraint, and the service inspects the constraint name so an unrelated FK failure is never reported as “already reviewed”.
- **Public pages:** `GET /products/{slug}` returns `ProductDetailPublic` with `rating_average` and `review_count` computed on read over `hidden_at IS NULL` rows, and `GET /products/{slug}/reviews` lists visible reviews. The catalogue list keeps `ProductPublic` untouched, so it neither 500s nor silently claims zero reviews; a test pins that split.
- **Customer and admin:** `POST /reviews`, `PATCH /reviews/{id}`, `GET /reviews/mine` (carrying `order_item_id`); superuser-only `PATCH /admin/reviews/{id}/hide` (reason required, audited as `review_hidden`) and `/unhide` (`review_unhidden`). No outbox event: the outbox is the order lifecycle, not catalogue content.
- **Semantics recorded:** a refund after delivery does not retract a review; an edit of a hidden review keeps it hidden; rating aggregates are read-time (a scaling limitation to revisit with a counter if volume grows), and the header/list two-read split is accepted without a cache.
- **Product deletion guidance** now names reviews alongside orders and stock history, since a review blocks deletion too.
- **Validation:** `bash backend/scripts/test-isolated.sh` → **488 passed** (465 + 23); `--migration-check` applies `e5b2d84c1a37` then reports *No new upgrade operations detected* with a clean cycle; `uv run bash scripts/lint.sh` clean (72 files); client regenerated; `bunx tsc` and `bunx biome check src tests` clean; `tests/reviews.spec.ts` **4 passed** (3 cases + setup); full suite **126 passed, 4 failed**, exactly `admin.spec.ts` 21/45/69/99.

### P5.2 Authorization and validation audit

- **Verdict: the authorization layering is sound.** Every shop resource returns 404 for another user's id (never 403 with existence), every admin router is gated once at router level by `get_current_active_superuser`, and every path id is resolved through an owner check or a locked lookup. The one existence leak found is the template-owned `/items` handler (403 for a foreign existing item), recorded as flagged-not-fixed.
- **Validation was already layered correctly:** quantities, prices, ratings, body/reason lengths, coupon shape, country codes, pagination bounds and the idempotency header are schema-level; stock at checkout, ownership, transitions and refund amounts are re-checked in services. No mass assignment, no stale superuser claim, no string-built SQL, no nested foreign rows and no secrets in audit rows were found.
- **Four shape gaps found and three fixed:** whitespace-only review bodies (create **and** edit) were stripped by the service and then violated the DB CHECK as a 500; whitespace-only moderation reasons were stored as `""` (reviews strip) or verbatim spaces (refunds do not strip) and audited; and `GET /reviews/mine` was unbounded. All three are now schema-validated (422, nothing written) or paginated. The fourth finding, a zero stock delta, was **dropped**: `StockAdjustmentCreate` already rejects zero and an existing test asserts 422 — the audit grep had been too shallow, which is recorded as the lesson.
- **Executable audit:** `backend/tests/security/test_authorization_matrix.py` asserts 404 for foreign ids across customer resources, 401/403 across admin routes, and no mutation on a foreign admin action; it deliberately excludes the template `/items` route and runs only through the isolated runner.
- **Probes:** `/users/me` cannot escalate (`is_superuser` ignored), and a deactivated user's live token is rejected with 400.
- **Flagged, not fixed:** G5 (the `/items` 403 existence leak — the one existence leak found) and G6 (`utils.send_email` logging the SMTP response body) stay in template code because changing them alters template semantics and its tests.
- **Intentional drift recorded:** `GET /reviews/mine` gained `skip`/`limit` as optional query parameters; the committed client is not regenerated, so it does not know them until a later pass.
- **Validation:** backend **488 → 524 passed**; `--migration-check` reports *No new upgrade operations detected*; backend lint clean (72 files); full browser suite **126 passed / 4 failed**, exactly `admin.spec.ts` 21/45/69/99, unchanged; tsc and biome clean; no migration, dependency or frontend change.

### P5.3 Complete seed data and end-to-end flows

- **Coupons move into the seed:** `seed.py` creates `E2E10` and `WELCOME10` by unique code (idempotent, add-only) and reports coupon counts, so `scripts/e2e-disposable.sh` no longer creates `E2E10` ad hoc. The seed stays add-only: it never updates or deletes, which is why it is safe against a hand-used `_test_` database.
- **Opt-in demo dataset:** `backend/scripts/seed_demo.py` builds a labelled demo set by running the real services (`begin_order`, provider + webhook settlement, ship/deliver, review, refund saga, customer cancellation): `demo@example.com`, a delivered order with two `[demo]` reviews, a refunded order, a cancelled order. Reviews carry a `[demo]` body prefix and the API derives a `demo` flag that the product page renders as a **Demo review** badge; the demo customer displays as `Demo` because the public author is the first token of the name. The order timeline shows only event types, so an order-level demo label is intentionally not visible there.
- **Reset is the only destructive path, and it is contained:** `seed_demo.py --reset` restocks what the demo consumed by writing compensating `demo_reset` movements (append-only ledger, no silent quantity edits), deletes demo rows by entity identity including the actor-less `order_paid` audit row, never deletes catalogue products, leaves hand-made rows untouched, refuses anything that is not `_test_` or `app_demo`, and refuses a partial demo set without `--reset`. Each of those is tested.
- **Cross-role flow spec:** `frontend/tests/shop-flow.spec.ts` runs purchase → ship → deliver → review → refund request → approval and asserts the six-entry timeline in order plus the surviving review and aggregate — the one gap the coverage audit found.
- **Validation:** backend **524 → 529 passed**; `--migration-check` reports *No new upgrade operations detected* (head `e5b2d84c1a37`, no migration needed); backend lint clean (72 files); client regenerated for the new `ReviewPublic.demo` field; full browser suite **127 passed / 4 failed**, exactly `admin.spec.ts` 21/45/69/99; tsc and biome clean.

### P5.4 CI and documentation

- **CI:** `.github/workflows/shop-ci.yml` chains backend lint/types and the documentation checks, then the isolated backend suite and the frontend types/lint/build, then the browser suite on the disposable stack. PostgreSQL and Mailpit come from the repository's Compose services with non-secret placeholder interpolation; nothing runs `docker compose down -v` and the banned scripts are never invoked. The template's `test-backend.yml` and `playwright.yml` were removed (they ran the banned pattern and targeted `master`).
- **The gate:** `scripts/baseline.json` plus `scripts/check-baseline.py` compare sets, not counts — the exact set of files with per-file test counts, the exact failing set by file/line/title, and the report totals against its contents. The suite step is allowed to exit non-zero (the accepted failures) and the checker owns the verdict; it fails on a missing/empty/unparseable report, a load error, a skipped file, a new failure, a flaky test, or an accepted failure that has started passing ("retire it from scripts/baseline.json"). Measured, not assumed: `CI=true` alone (workers 1, retries 2) yields `130 passed, 1 flaky` and exit 0, so the gated run pins `--workers=8 --retries=0`, which reproduces `127 passed, 4 failed`.
- **Documentation:** `README.md` now lets a stranger run the app and the checks, states what the project is not (mock payments, learning sandbox, simulated reviews), publishes the asserted baseline with the accepted failures and labels their cause **unverified**, links `notes/` for limits, and says the template's test workflows are gone on purpose. The banned scripts are named near the top of the README and each banned script prints a warning header. The README's numbers are asserted by the `docs` check against `scripts/baseline.json` (last true 2026-12-04).
- **Validation:** backend **529 passed**, gate 0; `--migration-check` reports *No new upgrade operations detected* at `e5b2d84c1a37`; backend lint clean (72 files); `tsc`, `biome check` and `bun run build` clean; browser **127 passed / 4 failed** at the gated flags; checker self-check 12/12. The gated command locally exited 1, wrote the report, and the gate returned 0; injected faults and a missing report each returned 1 with the expected message.
- **Honest gaps:** the workflow itself has not run on GitHub yet (no local runner, no dependency additions); coverage is no longer gated (the retired template workflow enforced 90 %); only Linux + Chromium are exercised; the docs check asserts presence, not the truth of the prose; `test-docker-compose.yml` remains and still runs `docker compose down -v` on pull requests (template housekeeping, reported, out of scope).

## Open assumptions and next steps

## Open assumptions and next steps

## Open assumptions and next steps

## Open assumptions and next steps

- The four admin failures may be specific to dev-mode cross-origin serving. Confirm against the template's supported same-origin path before using admin screens as a regression baseline.
- `.env.example` still lacks `FASTAPI_ENV` and the other settings listed above; editing the template file is a separate, reviewable task.
- No shop branch and no commit were created for Phase 0.
- Shop implementation has started: P1.1 added the Category/Product tables and migration; P1.2 added the public read endpoints; P1.3 added superuser-only admin CRUD; P1.4 added the append-only stock ledger and adjustment endpoint; P1.5 added the deterministic catalogue seed; P1.6 regenerated the client and added the storefront and admin product table, changing the navigation contract so `/` is the shop and the dashboard lives at `/dashboard`. Phase 2 has started: P2.1/P2.2 added addresses, carts, cart items and coupons with owner-scoped endpoints, and deferred coupon reservation to Phase 3 checkout. Phase 3 has started: P3.1 added the payment-provider boundary, its mock and the payment/webhook tables, with the provider deliberately called outside any database transaction; P3.2 added orders, checkout with the reserve/pay/settle split, idempotent retries that resume payment, and the deferred payment FK, leaving the cart open until P3.3 closes it on payment confirmation; P3.3 added the signed, replay-safe payment webhook that marks orders paid, converts the cart, cancels on failure, and refunds late payments with an audit row; P3.4 added the 15-minute pending-order expiry command and its Compose worker, with the webhook and expiry serialized by row locks so the final state is always consistent; P3.5 regenerated the client and completed the browser flow (add to cart, cart, checkout, confirmation) with the declared `GET /orders/{id}` read route; P3.6 closed the last gap in that flow by having the mock provider deliver its own signed webhook after the checkout commits, so the success card ends on `paid` and the declined card on `cancelled` without a manual step; P3.7 made the cart and checkout honest about what blocks them (stock-capped quantities and a “Before you can pay” list of every unmet condition); P3.8 made the product detail page cart-aware, so it subtracts what is already in the cart from the available stock and refuses to add more. Phase 4 has started: P4.1 extracted the order-status transition table into the pure `app/orders/state.py`, routed the webhook, expiry and checkout cancellation paths through it, and derived the `ck_order_status` CHECK from the same tuple without a migration. P4.2 added the transactional outbox and audit retrofit: `outbox_event` with an ordering-only sequence, add-only writers that share the caller's transaction, and `order_created`/`order_paid`/`order_cancelled` events on the paths that exist today. P4.3 added the customer order API: an owner-scoped paginated list, a detail view with an outbox-derived timeline, and pending-only self-service cancellation that restocks and publishes `order_cancelled` with reason `customer`. P4.4 added the superuser-only admin surface: order list with a status filter, ship/deliver/cancel with `order_shipped`/`order_delivered` published for the first time, plus read-only audit and outbox event feeds. P4.5 added retryable full refunds: the `refund_request` table (one active request per order), customer requests from paid/shipped/delivered, and a superuser approval saga keyed on the request id with a durable `approving` state, a closed-set error code and rejection that restores the stored previous status; admin cancellation of a settled paid order now points at the refund flow. P4.6a regenerated the client and added the admin screens: an orders table with status filter and legal-transition actions, a refund queue with approve/retry and a required-reason rejection dialog, and an audit/outbox event feed. P4.7 completed the admin catalogue surface: an edit dialog for name, description, price, category, image URL and the active flag, a pessimistic deactivate/reactivate toggle, and delete with 409 guidance that suggests deactivation for referenced products. P4.8 stopped the admin lists jumping back to page one: the shared DataTable accepts controlled URL-backed pagination with `autoResetPageIndex` disabled, and the products, orders and events screens hold their page (and the orders status filter) in the URL, resetting on filter changes and clamping out-of-range pages. P4.9 completed the public catalogue's pagination: URL-owned page size, a clamp through the API count so a stale deep link never renders an empty grid, and a regression test for the filter reset that already worked. P4.6b closed the customer UI: an orders list with URL pagination, an order detail with the timeline and totals, a confirmed pending-only Cancel and a refund panel, plus the one owner-scoped refund read (`GET /orders/{id}/refund-requests`) that lets a customer see their request state and rejection reason. P4.10 closed the refund loop: under-review signposting on the list and detail, customer withdrawal of a request that is still under review with a `refund_withdrawn` event, and a two-request cap with explicit rejection recourse. P4.11 made the browser suite deterministic: specs own their shopper, products and stock through a shared helper (the shared superuser cart was being emptied by any spec's payment settle), assertions no longer hard-code page totals, and the full suite passes 121/4 at default workers (only the four accepted admin.spec.ts cases) and 124/1 serially. P4.12 was a readability pass: one refund source on the order detail, one error helper, one mutation helper (11 components), spec helpers consolidated into `tests/utils/shop.ts`, and `CODE-HEALTH.md` recording the rules — with both suites unchanged (465 backend, 121/4 browser). Phase 5 has started: P5.1 added purchase-verified reviews (delivered-only, one per order item by unique index, read-time aggregates over visible reviews, customer edit, admin soft hide with a reason), growing the suites to 488 backend and 126 passed / 4 accepted browser. P5.2 audited every route's authorization and validation layering (sound; the only existence leak is the template `/items` handler, flagged), fixed three whitespace/pagination gaps at schema level, and added an executable authorization matrix. P5.3 completed the seed (coupons plus a labelled, opt-in demo dataset built by the real services and reset by one contained, guarded command) and added the cross-role flow spec that asserts the order timeline across shopper and admin actions. P5.4 added CI that runs the project's own safe runners (Compose Postgres, no destructive scripts, build-once preview for the browser suite), a set-based baseline gate that treats an accepted failure which stops failing as a failure, a README a stranger can follow with its numbers asserted, and visibly labelled bans on the destructive template scripts; the template's test workflows were retired.
