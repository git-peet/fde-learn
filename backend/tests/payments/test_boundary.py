"""Architecture test for the payment boundary.

The rule is that the provider is never called while a database transaction is
open. The enforceable half of that rule is structural: the provider layer must
not import any database or ORM code, so a caller cannot pass a session in and
hold row locks across a provider call.

This test is deliberately import-graph based rather than prompt-based: the rule
lives in code that is checked on every run.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "app" / "payments"

FORBIDDEN_PREFIXES = (
    "sqlalchemy",
    "sqlmodel",
    "psycopg",
    "app.core.db",
    "app.models",
    "app.catalog",
    "app.shop",
    "app.api",
    "app.alembic",
)


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def is_forbidden(module: str) -> bool:
    return any(
        module == prefix or module.startswith(f"{prefix}.")
        for prefix in FORBIDDEN_PREFIXES
    )


@pytest.mark.parametrize("filename", ["base.py", "mock.py", "callbacks.py", "__init__.py"])
def test_provider_layer_imports_no_database_code(filename: str) -> None:
    modules = imported_modules(PACKAGE / filename)

    offenders = sorted(module for module in modules if is_forbidden(module))

    assert offenders == [], (
        f"{filename} imports database/ORM code ({offenders}); the provider must "
        "not be able to touch a session, so it can never be called inside an "
        "open transaction"
    )


def test_only_the_models_module_imports_database_code() -> None:
    """Table models are the one place the package may know about the ORM."""

    offenders = {
        path.name
        for path in PACKAGE.glob("*.py")
        if any(is_forbidden(module) for module in imported_modules(path))
    }

    assert offenders <= {"models.py"}
