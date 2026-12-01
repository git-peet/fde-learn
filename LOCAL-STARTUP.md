# Local Startup Guide — Clean FastAPI Baseline

Local working note for this clean Full Stack FastAPI Template snapshot. It is **not** upstream
documentation and does not replace `README.md`, `development.md`, `backend/README.md`, or
`frontend/README.md`. It records the practical steps and gaps found while bringing this baseline up
for AgenticLab delivery work.

## Safety rules

- Run commands from the repository root unless a step says otherwise.
- Never read, print, paste into chat, or commit `.env` values, passwords, keys, or tokens.
- The application may load its local environment internally; the agent must not inspect protected
  values.
- Do not run `docker compose down -v` as routine cleanup. `-v` deletes database volumes.
- No dependency install, image build/pull, migration, service start, database change, or network
  access unless the current task explicitly authorizes it.
- Treat this workspace's database as local lab data. Do not point tests at it and do not reset it
  without an explicit request.

## Baseline state

This directory is a clean local snapshot of the upstream FastAPI template. It has no git metadata,
so no exact upstream commit is claimed. It also has no real `.env` files.

Upstream provides:

- Python workspace with `backend` as the only member (`pyproject.toml`)
- FastAPI backend with SQLModel, Alembic, psycopg, JWT auth, and Mailpit integration
- React/Vite/TanStack frontend with generated OpenAPI client and Playwright tests
- Docker Compose files for PostgreSQL, Mailpit, backend, proxy, and tooling

## First-time setup

### 1. Confirm local environment files

The clean snapshot should contain only templates:

```text
.env.example
frontend/.env.example
```

If `.env` or `frontend/.env` exist with real values, do not display their contents. Either use them
as-is for the local stack or move them outside the repository before sharing the baseline.

For a fresh lab workspace, create a local `.env` from the documented template and generate random
values for secrets. Keep `.env` ignored. Do not reuse a generated password from a previous database
volume: changing the env file does not change the password already stored inside an initialized
PostgreSQL volume.

### 2. Install dependencies

```bash
uv sync
bun install
```

These commands may use the network and install packages. They are not part of a read-only startup.

### 3. Start local infrastructure

```bash
docker compose up -d db mailpit
docker compose ps
```

Verify that `db` and `mailpit` are healthy. Mailpit UI is normally at `http://localhost:8025`.

Avoid `docker compose down -v`; use `docker compose stop db mailpit` or plain `docker compose down`
when you only want to stop services without deleting data.

## Database setup

For a fresh local database, apply migrations and seed initial data:

```bash
cd backend
uv run alembic upgrade head
uv run python app/initial_data.py
```

The template's `backend/scripts/prestart.sh` performs the same two operations, but it uses
`set -x`. Do not use it when `DATABASE_URL` is exported in the shell environment, because tracing
may expose the connection string and password.

After any schema-changing task, migrate the running lab database explicitly after isolated
validation. Otherwise the code can expect columns that the browser application database does not
yet have, producing a backend 500 that the frontend may display as a CORS/network error.

## Start the application

In one terminal:

```bash
cd backend
set -a && . ../.env && set +a
uv run fastapi dev app/main.py --port 8000
```

In another terminal:

```bash
cd frontend
bun run dev
```

Expected local URLs:

```text
Backend health:  http://localhost:8000/api/v1/utils/health-check/
API docs:        http://localhost:8000/docs
Frontend:        http://localhost:5173
Mailpit:         http://localhost:8025
```

A normal health check returns `true`. A browser data error should be checked against the backend log
before being treated as a frontend or CORS defect.

## Testing boundary

`backend/scripts/test.sh` runs pytest against whatever `DATABASE_URL` is configured. The upstream
`tests/conftest.py` uses the application engine and its session fixture deletes `Item` and `User`
rows afterward. Do not run that script against the application database.

Use or create an isolated test runner that:

- creates a disposable database whose name contains `test`;
- refuses a target that equals the application database or lacks the disposable marker;
- applies migrations to the disposable database;
- drops it on success, failure, and interrupt;
- never prints the full `DATABASE_URL` or password.

For UI/e2e validation, use disposable ports and a disposable database. The documented Playwright
compose path can target the configured application database; do not rely on it for lab validation
without isolation.

## Generated API client

Regenerate the frontend client after API schema changes:

```bash
bash scripts/generate-client.sh
```

Known behavior:

- generates `frontend/openapi.json`, which is gitignored;
- regenerates `frontend/src/client/`;
- runs `bun run lint`, which may apply Biome fixes;
- generated SDK files can contain trailing whitespace on blank lines.

Review generated diffs before commit. Trim trailing whitespace if it would fail `git diff --check`,
and do not assume unrelated formatting changes are intentional.

## Common failure modes

| Symptom | likely cause | Check |
|---|---|---|
| Browser says CORS / network error with HTTP 500 | backend exception, often schema drift | read backend log |
| `column <table>.<field> does not exist` | app DB not migrated after schema task | `alembic current`, then `alembic upgrade head` |
| Playwright writes into app database | compose test path used configured DB | use disposable DB/ports |
| pytest deletes lab rows | `scripts/test.sh` used app DB | use isolated test runner |
| generated SDK diff fails `git diff --check` | generator trailing whitespace | trim and review |
| DB auth fails after env password change | volume has original role password | do not reset automatically; ask |

## Stopping cleanly

```bash
# Stop app servers you started, then:
docker compose stop db mailpit
```

Use `docker compose down` only when container/network cleanup is intended. Never add `-v` unless
deleting the database is explicitly approved.

## Provenance

This note was created after the AlphaProject R1 delivery sequence. It records local setup lessons
and should be updated if the baseline, upstream template, or local workflow changes.
