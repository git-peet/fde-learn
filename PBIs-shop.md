# Shop on FastAPI Template — Practical PBI backlog

**Product plan:** [`SHOP-PLAN.md`](SHOP-PLAN.md)
**Workspace:** FastAPI-Learn
**Purpose:** learn Python and database engineering by building a coherent e-commerce application.
**Status:** backlog only. No PBI below authorizes implementation; approve and `/plan` each task separately.

## Working rules

- One PBI at a time. Each gets a learning review, tests, and a commit before the next.
- Explain the request → validation → persistence → response path before adding abstractions.
- One schema migration per PBI; review it before applying it. Never edit an applied migration.
- Backend tests only with `bash backend/scripts/test-isolated.sh`; never use `backend/scripts/test.sh`.
- Browser tests use a disposable database and ports, never the lab application database.
- Do not read, print, or commit `.env` files or real credentials.
- `AgenticLab/` is tooling, not app scope. Do not edit the clean payload as part of this project.
- Phase gates require passing acceptance checks, an updated `PROGRESS.md`, a learning review, and your
  approval before proceeding.
- Five working days is an estimate, not a deadline. Do not collapse learning steps to meet it.

## PBI index

| PBI | Title | Phase | Depends on | Status |
|---|---|---:|---|---|
| P0.1 | Establish the baseline | 0 | — | ready |
| P0.2 | Record product context and architecture | 0 | P0.1 | ready |
| P1.1 | Add Category and Product tables | 1 | P0 | ready |
| P1.2 | Read the public catalogue | 1 | P1.1 | ready |
| P1.3 | Administer categories and products | 1 | P1.2 | ready |
| P1.4 | Record stock adjustments | 1 | P1.1 | ready |
| P1.5 | Seed a small catalogue | 1 | P1.1 | ready |
| P1.6 | Browse products in the storefront | 1 | P1.2, P1.5 | ready |
| P2.1 | Add customer addresses | 2 | P1 | ready |
| P2.2 | Add Cart and CartItem tables | 2 | P1.1 | ready |
| P2.3 | Read and update the server-side cart | 2 | P2.1, P2.2 | ready |
| P2.4 | Add coupons and atomic usage limits | 2 | P2.2 | ready |
| P2.5 | Build the cart UI | 2 | P2.3, P2.4 | ready |
| P3.1 | Define the payment-provider boundary | 3 | P2 | ready |
| P3.2 | Create orders and implement checkout | 3 | P3.1, P2.4 | ready |
| P3.3 | Handle signed, replay-safe payment webhooks | 3 | P3.1, P3.2 | ready |
| P3.4 | Expire pending orders and release reservations | 3 | P3.2 | ready |
| P3.5 | Complete checkout in the browser | 3 | P3.2, P3.3 | ready |
| P4.1 | Implement the order state machine | 4 | P3 | ready |
| P4.2 | Add transactional audit and outbox events | 4 | P4.1 | ready |
| P4.3 | Show customer orders and cancellation | 4 | P4.1 | ready |
| P4.4 | Add admin fulfilment and event screens | 4 | P4.2 | ready |
| P4.5 | Add retryable full refunds | 4 | P4.1, P3.1 | ready |
| P4.6 | Build the refund workflow UI | 4 | P4.5 | ready |
| P5.1 | Add purchase-verified reviews | 5 | P4.1 | ready |
| P5.2 | Harden authorization and validation | 5 | P4 | ready |
| P5.3 | Complete seed data and end-to-end flows | 5 | P4, P5.1 | ready |
| P5.4 | Add CI and document the finished shop | 5 | P5.2, P5.3 | ready |

---

## Phase 0 — Baseline and product context

### P0.1 — Establish the baseline

**Learning outcomes**

- Trace the installed Python and JavaScript toolchains and understand which project file pins each.
- Learn what Docker Compose starts and how the app reaches PostgreSQL.
- Establish the pre-change test/build state so later failures have a comparison point.

**Scope**

- Run the template's documented Compose startup and baseline backend/Playwright tests.
- Record versions, commands, results, and any pre-existing failures in `PROGRESS.md`.
- Read `LOCAL-STARTUP.md`; do not change app source.

**Acceptance**

- Baseline outcomes are recorded, including failures rather than silently fixed.
- No `.env` contents or credentials are displayed or committed.
- No application database is reset or dropped.

### P0.2 — Record product context and architecture

**Learning outcomes**

- Separate a product hypothesis from a verified customer need.
- Map the existing application layers before changing them.

