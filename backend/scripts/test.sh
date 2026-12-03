#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# WARNING: this script is NOT the project's test runner.
#
# It targets the configured application database (and, for scripts/test-local.sh,
# runs `docker compose down -v`, which deletes the database volume). Running it
# can destroy local lab data. Use the isolated runners instead:
#
#   bash backend/scripts/test-isolated.sh     # disposable database, dropped after
#   bash scripts/e2e-disposable.sh            # disposable ports 8100/5273
#
# See README.md, "The two runners (and the scripts you must never run)".
# ---------------------------------------------------------------------------


set -e
set -x

FASTAPI_ENV=development coverage run -m pytest tests/
coverage report
coverage html --title "${@-coverage}"
