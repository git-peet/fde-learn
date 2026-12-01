# FastAPI-Learn — PBI curriculum

A learning curriculum shaped as delivery work. Every PBI is a real change to a real FastAPI
application, chosen for **what it teaches**, not for product value.

**Starting point:** clean `full-stack-fastapi-template` (User + Item, 5 migrations). Python and database
knowledge assumed: none. Jargon is defined the first time it appears.

**Domain:** recipes. Deliberately chosen because it needs a many-to-many relationship with values on it
(a recipe has ingredients *in quantities*), which is where database design stops being obvious.

---

## How to work a PBI

For each one, in this order:

1. **Read the concepts section first**, out loud if useful. If a term is unclear, ask before writing code.
2. **Find it in the existing code.** Every PBI names files that already demonstrate the idea.
3. **Change one thing.** One new concept per slice; no bundling.
4. **Trace the path.** Write down how a request becomes a row and how it comes back.
5. **Run the tests.** Backend only with `bash backend/scripts/test-isolated.sh`.
6. **Learning review at the end:** what changed, how data flows, what the tests prove, what is still
   unclear, what to practise next.

Do not skip step 1 to get to code faster. The code is the vehicle, not the goal.

## Safety rules

- Backend tests: `bash backend/scripts/test-isolated.sh` only. Never `backend/scripts/test.sh`, which
  targets the application database.
- Browser tests use disposable ports and a disposable database, never the running app database.
- Migrations are one-way in practice. Before applying one to a database you care about, check that it
  does what you meant — the migration is the schema's source of truth.
- `AgenticLab/` is present but **not initialized**. See the note at the end.

---

## Module 0 — Orient (no code)

### PBI 1 — Run it, call it, then look inside

**Learning outcomes**

- What the pieces are: an HTTP request, a route function, a validation model, a database table, a row.
- What a **table**, **column**, **primary key**, and **row** actually are, seen in `psql`.
- How a request becomes SQL: `POST /api/v1/items/` → route → model validation → `crud.py` → INSERT →
  response.
- Where the schema comes from: Alembic migrations, not the models.

**What to do**

1. Start the stack (see `LOCAL-STARTUP.md`), log in, create two Items through the UI or API.
2. Open `psql` and look at what actually landed: `\dt`, `\d item`, `SELECT * FROM item;`.
3. Read `backend/app/models.py`, `backend/app/crud.py`, `backend/app/api/routes/items.py` in that order.
4. Write `notes/module-0-request-path.md`: the path of one request, in your own words.

**Acceptance:** no source change; a written request-path map you can explain without notes.

**Out of scope:** any code edit.

---

## Module 1 — Python, in small pieces

### PBI 2 — One new column on `Item`

**Learning outcomes**

- Type hints: what `str | None` means and why `None` is different from `""`.
- The difference between **model** (database shape), **schema** (API input/output shape), and
  **migration** (the change that alters the database).
- What Alembic generates and what you must check by hand.

**Task:** add an optional `notes` text field to Item, end to end: model → migration → response schema →
regenerate the API client.

**Files:** `backend/app/models.py`, a new file under `backend/app/alembic/versions/`,
`backend/app/api/routes/items.py`.

**Watch for:** a migration that sets `nullable=False` on existing rows will fail. That is the first
real lesson about changing a live table.

**Acceptance:** isolated tests pass; the field round-trips through the API; `psql` shows the column.

### PBI 3 — A test that would catch you next time

**Learning outcomes**

- `pytest` fixtures: what `db`, `client`, and the module-scoped database fixture each provide.
- Assertions as claims, not as ceremony: what exactly does the test prove?
- Why a test is the only thing that lets you change a database schema with confidence.

**Task:** write a test proving `notes` persists, is optional, and is rejected when too long.

**Files:** `backend/tests/api/routes/test_items.py`.

**Acceptance:** the test fails if you break the feature on purpose. Try it.

### PBI 4 — A pure function, no database

**Learning outcomes**

- Functions, arguments, return values, and why a **pure** function is easiest to test.
- Edge cases: empty string, whitespace only, very long input.
- Separating logic from I/O so it can be tested without a database at all.

**Task:** add `normalise_notes(text: str | None) -> str | None` — trim, collapse internal whitespace,
return `None` for empty. Use it in the Item create path. Unit-test it directly.

**Acceptance:** unit tests cover the edge cases; the route uses the function.

---

## Module 2 — Your first new table

### PBI 5 — `Recipe`, owned by a user

**Learning outcomes**

- **Primary key** (how a row is identified) and **foreign key** (how a row points at another table).
- One-to-many: one user has many recipes; each recipe has exactly one owner.
- Why owner scoping is a query concern, not just a UI concern.

**Task:** add a `Recipe` table (`id`, `owner_id`, `title`, `created_at`) with a foreign key to `user`,
plus a migration.

**Acceptance:** migration applies and reverses cleanly on a disposable database; a second user cannot see
the first user's recipes (even before the API exists, verify with `psql`).

### PBI 6 — Recipe CRUD endpoints

**Learning outcomes**

- The full path again, now that you own it: request → validation → persistence → response.
- Why input models and output models are separate (a client must not set `owner_id`).
- What `CRUD` means and why it stays thin.

