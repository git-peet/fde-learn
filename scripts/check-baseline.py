#!/usr/bin/env python3
"""Gate suite results against the checked-in baseline.

The baseline (``scripts/baseline.json``) is set-based on purpose. A count-based
allowance ("at most four failures") would hide a new failure behind an accepted
one, and a skipped file or a load error would leave fewer results than expected
without changing any allowed count. This checker therefore compares:

* the exact set of test files and the number of tests run in each one,
* the exact set of failing tests (file, line and title),
* the totals Playwright reports against the totals it actually contains.

It exits 0 only on an exact match. It exits 1 with a specific message when a
result is unexpected, when an accepted failure has stopped failing (the
baseline is stale), or when the report/log is missing or unparseable.

Usage:
    python3 scripts/check-baseline.py backend --log backend-tests.log
    python3 scripts/check-baseline.py playwright --json test-results/baseline.json
    python3 scripts/check-baseline.py docs --readme README.md
    python3 scripts/check-baseline.py --self-check
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_PATH = REPO_ROOT / "scripts" / "baseline.json"

FAIL = 1
USAGE = 2


def load_baseline(path: Path = BASELINE_PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"baseline: cannot read {path}: {exc}")


# --------------------------------------------------------------------------
# Backend: pytest summary
# --------------------------------------------------------------------------

SUMMARY_KEYWORDS = (
    "passed",
    "failed",
    "errors",
    "error",
    "skipped",
    "xfailed",
    "xpassed",
    "deselected",
    "warnings",
)


def parse_pytest_summary(text: str) -> dict[str, int]:
    """Parse the last pytest summary line into {keyword: count}."""
    counts: dict[str, int] = {}
    summary_lines = [
        line
        for line in text.splitlines()
        if re.search(r"\b\d+ (passed|failed|error|errors|skipped|xfailed|xpassed)\b", line)
        and (" in " in line or line.rstrip().endswith("s"))
    ]
    if not summary_lines:
        raise ValueError(
            "backend: no pytest summary line found in the log; "
            "the run crashed, was interrupted, or collected nothing"
        )
    line = summary_lines[-1]
    for match in re.finditer(r"(\d+) ([a-z]+)", line):
        count, keyword = int(match.group(1)), match.group(2)
        if keyword in SUMMARY_KEYWORDS:
            counts[keyword] = counts.get(keyword, 0) + count
    return counts


def evaluate_backend(text: str, baseline: dict) -> list[str]:
    expected = baseline["backend"]
    try:
        counts = parse_pytest_summary(text)
    except ValueError as exc:
        return [str(exc)]
    problems: list[str] = []

    for keyword in ("failed", "error", "errors", "skipped", "xfailed", "xpassed"):
        if counts.get(keyword):
            problems.append(f"{counts[keyword]} {keyword} in the backend run")

    passed = counts.get("passed", 0)
    if passed != expected["passed"]:
        problems.append(
            f"backend passed {passed} tests, baseline expects {expected['passed']}; "
            "if this is a deliberate change, update scripts/baseline.json and README.md"
        )

    if "ERROR collecting" in text or "error during collection" in text.lower():
        problems.append("the backend run reported a collection error")

    return problems


# --------------------------------------------------------------------------
# Browser: Playwright JSON report
# --------------------------------------------------------------------------


def walk_specs(suites: list[dict]):
    for suite in suites:
        yield from suite.get("specs", [])
        yield from walk_specs(suite.get("suites", []))


def test_outcome(spec: dict) -> str:
    """Collapse a spec's tests into one outcome.

    Playwright reports each test's status in the project; a spec is failing when
    any of its tests is ``unexpected`` or ``flaky``.
    """
    statuses = {test.get("status") for test in spec.get("tests", [])}
    if "flaky" in statuses:
        return "flaky"
    if "unexpected" in statuses:
        return "unexpected"
    return "expected"


def load_report(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"playwright: cannot read the report {path}: {exc}")
    if not raw.strip():
        raise SystemExit(f"playwright: the report {path} is empty")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"playwright: the report {path} is not valid JSON: {exc}")


def evaluate_playwright(report: dict, baseline: dict) -> list[str]:
    expected = baseline["browser"]
    accepted = {
        (entry["file"], entry["line"], entry["title"])
        for entry in expected["accepted_failures"]
    }
    problems: list[str] = []

    for error in report.get("errors", []):
        message = error.get("message", "unknown error")
        problems.append(f"the report contains a load error: {message.splitlines()[0]}")

    specs = list(walk_specs(report.get("suites", [])))
    if not specs:
        problems.append("the report contains no tests at all")

    per_file: dict[str, int] = {}
    for spec in specs:
        per_file[spec["file"]] = per_file.get(spec["file"], 0) + len(spec.get("tests", []))

    # Set-based file comparison: a skipped file, a renamed file or a load error
    # changes this mapping even when the failure count would still look right.
    for name, count in sorted(expected["test_files"].items()):
        if name not in per_file:
            problems.append(f"{name} produced no results (skipped file or load error)")
        elif per_file[name] != count:
            problems.append(
                f"{name} ran {per_file[name]} tests, baseline expects {count}"
            )
    for name in sorted(set(per_file) - set(expected["test_files"])):
        problems.append(
            f"{name} is not in the baseline; add it to scripts/baseline.json"
        )

    total = sum(per_file.values())
    if total != expected["total_tests"]:
        problems.append(
            f"the run contains {total} test results, baseline expects "
            f"{expected['total_tests']}"
        )

    failing = {(s["file"], s["line"], s["title"]): test_outcome(s) for s in specs}
    unexpected = {
        key for key, outcome in failing.items() if outcome == "unexpected" and key not in accepted
    }
    flaky = {
        key for key, outcome in failing.items() if outcome == "flaky" and key not in accepted
    }
    for file, line, title in sorted(unexpected):
        problems.append(f"new failure not in the baseline: {file}:{line} {title}")
    for file, line, title in sorted(flaky):
        problems.append(
            f"flaky test not in the baseline: {file}:{line} {title}; "
            "a test that passes on retry is not covered by an accepted failure"
        )

    # Precedence: an accepted failure that no longer fails is a stale baseline,
    # never a silent pass. This is checked after the new-failure rules so the
    # message names the real problem.
    for key in sorted(accepted):
        if key not in failing:
            problems.append(
                f"accepted failure {key[0]}:{key[1]} {key[2]} is not in the report; "
                "retire it from scripts/baseline.json (and README.md)"
            )
        elif failing[key] == "expected":
            problems.append(
                f"accepted failure {key[0]}:{key[1]} {key[2]} now passes; "
                "retire it from scripts/baseline.json (and README.md)"
            )
        elif failing[key] == "flaky":
            problems.append(
                f"accepted failure {key[0]}:{key[1]} {key[2]} passes on retry; "
                "make it deterministic or retire it from the baseline"
            )

    stats = report.get("stats", {})
    reported_total = sum(stats.get(key, 0) for key in ("expected", "unexpected", "flaky", "skipped"))
    if reported_total != total:
        problems.append(
            f"the report's stats total {reported_total} does not match its {total} test results"
        )
    if stats.get("expected") != expected["expected_passed"]:
        problems.append(
            f"the report says {stats.get('expected')} tests passed, baseline expects "
            f"{expected['expected_passed']}"
        )

    return problems


# --------------------------------------------------------------------------
# Documentation: the README must state the baseline it is checked against
# --------------------------------------------------------------------------


def readme_markers(baseline: dict) -> list[str]:
    backend = baseline["backend"]
    browser = baseline["browser"]
    markers = [
        f"{backend['passed']} backend tests",
        f"{browser['expected_passed']} passed, {len(browser['accepted_failures'])} failed",
        f"--workers={browser['workers']}",
        f"--retries={browser['retries']}",
        "bash backend/scripts/test-isolated.sh",
        "bash scripts/e2e-disposable.sh",
    ]
    markers.extend(
        f"{entry['file']}:{entry['line']}" for entry in browser["accepted_failures"]
    )
    return markers


def evaluate_docs(readme: str, baseline: dict) -> list[str]:
    return [
        f"README.md does not contain {marker!r}; the published numbers must match "
        "scripts/baseline.json and be labelled as asserted by CI"
        for marker in readme_markers(baseline)
        if marker not in readme
    ]


# --------------------------------------------------------------------------
# Self-check: prove the gate rejects what it claims to reject
# --------------------------------------------------------------------------


def _synthetic_report(baseline: dict, outcome_overrides: dict | None = None) -> dict:
    """Build a report shaped like Playwright's, with the real accepted entries."""
    overrides = outcome_overrides or {}
    accepted_by_file: dict[str, list[dict]] = {}
    for entry in baseline["browser"]["accepted_failures"]:
        accepted_by_file.setdefault(entry["file"], []).append(entry)

    specs: list[dict] = []
    for name, count in baseline["browser"]["test_files"].items():
        entries = accepted_by_file.get(name, [])
        for index in range(count):
            if index < len(entries):
                entry = entries[index]
                line, title = entry["line"], entry["title"]
            else:
                line, title = 1000 + index, f"{name} filler {index + 1}"
            specs.append(
                {
                    "file": name,
                    "line": line,
                    "title": title,
                    "ok": True,
                    "tests": [{"status": overrides.get(title, "expected")}],
                }
            )

    suites = [{"title": "", "specs": specs, "suites": []}]
    statuses = [test["status"] for spec in specs for test in spec["tests"]]
    stats = {
        "expected": statuses.count("expected"),
        "unexpected": statuses.count("unexpected"),
        "flaky": statuses.count("flaky"),
        "skipped": statuses.count("skipped"),
    }
    return {"suites": suites, "errors": [], "stats": stats}


