#!/usr/bin/env bash
#
# Disposable browser validation.
#
# Creates a throw-away database, applies migrations, seeds the catalogue, starts
# a backend on :8100 and Vite on :5273, runs Playwright, then removes everything
# again. It never starts Docker and never touches the application database: the
# database name must contain "test" and must differ from the configured one.
#
# Prerequisites:
#   docker compose up -d db          # PostgreSQL must already be running
#   uv sync / bun install            # dependencies installed once
#
# Usage (from the repository root):
#   bash scripts/e2e-disposable.sh                              # full suite
#   bash scripts/e2e-disposable.sh tests/catalogue.spec.ts      # one spec
#
# No `set -x` anywhere: the environment it loads contains credentials.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
BACKEND_DIR="${REPO_ROOT}/backend"
FRONTEND_DIR="${REPO_ROOT}/frontend"

cd "${REPO_ROOT}"

E2E_DATABASE="${E2E_DATABASE:-app_e2e_test_p16}"
BACKEND_PORT="${BACKEND_PORT:-8100}"
FRONTEND_PORT="${FRONTEND_PORT:-5273}"
FRONTEND_ORIGIN="http://localhost:${FRONTEND_PORT}"
BACKEND_ORIGIN="http://localhost:${BACKEND_PORT}"
MAILPIT_ORIGIN="http://localhost:8025"

# Load the same environment the application uses, without printing it.
if [ -z "${DATABASE_URL:-}" ]; then
    set -a
    # shellcheck source=/dev/null
    . "${REPO_ROOT}/.env"
    set +a
fi
: "${DATABASE_URL:?DATABASE_URL must be set in .env}"

BASE_URL="${DATABASE_URL%%\?*}"
BASE_PREFIX="${BASE_URL%/*}"
BASE_DB="${BASE_URL##*/}"
E2E_URL="${BASE_PREFIX}/${E2E_DATABASE}"

refuse() {
    printf 'e2e: %s\n' "$1" >&2
    exit 2
}

case "${E2E_DATABASE}" in
    *test*) ;;
    *) refuse "E2E_DATABASE must contain 'test' (got '${E2E_DATABASE}')" ;;
esac
[ "${E2E_DATABASE}" != "${BASE_DB}" ] \
    || refuse "E2E_DATABASE must differ from the configured database"
[ "${#E2E_DATABASE}" -le 63 ] || refuse "E2E_DATABASE is too long"

CREATED=0
BACKEND_PID=""
FRONTEND_PID=""

manage_database() {
    ISOLATED_MODE="$1" \
    ISOLATED_BASE_URL="${BASE_URL}" \
    ISOLATED_TEST_DB="${E2E_DATABASE}" \
    uv run --project "${BACKEND_DIR}" python - <<'PY'
import os
import sys
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import sql

mode = os.environ["ISOLATED_MODE"]
db = os.environ["ISOLATED_TEST_DB"]
base = os.environ["ISOLATED_BASE_URL"].replace("+psycopg", "")

parts = urlsplit(base)
maintenance = urlunsplit(parts._replace(path="/postgres"))
try:
    conn = psycopg.connect(maintenance, autocommit=True, connect_timeout=5)
except Exception as exc:  # noqa: BLE001 - reported to the operator
    print(f"e2e: cannot reach PostgreSQL ({type(exc).__name__}).", file=sys.stderr)
    print("e2e: start it with: docker compose up -d db", file=sys.stderr)
    sys.exit(1)

with conn:
    conn.execute(
        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db))
    )
    if mode == "create":
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
        print(f"e2e: created disposable database {db}")
    else:
        print(f"e2e: dropped disposable database {db}")
PY
}