**Task:** create/read/list/delete a recipe, owner-scoped.

**Acceptance:** tests cover owner isolation and validation; no endpoint accepts an owner from the client.

---

## Module 3 — Relationships with values

### PBI 7 — Ingredients, many-to-many

**Learning outcomes**

- Many-to-many needs a **link table**; it is not a column on either side.
- Why the link table is the right place for `quantity` and `unit`: the amount belongs to the pairing,
  not the ingredient.
- Composite primary key `(recipe_id, ingredient_id)` and what it prevents.

**Task:** `Ingredient` (owner-scoped name) + `RecipeIngredient` link table with `quantity` and `unit`;
set and replace a recipe's ingredient list in one request.

**Acceptance:** the same ingredient can appear in many recipes with different quantities; duplicates in
one recipe are rejected; tests prove it.

### PBI 8 — Reading a recipe back

**Learning outcomes**

- Joins: how two tables become one answer.
- **N+1 queries** — the most common performance bug in web apps — and how to see it.
- Eager vs lazy loading, and why the default is often wrong for a list endpoint.

**Task:** return a recipe with its ingredients; enable SQL echo once and count the queries for a
10-recipe list.

**Acceptance:** the list endpoint issues a bounded number of queries regardless of recipe count, and you
can show the before/after query counts.

---

## Module 4 — Correctness in the database

### PBI 9 — A uniqueness rule, enforced twice

**Learning outcomes**

- Where an invariant belongs: application code, database constraint, or both — and why "both" is often
  right.
- Unique indexes and what a violation looks like when it reaches your API.
- The difference between `409 Conflict` and `422 Unprocessable Entity`.

**Task:** ingredient names must be unique per owner. Enforce in the database with a unique index and in
the application; return `409` on conflict.

**Acceptance:** a race (two simultaneous creates) cannot produce duplicates; the API error does not leak
SQL text.

### PBI 10 — Deleting things on purpose

**Learning outcomes**

- `ON DELETE CASCADE`, `RESTRICT`, and `SET NULL` — what each does to children.
- Soft delete (a `deleted_at` column) versus hard delete, and when each is appropriate.
- Orphan rows: what they are and how to find them.

**Task:** deleting a recipe removes its ingredient links but keeps the ingredients. Deleting a user
removes their recipes and ingredients. Prove both.

**Acceptance:** tests cover each deletion path; `psql` shows no orphan link rows.

---

## Module 5 — Query behaviour

### PBI 11 — Search and pagination

**Learning outcomes**

- `WHERE`, `ORDER BY`, `LIMIT`, `OFFSET`, and why ordering must be deterministic for pagination to work.
- Why paginated responses need a **total count** as a separate query.
- Case-insensitive matching and the cost of `LIKE '%…%'`.

**Task:** list recipes with an optional title search, paged, with a filtered total count.

**Acceptance:** tests cover page boundaries, ordering stability, and a filtered count.

### PBI 12 — Make it slow, then make it fast

**Learning outcomes**

- What a database **index** is: a sorted structure that turns a scan into a lookup.
- `EXPLAIN ANALYZE`: reading the plan, spotting a sequential scan.
- Why an index is not free — it costs write time and disk.

**Task:** seed 10,000 recipes. Time a search. Add an index. Time it again. Record both plans in
`notes/`.

**Acceptance:** the plan changes from `Seq Scan` to an index scan, and the numbers are recorded.

---

## Module 6 — Transactions

### PBI 13 — All or nothing

**Learning outcomes**

- What a **transaction** is: a group of changes that either all happen or none do.
- Commit, rollback, and what happens if the process dies mid-way.
- Where FastAPI/SQLModel starts a transaction for you, and where it does not.

**Task:** "copy a recipe" — create the new recipe and all its ingredient links as one unit. Force a
failure halfway and prove nothing is left behind.

**Acceptance:** an induced failure leaves no partial recipe; the test proves it.

---

## Module 7 — Python, later

Reserved for after the database work feels natural. Skim now, return later.

- **PBI 14 — Extract a service layer.** Learn dependency injection, `Depends`, and why testability
  improves when logic leaves the route function.
- **PBI 15 — Domain errors.** A custom exception mapped to an HTTP status, without leaking internals.

---

## Suggested starting order

PBIs **1 → 2 → 3 → 4 → 5 → 6**. That reaches "I designed a table and shipped an endpoint for it" with the
least new vocabulary at once.

After that, Module 3 is the interesting one, and Modules 4–6 are where the real database work lives.

---

## About `AgenticLab/`

The V5.2.0 payload is copied into this workspace and `.pi/settings.json` wires its five commands, but
**initialization has not been run** — there is no knowledge store, no project scope, no policy.

That means the commands exist but have nothing to work with. Two options:

- **Ignore it.** Nothing loads unless you invoke a command. The payload sits inert in `AgenticLab/`.
- **Initialize it** when you want it: run `/initialize-workspace` from a fresh Pi session in this
  workspace, follow the preview, and approve.

My recommendation: leave it inert for Modules 0–1. Learning Python with a governance layer watching tool
calls adds a second thing to think about while you are learning the first. Enable it later if you want to
see what it does when the work is real.
