# Architecture — FastAPI-Learn

**Status:** Living document, formerly a Phase 0 stub. Section 1 is source-verified at commit `a8a689a` plus the Phase 1 additions listed under "Implemented shop additions". Section 2 is still a plan, not implemented code.
**Last updated:** 2026-12-02
**Related:** `SHOP-PLAN.md` (product brief), `PBIs-shop.md` (backlog), `PROGRESS.md` (baseline results), `LOCAL-STARTUP.md` (local setup).

## 1. Current template (verified)

The repository is the full-stack FastAPI template with its `User` + `Item` example, plus learning notes and the first Phase 1 shop additions.

### Request path (browser)

```
Browser
  └── Vite dev server (frontend/, port 5173 by default)
        └── React 19 + TanStack Router file routes (frontend/src/routes)
              └── TanStack Query hooks
                    └── generated client (frontend/src/client, @hey-api/openapi-ts)
                          └── axios instance, baseURL = import.meta.env.VITE_API_URL
```

`frontend/src/main.tsx` builds the axios client with `baseURL: import.meta.env.VITE_API_URL ?? ""`; an empty base URL means "same origin as the page", which is how the Compose deployment serves frontend and API together.

### Request path (backend)

```
HTTP request
  └── FastAPI app (backend/app/main.py)
        ├── CORSMiddleware, allow_origins = [settings.FRONTEND_HOST]   (default http://localhost:5173)
        ├── api_router under settings.API_V1_STR = "/api/v1"           (backend/app/api/main.py)
        │     ├── login.py      /login/*            (JWT issuance)
        │     ├── users.py      /users/*            (self-service + admin user management)
        │     ├── utils.py      /utils/health-check/
        │     ├── items.py      /items/*            (template example resource)
        │     └── private.py    /private/*          (only when FASTAPI_ENV == "development")
        └── app.frontend("/", directory=backend/app/frontend)   (serves a built frontend, if present)
```

Route handlers depend on `backend/app/api/deps.py` (session, current user, current active superuser). Request bodies and responses are Pydantic/SQLModel schemas defined alongside the models in `backend/app/models.py`.

### Persistence path

```
Route handler
  └── backend/app/crud.py (pure functions: get/create/update/authenticate)
        └── SQLModel Session (backend/app/core/db.py, lazy engine singleton)
              └── SQLAlchemy 2.x + psycopg 3
                    └── PostgreSQL (DATABASE_URL)
```

- Models: `User` (UUID primary key, unique `email`, `is_superuser`, `hashed_password`, `created_at`, cascade-deleted `items`) and `Item` (`title`, `description`, `owner_id`). Table names come from the class names.
- Migrations: Alembic, scripts in `backend/app/alembic/versions/`, five revisions from `e2412789c190` (initial models) to `fe56fa70289e` (`created_at` columns). Alembic reads its URL from `settings.DATABASE_URL` (`backend/app/alembic/env.py`), so an environment-variable override redirects migrations.
- Startup data: `backend/app/initial_data.py` calls `init_db`, which creates the first superuser (and the test user) if missing. It assumes the schema already exists.

### Cross-cutting configuration

- `backend/app/core/config.py` is a pydantic-settings `Settings` that loads `../.env` and gives precedence to real environment variables. It requires `SECRET_KEY`, `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD`, `DATABASE_URL`, `PROJECT_NAME`, and refuses the `changethis` placeholders unless `FASTAPI_ENV == "development"`.
- `backend/app/core/security.py` handles password hashing and JWT creation/verification (`ACCESS_TOKEN_EXPIRE_MINUTES`, 8 days by default).
- Email is optional and driven by `SMTP_HOST` + `EMAILS_FROM_EMAIL`; Mailpit captures it locally (`compose.override.yml`).
- Sentry initialises only when `SENTRY_DSN` is set and the environment is not `development`.

### Runtime topology (Compose)