def run_self_check(baseline: dict) -> int:
    browser = baseline["browser"]
    accepted = browser["accepted_failures"]
    # The accepted-set logic must still be exercised now that the real list is
    # empty, so probe it with a synthetic entry rather than skipping the cases.
    probe = copy.deepcopy(baseline)
    if not accepted:
        probe["browser"]["accepted_failures"] = [
            {"file": "cart.spec.ts", "line": 54, "title": "cart.spec.ts filler 1"}
        ]
        probe["browser"]["expected_passed"] = probe["browser"]["total_tests"] - 1
    accepted = probe["browser"]["accepted_failures"]
    first = accepted[0]
    ok_cases: list[tuple[str, bool]] = []
    problems: list[str] = []

    overrides = {entry["title"]: "unexpected" for entry in accepted}
    real_like = _synthetic_report(baseline, overrides)
    ok_cases.append(
        ("accepted set only -> pass", not evaluate_playwright(real_like, probe))
    )

    extra = dict(overrides)
    extra["cart.spec.ts filler 1"] = "unexpected"
    ok_cases.append(
        (
            "one extra failure -> fail",
            any("new failure" in p for p in evaluate_playwright(_synthetic_report(probe, extra), probe)),
        )
    )

    stale = dict(overrides)
    stale[first["title"]] = "expected"
    ok_cases.append(
        (
            "accepted failure now passes -> fail",
            any("now passes" in p for p in evaluate_playwright(_synthetic_report(probe, stale), probe)),
        )
    )

    flaky = dict(overrides)
    flaky[first["title"]] = "flaky"
    ok_cases.append(
        (
            "accepted failure flaky -> fail",
            any("passes on retry" in p for p in evaluate_playwright(_synthetic_report(probe, flaky), probe)),
        )
    )

    missing_file = _synthetic_report(baseline, overrides)
    missing_file["suites"][0]["specs"] = [
        spec for spec in missing_file["suites"][0]["specs"] if spec["file"] != "cart.spec.ts"
    ]
    ok_cases.append(
        (
            "a file produced no results -> fail",
            any("no results" in p for p in evaluate_playwright(missing_file, baseline)),
        )
    )

    load_error = _synthetic_report(baseline, overrides)
    load_error["errors"] = [{"message": "Error: browserType.launch: Executable doesn't exist"}]
    ok_cases.append(
        (
            "report contains a load error -> fail",
            any("load error" in p for p in evaluate_playwright(load_error, baseline)),
        )
    )

    skipped = dict(overrides)
    skipped["cart.spec.ts filler 2"] = "skipped"
    ok_cases.append(
        (
            "skipped test outside the accepted set -> fail",
            any("tests passed" in p for p in evaluate_playwright(_synthetic_report(baseline, skipped), baseline)),
        )
    )

    backend_text = (
        f"{baseline['backend']['passed']} passed, 12 warnings in 27.51s\n"
    )
    ok_cases.append(("backend matching summary -> pass", not evaluate_backend(backend_text, baseline)))
    ok_cases.append(
        (
            "backend one failure -> fail",
            any("1 failed" in p for p in evaluate_backend("528 passed, 1 failed in 27s\n", baseline)),
        )
    )
    ok_cases.append(
        (
            "backend log without a summary -> fail",
            bool(evaluate_backend("no tests ran\n", baseline)),
        )
    )
    readme = " ".join(readme_markers(baseline))
    ok_cases.append(("README with every marker -> pass", not evaluate_docs(readme, baseline)))
    ok_cases.append(
        (
            "README missing a marker -> fail",
            bool(evaluate_docs(readme.replace(f"--workers={baseline['browser']['workers']}", ""), baseline)),
        )
    )

    for name, passed in ok_cases:
        status = "ok" if passed else "FAILED"
        print(f"self-check: {status}: {name}")
        if not passed:
            problems.append(name)

    # Guard against a fixture that passes for the wrong reason: the "extra
    # failure" case must name the extra test.
    extra_problems = evaluate_playwright(_synthetic_report(baseline, extra), baseline)
    if not any("cart.spec.ts filler 1" in problem for problem in extra_problems):
        problems.append("extra-failure case did not name the extra test")

    if problems:
        print(f"self-check: {len(problems)} case(s) failed", file=sys.stderr)
        return FAIL
    print(f"self-check: all {len(ok_cases)} cases behaved as expected")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true")
    subparsers = parser.add_subparsers(dest="command")

    backend = subparsers.add_parser("backend", help="gate a captured pytest log")
    backend.add_argument("--log", required=True, type=Path)

    playwright = subparsers.add_parser("playwright", help="gate a Playwright JSON report")
    playwright.add_argument("--json", required=True, type=Path)

    docs = subparsers.add_parser("docs", help="check README.md against the baseline")
    docs.add_argument("--readme", required=True, type=Path)

    args = parser.parse_args(argv)
    baseline = load_baseline()

    if args.self_check:
        return run_self_check(baseline)

    if args.command == "backend":
        try:
            text = args.log.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"backend: cannot read the log {args.log}: {exc}", file=sys.stderr)
            return FAIL
        problems = evaluate_backend(text, baseline)
    elif args.command == "playwright":
        problems = evaluate_playwright(load_report(args.json), baseline)
    elif args.command == "docs":
        try:
            readme = args.readme.read_text(encoding="utf-8")
        except OSError as exc:
            print(f"docs: cannot read {args.readme}: {exc}", file=sys.stderr)
            return FAIL
        problems = evaluate_docs(readme, baseline)
    else:
        parser.print_help()
        return USAGE

    if problems:
        for problem in problems:
            print(f"baseline: {problem}", file=sys.stderr)
        print(f"baseline: {len(problems)} problem(s); the result does not match the baseline", file=sys.stderr)
        return FAIL
    print("baseline: the result matches scripts/baseline.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