cleanup() {
    status=$?
    trap - EXIT INT TERM
    set +e
    if [ -n "${FRONTEND_PID}" ] && kill -0 "${FRONTEND_PID}" 2>/dev/null; then
        kill "${FRONTEND_PID}" 2>/dev/null
        wait "${FRONTEND_PID}" 2>/dev/null
    fi
    if [ -n "${BACKEND_PID}" ] && kill -0 "${BACKEND_PID}" 2>/dev/null; then
        kill "${BACKEND_PID}" 2>/dev/null
        wait "${BACKEND_PID}" 2>/dev/null
    fi
    pkill -f "fastapi dev app/main.py --port ${BACKEND_PORT}" 2>/dev/null
    pkill -f "vite.*--port ${FRONTEND_PORT}" 2>/dev/null
    if [ "${CREATED}" = "1" ]; then
        manage_database drop || printf 'e2e: WARNING: could not drop %s\n' "${E2E_DATABASE}" >&2
    fi
    exit "${status}"
}
trap cleanup EXIT INT TERM

wait_for() {
    local url="$1" name="$2"
    for _ in $(seq 1 90); do
        if curl -sf -o /dev/null "${url}"; then
            return 0
        fi
        sleep 1
    done
    printf 'e2e: %s did not become ready at %s\n' "${name}" "${url}" >&2
    return 1
}

printf 'e2e: preparing disposable database %s\n' "${E2E_DATABASE}"
manage_database create
CREATED=1

cd "${BACKEND_DIR}"
DATABASE_URL="${E2E_URL}" FASTAPI_ENV=development uv run alembic upgrade head
DATABASE_URL="${E2E_URL}" FASTAPI_ENV=development uv run python app/initial_data.py
DATABASE_URL="${E2E_URL}" FASTAPI_ENV=development uv run python scripts/seed.py

# One deterministic coupon for the cart UI spec. The seed deliberately does not
# create coupons; P5.3 owns seed data.
DATABASE_URL="${E2E_URL}" FASTAPI_ENV=development uv run python - <<'PYEOF'
from sqlalchemy import select
from sqlmodel import Session

from app.core.db import engine
from app.shop.models import Coupon

with Session(engine) as session:
    existing = session.exec(select(Coupon).where(Coupon.code == "E2E10")).first()
    if existing is None:
        session.add(
            Coupon(code="E2E10", discount_type="percent", percent_off=10)
        )
        session.commit()
        print("e2e: created coupon E2E10")
PYEOF

printf 'e2e: starting backend on %s\n' "${BACKEND_ORIGIN}"
DATABASE_URL="${E2E_URL}" \
FASTAPI_ENV=development \
FRONTEND_HOST="${FRONTEND_ORIGIN}" \
SMTP_HOST="localhost" \
SMTP_PORT="1025" \
SMTP_TLS="false" \
MOCK_PAYMENT_WEBHOOK_URL="${BACKEND_ORIGIN}/api/v1/webhooks/payments" \
uv run fastapi dev app/main.py --port "${BACKEND_PORT}" --no-reload \
    > /tmp/e2e-backend.log 2>&1 &
BACKEND_PID=$!

printf 'e2e: building frontend for %s\n' "${FRONTEND_ORIGIN}"
cd "${FRONTEND_DIR}"
# Build once against the disposable API base URL and serve the built app: the
# dev server compiles routes on demand, which under parallel workers raced the
# 5 s assertion budget. The build inlines VITE_API_URL, so it must name the
# disposable backend explicitly.
VITE_API_URL="${BACKEND_ORIGIN}" bunx vite build --outDir dist --emptyOutDir \
    > /tmp/e2e-frontend-build.log 2>&1

printf 'e2e: starting frontend on %s\n' "${FRONTEND_ORIGIN}"
VITE_API_URL="${BACKEND_ORIGIN}" bunx vite preview --outDir dist \
    --port "${FRONTEND_PORT}" --strictPort \
    > /tmp/e2e-frontend.log 2>&1 &
FRONTEND_PID=$!

wait_for "${BACKEND_ORIGIN}/api/v1/utils/health-check/" backend
wait_for "${FRONTEND_ORIGIN}" frontend

printf 'e2e: running playwright\n'
PLAYWRIGHT_BASE_URL="${FRONTEND_ORIGIN}" \
VITE_API_URL="${BACKEND_ORIGIN}" \
MAILPIT_HOST="${MAILPIT_ORIGIN}" \
bunx playwright test "$@"