| Service | Image / build | Notes |
|---|---|---|
| `db` | `postgres:18` | Database `app`, volume `app-db-data`; host port 5432 from `compose.override.yml` |
| `mailpit` | `axllent/mailpit` | UI 8025, SMTP 1025 (override only) |
| `backend` | `backend/Dockerfile` | FastAPI on 8000, `FASTAPI_ENV=development` in the override |
| `proxy` | `traefik:v3.7` | Routes by `DOMAIN`, dashboard 8090 (override) |
| `adminer` | `adminer` | Database UI on 8080 |
| `playwright` | `frontend/Dockerfile.playwright` | Targets the Compose backend and the `app` database (override only) |

`compose.deploy.yml` is the deployment variant; `compose.yml` + `compose.override.yml` are the local-development pair.

### Tests

- Backend: pytest under `backend/tests/` (API routes, CRUD, utilities). `backend/tests/conftest.py` uses the application engine and **deletes `Item` and `User` rows on teardown**, which is why tests must only run through `backend/scripts/test-isolated.sh`.
- Frontend: Playwright specs under `frontend/tests/`, with an `auth.setup.ts` project that logs in using `FIRST_SUPERUSER` from the root `.env`, and Mailpit helpers for reset-password flows.

### Implemented shop additions (Phase 1 so far)