**Scope**

- Create `docs/ARCHITECTURE.md` with the current request/data path and planned shop modules.
- Record the imagined seller/customer, first workflow, and definition of “useful” in `PROGRESS.md`.
- State plainly that feedback is simulated; do not describe it as customer validation.
- Review `LICENSE` and preserve its notice.

**Acceptance**

- Existing template architecture is distinguished from proposed shop architecture.
- Open assumptions and repo differences are listed.

**Phase 0 gate:** P0.1 and P0.2 complete; baseline tests/results recorded; human approves Phase 1.

---

## Phase 1 — Catalogue

### P1.1 — Add Category and Product tables

**Learning outcomes:** SQLModel table vs API schema; UUID primary keys; foreign keys; Alembic migration
review; nullable and bounded string fields.

**Scope:** Category (one nesting level) and Product with integer-cent price, EUR currency, active flag,
category link, description, image URL, and stock quantity. Create one migration for this task.

**Acceptance:** migration upgrades/downgrades on a disposable DB; constraints and relationships are tested;
no template User/auth model edits.

### P1.2 — Read the public catalogue

**Learning outcomes:** query parameters, SQL `WHERE`/`ORDER BY`, pagination, filtered counts, literal text
search, and response schemas.

**Scope:** public category/product reads; category, price range, in-stock and text filters; deterministic
sort and pagination. Start with PostgreSQL `ILIKE`; trigram indexes remain stretch.

**Acceptance:** tests cover filters, sorting, pagination, empty results, and bounds; no owner-only fields
leak publicly.

### P1.3 — Administer categories and products

**Learning outcomes:** role authorization, input/output schemas, CRUD, and why server-side validation is
required even when the UI validates.

**Scope:** admin-only category/product create, update and delete. Use existing superuser authorization.

**Acceptance:** normal users are denied; superusers succeed; validation errors do not echo unsafe input.

### P1.4 — Record stock adjustments

**Learning outcomes:** append-only movement records, deltas vs current balance, and transactionally keeping
an audit trail with a stock change.

**Scope:** admin stock-adjust endpoint; each adjustment changes Product stock and writes a StockMovement in
one transaction.

**Acceptance:** positive/negative adjustments, invalid quantities and non-admin access are tested; a failed
adjustment leaves neither partial stock nor movement.

### P1.5 — Seed a small catalogue

**Learning outcomes:** deterministic fixtures, idempotent scripts, and why development seed data must never
contain real personal data.

**Scope:** script seeds 6 categories and 30 products, with a fixed random seed and realistic varied
descriptions.

**Acceptance:** run twice without duplicates; only `@example.com` users; no secrets or scraped images.

### P1.6 — Browse products in the storefront

**Learning outcomes:** public file routes vs authenticated layout; generated API client; loading/empty/error
states; browser accessibility.

**Scope:** home, product list/search/filter, product detail, admin product table. Regenerate the API client
for every API change; never hand-edit generated files.

**Acceptance:** keyboard-labelled controls; responsive pages; disposable e2e verifies catalogue and admin
create flow.

**Phase 1 gate:** public browse/search works; admin can manage products; stock adjustments are audited;
backend/UI tests pass; learning review complete; human approves Phase 2.

---

## Phase 2 — Addresses, cart, coupons

### P2.1 — Add customer addresses

**Learning outcomes:** owner-scoped CRUD; why a client-supplied user ID is not authorization.

**Scope:** Address CRUD for the authenticated user. In MVP, billing address equals shipping; no separate
billing address.

**Acceptance:** owner isolation and validation tested; admin/superuser gets no cross-user address access.

### P2.2 — Add Cart and CartItem tables

**Learning outcomes:** one-to-many relationships, composite uniqueness, cascade behavior, and migration
constraints.

**Scope:** one open cart per authenticated user, with unique `(cart_id, product_id)`. No guest/session cart.

**Acceptance:** unique open cart and duplicate-item rules tested; one migration.

### P2.3 — Read and update the server-side cart

**Learning outcomes:** joins, aggregate totals, validation at API boundaries, and why prices come from the
server.

**Scope:** get cart; add/update/remove item; validate quantity and current product availability.

**Acceptance:** client cannot submit a price; owner isolation; removing/deactivating a product is handled
explicitly.

### P2.4 — Add coupons and atomic usage limits

**Learning outcomes:** database uniqueness, conditional updates, transaction isolation, and a race on the
last allowed use.

