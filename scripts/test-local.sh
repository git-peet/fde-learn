#! /usr/bin/env bash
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


# Exit in case of error
set -e

docker-compose down -v --remove-orphans # Remove possibly previous broken stacks left hanging after an error

if [ $(uname -s) = "Linux" ]; then
    echo "Remove __pycache__ files"
    sudo find . -type d -name __pycache__ -exec rm -r {} \+
fi

docker-compose build
docker-compose run --rm backend bash scripts/prestart.sh
docker-compose up -d
docker-compose exec -T backend bash scripts/tests-start.sh "$@"
