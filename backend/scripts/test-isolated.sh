#!/usr/bin/env bash
#
# Run the backend test suite against a disposable PostgreSQL database.
#
# Why this exists: backend/tests/conftest.py uses the application engine and
# deletes Item/User rows on teardown, so running pytest against the configured
# DATABASE_URL destroys local lab data. This runner derives a throw-away
# database from the configured URL, migrates it, runs pytest there, and drops
# it on every exit path (success, failure, interrupt).
#
# It never starts PostgreSQL. Start it first with:
#
#   docker compose up -d db mailpit
#
# Usage:
#
#   bash backend/scripts/test-isolated.sh                  upgrade, then pytest
#   bash backend/scripts/test-isolated.sh --migration-check
#                                                          upgrade, alembic check,
#                                                          downgrade one revision,
#                                                          upgrade again, then pytest
#
# Never use backend/scripts/test.sh, scripts/test.sh or scripts/test-local.sh:
# they target the application database and run `docker compose down -v`.
#
# No `set -x` anywhere: the environment it loads contains credentials.

set -euo pipefail

MIGRATION_CHECK=0
COVERAGE=0
for arg in "$@"; do
    case "${arg}" in
        --migration-check)
            MIGRATION_CHECK=1
            ;;
        --coverage)
            COVERAGE=1
            ;;
        *)
            printf 'test-isolated: unknown argument %s\n' "${arg}" >&2
            printf 'usage: %s [--migration-check] [--coverage]\n' "$(basename "$0")" >&2
            exit 2
            ;;
    esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${BACKEND_DIR}/.." && pwd)"

cd "${BACKEND_DIR}"

# Load the local environment the application itself uses (../.env) so this
# script sees the same DATABASE_URL without anyone reading or printing it.
# An explicitly exported DATABASE_URL wins, matching the precedence the
# application itself uses (environment over dotenv).
if [ -z "${DATABASE_URL:-}" ]; then
    set -a
    # shellcheck source=/dev/null
    . "${REPO_ROOT}/.env"
    set +a
fi

: "${DATABASE_URL:?DATABASE_URL must be set in .env (the application needs it too)}"

MAX_IDENT_LENGTH=63

# Split the configured URL into "everything up to the database" and the name.
BASE_URL="${DATABASE_URL%%\?*}"
BASE_PREFIX="${BASE_URL%/*}"
BASE_DB="${BASE_URL##*/}"

refuse() {
    printf 'test-isolated: %s\n' "$1" >&2
    exit 2
}

[ -n "${BASE_DB}" ] || refuse "configured DATABASE_URL has no database name"
[ "${BASE_URL}" != "${BASE_PREFIX}" ] || refuse "configured DATABASE_URL has no database name"

TEST_DB="${BASE_DB}_test_$$_${RANDOM}"
TEST_URL="${BASE_PREFIX}/${TEST_DB}"

# Guards: this must never resolve to the configured database or to the
# template's application database (`app`).
[ "${TEST_DB}" != "${BASE_DB}" ] || refuse "derived test database equals the configured database"
[ "${TEST_DB}" != "app" ] || refuse "refusing to run against a database literally named 'app'"
case "${TEST_DB}" in
    *test*) ;;
    *) refuse "derived database '${TEST_DB}' lacks the 'test' marker" ;;
esac
[ "${#TEST_DB}" -le "${MAX_IDENT_LENGTH}" ] \
    || refuse "derived database name '${TEST_DB}' exceeds ${MAX_IDENT_LENGTH} characters"

CREATED=0

# Create or drop the disposable database. The connection URL travels through
# the environment, never through argv, and nothing but the database name is
# printed. It connects to the `postgres` maintenance database so the
# application database is not touched.
manage_database() {
    ISOLATED_MODE="$1" \
    ISOLATED_BASE_URL="${BASE_URL}" \
    ISOLATED_TEST_DB="${TEST_DB}" \
    uv run python - <<'PY'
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
except Exception as exc:  # noqa: BLE001 - surfaced to the operator below
    print(f"test-isolated: cannot reach PostgreSQL ({type(exc).__name__}).", file=sys.stderr)
    print("test-isolated: start it with: docker compose up -d db mailpit", file=sys.stderr)
    sys.exit(1)

with conn:
    if mode == "create":
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
        print(f"test-isolated: created disposable database {db}")
    else:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db))
        )
        print(f"test-isolated: dropped disposable database {db}")
PY
}

cleanup() {
    status=$?
    trap - EXIT INT TERM
    set +e
    if [ "${CREATED}" = "1" ]; then
        manage_database drop || printf 'test-isolated: WARNING: could not drop %s\n' "${TEST_DB}" >&2
    fi
    exit "${status}"
}
trap cleanup EXIT INT TERM

printf 'test-isolated: configured database %s; disposable database %s\n' "${BASE_DB}" "${TEST_DB}"

manage_database create
CREATED=1

export DATABASE_URL="${TEST_URL}"
export FASTAPI_ENV=development

uv run alembic upgrade head

if [ "${MIGRATION_CHECK}" = "1" ]; then
    printf 'test-isolated: checking model metadata against the migrations\n'
    uv run alembic check
    printf 'test-isolated: downgrading one revision and upgrading again\n'
    uv run alembic downgrade -1
    uv run alembic upgrade head
fi

if [ "${COVERAGE}" = "1" ]; then
    # Uses the coverage package the project already depends on; pytest-cov is
    # not installed, so the runner drives coverage directly.
    uv run coverage run --source=app -m pytest tests/ -q
    uv run coverage report --show-missing --skip-covered
else
    uv run pytest tests/ -q
fi