**Scope:** Coupon schema and validation; percent or amount discount; discount capped at subtotal. Increment
usage with `UPDATE ... WHERE used_count < max_uses`, inspect affected rows, and release a reservation when an
order is cancelled before payment.

**Acceptance:** two simultaneous checkouts competing for the last use yield exactly one success; expiry and
maximum-use rules are tested.

### P2.5 — Build the cart UI

**Learning outcomes:** server state vs client cache; optimistic updates and rollback on failure.

**Scope:** cart lines, quantity edit, coupon entry, subtotal/discount/shipping/total display. Cart count may
update optimistically; server remains authoritative.

**Acceptance:** loading/empty/error states; totals match API; e2e on disposable DB.

**Phase 2 gate:** authenticated user can build a cart and apply a coupon; no checkout/order yet; learning
review complete; human approves Phase 3.

---

## Phase 3 — Checkout and payment

### P3.1 — Define the mock payment-provider boundary

**Learning outcomes:** interfaces, idempotency, external side effects, and why network/provider calls must
not hold database locks.

**Scope:** provider interface: `create_payment`, `confirm`, `refund_payment`. Mock is deterministic; create
is idempotent per order ID; refund is idempotent per refund-request ID. Add Payment and ProcessedWebhookEvent
models/migration.

**Acceptance:** retries return the same payment/refund; provider failures are representable; no real API,
credential or new dependency.

### P3.2 — Create orders and implement checkout

**Learning outcomes:** transaction boundaries, row locks, immutable snapshots, race conditions, and
idempotency keys.

**Scope:** two-step boundary. Transaction 1 locks products, calculates server totals, reserves stock/coupon,
creates pending Order/OrderItems/Payment intent and StockMovement, then commits. Provider call happens
outside any DB transaction. Provider-create failure triggers transaction 2 to cancel and release
reservations. `Idempotency-Key` is unique per user; a retry resumes provider creation for the same pending
order if no Payment was stored.

**Shipping:** flat €4.95; free when subtotal after discount is at least €50.00. Store the amount on Order.

**Acceptance:** two buyers competing for last item produce one success/one 409; same user+key never creates a
duplicate; retry after a crash before provider call resumes; totals and shipping threshold tested.

### P3.3 — Handle signed, replay-safe payment webhooks

**Learning outcomes:** webhook signatures, deduplication, database atomicity, and the difference between
provider-event identity and payment identity.

**Scope:** signature-verified callback. Insert provider event ID and apply Payment/Order changes in the same
transaction; duplicate provider event is a no-op. On success, pending→paid; on failure, pending→cancelled
and release reservations. A success arriving after expiry triggers the idempotent refund operation and keeps
the order cancelled.

**Acceptance:** bad signature rejected; same provider event replayed; distinct events for same payment
reference; late-success refund; all are idempotent and transactionally consistent.

### P3.4 — Expire pending orders and release reservations

**Learning outcomes:** scheduled work, idempotent cleanup, and concurrent state transitions.

**Scope:** `expire_pending_orders` command; one small Compose worker runs it every minute. It cancels pending
orders older than 15 minutes, restocks and releases coupon use, with StockMovement. GET requests never
mutate state. Expiry locks/rechecks the order so a concurrent payment webhook cannot both win.

**Acceptance:** expired order releases stock/coupon exactly once; non-expired order untouched; expiry/payment
race tests both valid outcomes; repeat run is harmless.

### P3.5 — Complete checkout in the browser

**Learning outcomes:** client state, error handling, idempotent submit and loading/confirmation UX.

**Scope:** address selection, order summary, mock-payment result, confirmation page and header cart count.

**Acceptance:** end-to-end purchase against disposable DB; no client-supplied totals; retrying submit does not
duplicate order/payment.

**Phase 3 gate:** purchase, last-item concurrency, idempotency, expiry, failure, replay and late-payment
behaviors pass; learning review complete; human approves Phase 4.

---

## Phase 4 — Order lifecycle, audit/outbox, refunds

### P4.1 — Implement the order state machine

**Learning outcomes:** pure functions, explicit state transitions, and why invalid transitions are API
conflicts rather than silent mutation.

**Scope:** pure transition table; pending→paid/cancelled, paid→shipped/cancelled, shipped→delivered,
eligible states→refund_requested, refund_requested→refunded or previous status.

**Acceptance:** every allowed and forbidden transition tested; invalid returns 409; previous state for refund
rejection is stored.

### P4.2 — Add transactional audit and outbox events

**Learning outcomes:** immutable audit/event rows, same-transaction guarantees, and the transactional outbox
pattern.