- **Tables (P1.1, migration `b7d41c9f2a3e`):** `category` and `product` in `backend/app/catalog/models.py`. UUID keys generated in Python, unique slug indexes, `product.category_id → category.id` and `category.parent_id → category.id` both `ON DELETE RESTRICT`, CHECK constraints for non-negative price/stock and EUR-only currency, non-null timestamptz columns. `backend/app/alembic/env.py` imports `app.catalog.models` so Alembic sees the metadata.
- **Public read API (P1.2):** `backend/app/api/routes/catalog.py` mounted at `/api/v1` serves `GET /categories`, `GET /products` (category slug, price range, tri-state stock, literal `ILIKE` text search, whitelisted sort with `id` tie-break, `skip`/`limit`, filtered total count) and `GET /products/{slug}` (404 for unknown or inactive). Response schemas live in `backend/app/catalog/schemas.py` and expose no internal flags.
- **Admin CRUD API (P1.3):** `backend/app/api/routes/admin_catalog.py` serves `POST`/`PUT`/`DELETE` on `/admin/categories` and `/admin/products`, protected by a router-level superuser dependency. Validation is in non-table schemas (`CategoryCreate`/`ProductCreate` and their update variants); conflicts return 409, invalid references and nesting violations 400, missing rows 404. Deletes never cascade: a category still holding products or children is refused with 409. There is no admin read/list endpoint yet.
- **Stock ledger (P1.4, migration `c4e5d6f7a8b9`):** append-only `stock_movement` table (`product_id` FK `RESTRICT`, `delta` CHECK `<> 0`, `reason`, nullable `order_id` with no FK yet, `created_at`, no `updated_at`) written by `POST /admin/products/{product_id}/stock`. The handler performs one guarded `UPDATE … RETURNING` (`stock_qty + delta >= 0`) and the ledger insert in the same transaction, so concurrent adjustments cannot drive stock negative and a refused adjustment writes nothing.
- **Seed (P1.5):** `backend/scripts/seed.py` builds a deterministic catalogue (6 categories, 30 products, 80–200 word descriptions, three intentionally incomplete specs) without Faker and inserts it idempotently by slug, writing one `opening_stock` movement per newly created product with positive stock. It refuses any database whose name does not contain `_test_`.
- **Storefront and admin UI (P1.6):** the openapi-ts client and the router's `frontend/src/routeTree.gen.ts` are generated, never hand-edited. Public routes under a pathless `_storefront` layout serve `/` (hero, categories, featured products), `/products` (URL-encoded category, price, in-stock, search, sort and pagination) and `/products/$slug`. `/` is the public shop; the authenticated dashboard lives at `/dashboard`, and superusers get `/admin/products` (product table plus add-product and stock-adjustment dialogs) beside `/admin`. Every data screen renders loading, empty and error states through `frontend/src/components/Common/QueryState.tsx`.
- **Disposable browser validation (P1.6):** `scripts/e2e-disposable.sh` creates `app_e2e_test_p16`, migrates, runs `initial_data.py` and the seed, serves the backend on `:8100` and Vite on `:5273`, runs Playwright and then drops the database, so browser checks never touch the lab stack.
- **Cart and checkout foundations (P2.1/P2.2):** `backend/app/shop/` holds `Address`, `Coupon`, `Cart` and `CartItem` (migration `d9f2a7c41e58`); `backend/app/api/routes/addresses.py` serves owner-scoped address CRUD and `backend/app/api/routes/cart.py` serves `GET /cart`, cart item add/update/remove and coupon apply/remove. One open cart per user is a partial unique index, `GET /cart` never creates a row, cart prices are informational (not frozen), stock is advisory, and a coupon is attached to the cart without reserving a use: the guarded `reserve_coupon_use` helper in `backend/app/shop/coupons.py` is called only by Phase 3 checkout. Money arithmetic lives in the pure module `backend/app/shop/pricing.py`.
- **Payment boundary (P3.1):** `backend/app/payments/` holds the `PaymentProvider` protocol (`create_payment`, `confirm`, `refund_payment`), the deterministic `MockPaymentProvider`, and the `payment`/`processed_webhook_event` tables (migration `e3b8c5d92f16`). **Design rule:** the provider is never called while a database transaction is open — checkout commits first, calls the provider, then persists in a new transaction. The rule is enforced structurally: `base.py`, `mock.py` and `__init__.py` import no database or ORM code, and `backend/tests/payments/test_boundary.py` checks their import graph. `payment.order_id` gained its order foreign key in P3.2.
- **Order and checkout (P3.2):** `backend/app/orders/` holds `Order` and `OrderItem` (migration `f5a1d7e38b24`, which also adds the deferred `payment.order_id` FK) and the checkout service; `POST /api/v1/checkout` reserves in transaction 1 (`SELECT … FOR UPDATE` on the cart's product rows in ascending id order, server-side totals, stock decrements with `order_reserved` movements, atomic coupon reservation), calls the provider outside any transaction, then settles in transaction 2 (persist the payment, or cancel with restock and coupon release and return 502). Totals are integer cents with `total = subtotal − discount + shipping`, flat 495 shipping waived at a discounted subtotal of 5 000. `Idempotency-Key` is unique per user; a same-key retry replays the order or resumes payment creation for a pending order without one. The cart stays open until P3.3 confirms payment and closes it, which is why a second checkout with a different key can duplicate a pending order in the meantime.
- **Payment webhooks (P3.3):** `POST /api/v1/webhooks/payments` verifies an HMAC-SHA256 signature over the raw body (`app/payments/signatures.py`, public `MOCK_WEBHOOK_SECRET`, no auth dependency — the signature is the authentication). The handler verifies, reads payment and order, ends the read transaction, calls the provider `confirm` (and `refund_payment` for a late success) outside any transaction, then settles in one write transaction: the `processed_webhook_event` marker first (unique gate), then payment/order status, cart conversion on paid, `apply_cancellation` on failure, and a `late_payment_refunded` row in the new `audit_log` table (migration `a7c4e9d15f32`). `audit_log` arrives here earlier than its planned P4.2 phase because the late refund needs an audit row; P4.2 extends it. Order state handling is three explicit local guards until P4.1's state machine.
- **Order expiry (P3.4):** `backend/app/orders/expiry.py` cancels pending orders older than 15 minutes in per-order transactions that lock the order row (`SELECT … FOR UPDATE`) and recheck its status, reusing `apply_cancellation` and writing an `order_expired` audit row; the cart is left open so the customer can retry. A `expiry-worker` service in the base `compose.yml` runs `python -m app.orders.expiry` every 60 seconds. The payment webhook locks the order row in its write phase and refunds-then-retries once if it discovers a cancellation, so expiry and payment cannot both win.
- **Cart and checkout UI (P3.5):** the openapi-ts client is regenerated again (cart, checkout, addresses, orders) and the browser flow is complete: add to cart on the product detail page, `/cart` with quantity edits, coupon apply/remove and totals, `/checkout` with address selection or creation, a client-side shipping estimate, one Idempotency-Key per attempt and 409/502 handling, and `/orders/$id/confirmation` loading the order through the declared `GET /api/v1/orders/{order_id}` owner-scoped read route. The header shows the server cart count. `scripts/e2e-disposable.sh` also creates an `E2E10` coupon for the cart spec, and the two cart/checkout specs run with one worker because they share a server-side cart.
- **Mock provider self-callback (P3.6):** after checkout's transaction 2 commits, `POST /api/v1/checkout` asks the provider to deliver its own signed webhook (`deliver_confirmation_if_supported`, an optional provider capability), which the existing payment-webhook route settles — `paid` with the cart converted for the success card, `cancelled` with restock and coupon release for the declined card. The event id is deterministic (`mockevt_<payment_reference>`) so duplicates are replay-marked, the transport is stdlib with a 5 s timeout and no database imports (`backend/app/payments/callbacks.py`), a failed delivery is logged and leaves the order pending for the expiry worker, and the target comes from the `MOCK_PAYMENT_WEBHOOK_URL` setting (localhost default, empty disables, mock-only). Delivery is synchronous after commit, trading up to 5 s of latency for deterministic behaviour.
- **Transactional outbox and audit (P4.2):** `backend/app/outbox/` holds `OutboxEvent` (UUID id, bigint identity `sequence`, `event_type`, `entity`/`entity_id`, JSONB `payload`, `created_at`) and `record_outbox_event`, which adds to the caller's session and never commits, exactly like `record_audit`. Checkout publishes `order_created`, the webhook paid branch publishes `order_paid` after its lock/recheck, and `apply_cancellation` publishes `order_cancelled` with a required `reason` (`payment_failure` or `expiry` today; `customer`/`admin` reserved), so an injected failure rolls back business state, audit row and event together. `order_shipped`, `order_delivered` and the refund events are declared for P4.4/P4.5 but unpublished. The `sequence` column is an ordering aid only: it can gap on rollback and commit order can differ from sequence order, so it must never be used as a loss-free consumer cursor; there is no consumer in this MVP.
- **Refund loop closure (P4.10):** a `refund_requested` order reads "Refund under review" on the badge, carries a row note in the orders list and a dated alert on the detail page (from the newest `refund_requested` timeline entry). Customers can withdraw a request that is still `requested` (`POST /orders/{order_id}/refund-requests/{request_id}/withdraw`), which restores the stored `previous_order_status` and publishes `refund_withdrawn`; `approving`/`approved`/`rejected`/`withdrawn` answer 409 because approval may already be moving money. A rejected request shows its reason plus an explicit "you can request a new refund", and the server caps an order at two refund requests counting withdrawn and rejected attempts (withdrawal does not reset it); beyond the cap the remedy is out-of-band support. Migration `d7a1c4e83b56` adds the `withdrawn` value to `ck_refund_request_status` and the model derives the CHECK from `REFUND_STATUSES`.
- **Customer order UI (P4.6b):** `/orders` lists the signed-in shopper's orders (status badge, total, date) with the URL-driven page and a step-back clamp because the orders API returns no total; `/orders/{id}` renders line items, totals, coupon, shipping address, the outbox-derived timeline, a confirmed `Cancel order` for pending orders only (409 surfaced inline) and a refund panel. The panel reads the new owner-scoped `GET /api/v1/orders/{order_id}/refund-requests`, offers `Request refund` only for paid/shipped/delivered orders with no active request, and shows the current state plus the rejection reason. The storefront header gained an Orders link. The new read reuses `RefundRequestPublic`, so no migration or schema change was needed; the client was regenerated for the new method.
- **Storefront catalogue pagination (P4.9):** `/products` owns `page` and `pageSize` (12/24/48, default 12) in `validateSearch`, uses the API `count` to clamp an out-of-range page to the last real page with a `replace` navigation, and resets to page one on filter and page-size changes. `ProductResults` reports its page count to the route only once the query has data, so the transient empty state of the next page no longer clamps back to page one. The grid keeps its own pager; the shared `DataTable` is not mounted because the catalogue is not a table.
- **Admin list position (P4.8):** `DataTable` accepts optional controlled pagination (`pagination` + `onPaginationChange`) and disables `autoResetPageIndex` only when controlled, so its uncontrolled default is unchanged for other callers. The admin products, orders and events routes hold their page in `validateSearch`, so a mutation no longer resets the list; the orders route maps page to `skip = (page − 1) × 50`, resets to page one when the status filter changes, and steps back when a server page comes back empty because the admin API exposes no total. Out-of-range pages clamp to the last page (products computes it from the loaded rows). The refunds screen does not paginate and is excluded; the storefront product filter has the same latent page-reset issue and remains a follow-up.
- **Admin product control (P4.7):** the admin products table offers an Edit dialog (name, description, price, category, image URL, active flag; the slug is read-only because changing it would break public URLs and there is no redirect layer), a pessimistic Deactivate/Reactivate toggle that flips `is_active` through the same update endpoint, and a Delete confirm dialog that renders the API's 409 for a referenced product as plain-language guidance with a **Deactivate instead** action. Add Product and Adjust stock are unchanged; deactivation is the primary withdrawal path because the storefront filters `is_active` while orders and stock movements keep deletion restricted.
- **Admin screens (P4.6a):** the openapi-ts client is regenerated (never hand-edited) so `AdminOrdersService`, `AdminRefundsService` and `AdminEventsService` are typed, and three screens live under the superuser-guarded dashboard layout: `/admin/orders` (status filter, pagination, Ship/Deliver/Cancel only for legal predecessors, inline 409 detail), `/admin/refunds` (status tabs, Approve/Retry, Reject through a required-reason dialog, 502 message) and `/admin/events` (audit and outbox tabs with filters). Sidebar entries are superuser-only. The OpenAPI dump used for generation requires `FASTAPI_ENV=development` because importing `app.main` otherwise fails on the missing static frontend directory.
- **Retryable refunds (P4.5):** `backend/app/refunds/` holds `RefundRequest` (migration `c3d9e5f14a28`, partial unique index for one active request per order) with statuses `requested → approving → approved|rejected`. Customers request a full refund of a paid, shipped or delivered order (`POST /orders/{id}/refund-requests`), storing the previous status and the full payment amount. Admin approval (`POST /admin/refund-requests/{id}/approve`) is a saga: one short transaction records the admin and sets `approving`, `refund_payment` runs with no transaction open using `refund_request.id` as the provider idempotency key, and a second transaction marks the request approved, the payment refunded and the order refunded while publishing `refund_approved`; a provider failure keeps `approving` with a closed-set `last_error` so the admin can retry, and `already_refunded` counts as success. Rejection restores the stored `previous_order_status` and publishes `refund_rejected`. Admin cancellation of a paid order with a settled payment now answers 409 and points at the refund flow, closing P4.4's recorded gap. Refunds are full only; there is no restocking and no returns.
- **Admin fulfilment and event feeds (P4.4):** `backend/app/orders/fulfilment.py` moves a paid order to shipped, a shipped order to delivered, and cancels a paid order (`apply_cancellation(reason="admin")` restocks, releases the coupon and publishes `order_cancelled`); each transition consults the state machine, writes one audit row and one outbox event with `action == event_type`, and `order_shipped`/`order_delivered` are published for the first time. `backend/app/api/routes/admin_orders.py` serves the superuser-only list (validated status filter, pagination) and the three actions under a router-level `get_current_active_superuser` dependency with `SELECT ... FOR UPDATE`; `backend/app/api/routes/admin_events.py` serves read-only `/admin/audit` and `/admin/events` feeds. Admin cancellation from `paid` does **not** refund yet: the audit row records `payment_status` so the gap is visible until P4.5 attaches the refund.
- **Customer order API (P4.3):** `backend/app/api/routes/orders.py` serves `GET /orders` (owner-scoped, newest first, `skip`/`limit` with the catalogue bounds), `GET /orders/{id}` (404 for a foreign order, never 403) with an additive `timeline` built in `backend/app/orders/history.py` from the order's outbox rows, and `POST /orders/{id}/cancel`, which locks the row, refuses anything but a pending order with 409, and reuses `cancel_order(reason=customer)` so restock, coupon release, audit row and `order_cancelled` event land together. Cancelling a paid order is deliberately not a customer action: it is admin cancellation plus a refund (P4.4/P4.5). A repeat cancel answers 409.
- **Order state machine (P4.1):** `backend/app/orders/state.py` is the pure, I/O-free authority on order status transitions (`pending → paid | cancelled`; `paid → shipped | cancelled | refund_requested`; `shipped → delivered | refund_requested`; `delivered → refund_requested`; `refund_requested → refunded` or back to a stored previous status in `{paid, shipped, delivered}`; `cancelled`/`refunded` terminal). `InvalidTransition` subclasses `CheckoutConflict`, so forbidden moves reach the existing 409 mapping; `apply_cancellation` validates before mutating; `models.py` re-exports the statuses and derives `ck_order_status` from `ORDER_STATUSES`; and which state a caller will act on (for example the webhook settling only pending orders) stays caller policy.
- **Cart-aware product page (P3.8):** the product detail page reads the signed-in user's cart (shared `["cart"]` query, disabled when anonymous) and subtracts this product's line from its stock, so **Add to cart** disables once everything available is in the cart and shows either "Out of stock." or "All available stock is already in your cart." with a cart link. A quantity stepper capped at the remaining stock lets one add reach the ceiling. An existing over-stock line is never rewritten; stock stays advisory at cart time and authoritative at checkout, and the API contract is unchanged.
- **Checkout blockers (P3.7):** the cart stepper caps new quantities at `min(99, stock_qty)` without rewriting an existing over-stock line, and `/checkout` renders a “Before you can pay” alert above the pay button listing every unmet condition (address, 16-digit card with the count entered, each line over stock with its available quantity, empty cart); stock conflicts are destructive and link back to the cart. The condition is part of the submit gate, so the button and the explanation cannot disagree. UI-only change: the API contract is unchanged.
- **Not implemented yet:** refunds, reviews, audit for other transitions, outbox, and admin list reads beyond the product table.

### Licence

MIT, Copyright (c) 2019 Sebastián Ramírez (`LICENSE`). The notice must be preserved in derived work.

## 2. Planned shop architecture (not implemented)

Taken from `SHOP-PLAN.md`. The catalogue reads exist (see above); everything else below is design intent only.

- **Backend modules** under `backend/app/api/routes/` (prefix `/api/v1`), one router per area: catalogue, cart, checkout, orders (+ state machine), refunds, reviews, admin, payments (provider interface + mock), audit.
- **New tables** extending the untouched `User`: `Category`, `Product`, `Address`, `Cart`, `CartItem`, `Coupon`, `Order`, `OrderItem`, `Payment`, `RefundRequest`, `Review`, `StockMovement`, `AuditLog`, `OutboxEvent`, `ProcessedWebhookEvent`. Money is integer cents with currency `EUR`.
- **Checkout** uses three transactions: locked row check + pending order + stock reservation; provider `create_payment` outside any transaction; signed webhook marks payment/order paid, writes `AuditLog` (and later `OutboxEvent`) in the same transaction.
- **Order state machine:** `pending → paid|cancelled`, `paid → shipped|cancelled`, `shipped → delivered`, `{paid,shipped,delivered} → refund_requested → refunded|previous status`. Invalid transitions return 409.
- **Refund approval saga:** short transaction sets `approving`; provider `refund_payment` outside the transaction; success transaction marks refund/payment/order refunded and records audit + outbox.
- **One extra local runtime service:** a Compose order-expiry worker running `expire_pending_orders` every minute.
- **Frontend:** public storefront routes outside the authenticated layout (`/`, `/products`, `/products/$slug`, `/cart`, `/checkout`, `/orders/$id/confirmation`) plus account routes, with admin screens extending the existing dashboard.
- **Out of scope for the application:** real payments, carriers, multi-currency/language/tenant, variants, marketplace sellers, and any AI runtime (a future AI service is a separate process reading the API and events).

## 3. How to verify this document

- Request path: `backend/app/main.py`, `backend/app/api/main.py`, `backend/app/api/routes/`.
- Persistence: `backend/app/models.py`, `backend/app/crud.py`, `backend/app/core/db.py`, `backend/app/alembic/versions/`.
- Configuration: `backend/app/core/config.py`, `.env.example`.
- Frontend: `frontend/src/main.tsx`, `frontend/src/routes/`, `frontend/src/client/`.
- Topology: `compose.yml`, `compose.override.yml`, `compose.deploy.yml`.
- Baseline results and known failures: `PROGRESS.md`.