**Scope:** create OutboxEvent table with UUID event ID plus increasing bigint sequence; no consumer service
in this MVP. Phase 2 had no outbox: this task creates it and retrofits checkout/webhook paths. No backfill of
earlier orders. Events: `order_created`, `order_paid`, `order_cancelled`, `order_shipped`, `order_delivered`,
`refund_requested`, `refund_approved`, `refund_rejected`. Cart/catalogue/review/coupon/manual stock changes
are intentionally not published; they remain in AuditLog/StockMovement.

The sequence is an ordering aid, **not** a lossless consumer cursor. Future consumers must design their own
acknowledgement semantics.

**Acceptance:** each listed transition emits the correct event in the same transaction as the business and
audit state; injected failure rolls the transaction back; sequence semantics documented.

### P4.3 — Show customer orders and cancellation

**Learning outcomes:** owner-scoped query design, status filtering, and server-side authorization.

**Scope:** customer list/detail, status timeline, pending cancel and paid-order cancellation with restock.

**Acceptance:** cannot read/cancel another user's order; restock occurs exactly once; e2e checkout→order view.

### P4.4 — Admin fulfilment and event screens

**Learning outcomes:** role-gated operations, auditing administrative actions, and read-only event feeds.

**Scope:** admin order list, ship/deliver/cancel; admin audit and outbox event views. No event consumer.

**Acceptance:** only superusers can access; every admin transition has AuditLog and appropriate OutboxEvent.

### P4.5 — Add retryable full refunds

**Learning outcomes:** saga-like external side effects, retryable state, idempotency and human approval.

**Scope:** full refund only; no partial refund or return/restock workflow. Flow: pending→approving + actor/audit
in a short transaction; `refund_payment` outside transaction using request ID as idempotency key; on success,
transaction marks request approved/payment refunded/order refunded and writes audit/outbox; on failure,
store a bounded, sanitized provider error code (never raw secrets or unbounded provider text), leave request
approving and order refund_requested so admin can retry. The approve endpoint accepts a retry from `approving`.
Provider retry after an ambiguous success refunds once.

**Acceptance:** provider failure leaves request retryable and order unchanged; success-followed-by-retry
refunds once; order/outbox transition only happens on confirmed refund.

### P4.6 — Build the refund workflow UI

**Learning outcomes:** human-in-the-loop review, status surfaces, retry UX and safe error messages.

**Scope:** customer submits one active request per order; admin queue shows pending/approving/error; approve,
reject with reason, retry. No customer-facing provider details.

**Acceptance:** browser tests for approval, rejection, provider failure and retry; authorization enforced.

### P4.9 — Keep the storefront catalogue page across filter changes

**Found in P4.8:** the customer-facing `/products` page has the same latent page-reset bug — its search
patch merges the previous page, so filtering can leave the table on a page that no longer exists. The admin
fix does not cover it because the storefront uses a different, server-driven query path.

**Scope:** apply the P4.8 pattern to the storefront catalogue (URL-driven page, clamp out of range, reset to
page 1 on filter change). Frontend only.

**Tests:** filtering from page 3 lands on page 1; a deep link renders the right page; the browser back
button restores the previous page.

### P4.7 — Give admins full product control in the UI

**Learning outcomes:** why an API that supports partial updates is not the same as a usable admin surface;
optimistic vs pessimistic UI updates; why deactivation usually beats deletion in commerce.

**Observed gap (2026-12-02, manual testing):** the admin products screen only offers create and adjust
stock. `PUT /admin/products/{id}` accepts name, slug, description, price_cents, currency, stock_qty,
is_active, image_url and category_id, and `DELETE` exists — so this is a **UI-only** gap, not a missing
capability.

**Scope:** an edit action per product (name, description, price, category, active flag, image URL) and a
deactivate/reactivate toggle, plus delete where the product is unreferenced. Deletion of a referenced
product must surface the existing 409 as a clear message suggesting deactivation instead. No backend
change, no client regeneration unless the API turns out to lack a field.

**Tests:** edit persists and the storefront reflects price and name; deactivated product disappears from
public listings but stays in admin; delete of an unreferenced product succeeds; delete of a referenced
product shows the guidance; 4 accepted `admin.spec.ts` failures stay untouched.

**Phase 4 gate:** order lifecycle, audit/outbox and full refund saga work; learning review complete; human
approves Phase 5. Reviews are implemented and gated in P5.1.

---

## Phase 5 — Reviews, hardening, publishing

### P5.1 — Add purchase-verified reviews

**Learning outcomes:** unique constraints, eligibility queries, aggregation and validation.

**Scope:** one review per user/product, only if a delivered order contains that product; average rating on
product response.

**Acceptance:** eligible/ineligible user tests; duplicate review rejected; aggregate matches source rows.

### P5.2 — Harden authorization and validation

**Learning outcomes:** threat modelling by role and resource ownership, rate limits, and bounded inputs.

**Scope:** route-by-route auth tests; customer cannot reach admin or others' orders; rate limit login/checkout;
input size bounds. No speculative AI service token — access is designed when that service exists.

**Acceptance:** positive/negative role matrix; validation and rate-limit tests; no secrets/content echoed.

### P5.3 — Complete seed data and end-to-end flows

**Learning outcomes:** realistic deterministic fixtures and end-to-end proof of a multi-role workflow.

**Scope:** final data: all order states, refunds, reviews, coupons, out-of-stock products. Use `@example.com`
only, no real personal data, placeholders/public-domain images only.

**Acceptance:** clean disposable DB reseeds idempotently; Playwright purchase→admin ship→refund approval passes.

### P5.4 — CI and documentation

**Learning outcomes:** continuous integration, reproducible setup and technical communication.

**Scope:** GitHub Actions backend lint/typecheck/tests with Postgres, frontend lint/build, Compose e2e; README
with architecture, setup, screenshots and “what I would improve”.

**Acceptance:** clean clone + one-command startup and seed; CI green; no secrets in Git history.

**Phase 5 gate:** all behavioural acceptance tests pass, learning review complete, human approves closure.

---

## Seed data

`backend/scripts/seed.py`: idempotent, deterministic random seed, Faker `nl_NL` and `en_US`.

- 6 categories, 30 products; varied 80–200 word descriptions (including deliberately incomplete specs);
  €5–€400; stock 0–100.
- 1 admin, 10 customers, addresses, `@example.com` only, documented dev password.
- ~50 orders across states, 6 refunds (2 pending/approving, 2 approved, 2 rejected), 40 reviews, 3 coupons
  (one expired).
- Generated placeholders or sourced public-domain images; no scraped/copyrighted photos.
- No real personal data.

## Test and quality policy

| Level | Covers | Tool |
|---|---|---|
| Unit | State machine, totals, coupon rules, payment mock | pytest |
| API | Success, validation, authentication/role, ownership | template test client |
| Concurrency | Last-item checkout, repeated idempotency key, last coupon use | pytest threads or asyncio |
| Frontend | Cart/checkout logic | Vitest if present; otherwise skip |
| E2E | Purchase, ship, refund approval | Playwright |
| CI | Ruff, typecheck, pytest + Postgres, frontend lint/build, Compose e2e | GitHub Actions |

Coverage is informational only. Behavioural tests are the acceptance criterion. Each task records its own
acceptance checks.

## AI-ready hooks (no AI in this application)

| Hook | Phase | Later use |
|---|---:|---|
| Rich product descriptions + stable `/products` API | 1 | Catalogue RAG / product Q&A |
| AuditLog for state/admin actions | 1, 3 | Review what an agent did |
| Outbox events | 4 | Separate AI service reacts to shop events |
| Human-approved refund workflow | 4 | Human-in-the-loop proposals |
| Complete tested customer/admin authorization; no service token | 5 | Design access once actual AI-service needs are known |
| Messy descriptions, expired coupons, out-of-stock items, rejected refunds | 5 | Realistic evaluation/failure cases |

Do not add LLM calls, vector columns or AI libraries to the shop. Product descriptions and reviews are
untrusted input; treat them as potential prompt injection when a future agent reads them.

## Definition of done

- Clean clone starts with one command (`docker compose up`) plus seed; visitor can browse, buy and see an order.
- Admin can ship, cancel and refund; every action appears in the audit feed.
- All gates are logged in `PROGRESS.md`; CI green; no secrets in history.
- README explains architecture, setup, decisions and omissions.

## Open choices / defaults

- Verify MIT/publication terms in Phase 0; preserve license notice.
- Mock payments only; Stripe test mode is stretch.
- Product variants: no; stretch only.
- UI: English.
- Images: generated placeholders or public-domain with source noted.
- One shop branch with phase gates; no pull request per phase.
- This file is the product brief. Implementation PBIs are separately planned and approved.

## Revision rule

This is the product brief. If implementation reveals a mismatch, update this file and `PROGRESS.md` with the
decision and reason; do not silently let code and plan diverge.
