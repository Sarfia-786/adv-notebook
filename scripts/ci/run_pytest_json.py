#!/usr/bin/env python3
"""Run pytest and emit a deterministic JSON test report for verify-pr-evidence.mjs."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pytest


class JsonReportPlugin:
    """Collects exact test pass/fail/skip/error counts during a pytest run."""

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.errors = 0
        self.outcomes: list[dict[str, str]] = []

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call":
            if report.passed:
                self.passed += 1
            elif report.failed:
                self.failed += 1
            elif report.skipped:
                self.skipped += 1
            self.outcomes.append({"nodeid": report.nodeid, "outcome": report.outcome})
        elif report.when in ("setup", "teardown"):
            if report.failed:
                self.errors += 1
                self.outcomes.append({"nodeid": report.nodeid, "outcome": "error"})
            elif report.skipped and report.when == "setup":
                self.skipped += 1
                self.outcomes.append({"nodeid": report.nodeid, "outcome": "skipped"})


def main() -> int:
    parser = argparse.ArgumentParser(description="Run pytest and emit JSON summary.")
    parser.add_argument("--report", required=True, help="Output JSON report file path")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    pytest_args = list(args.pytest_args)
    if pytest_args and pytest_args[0] == "--":
        pytest_args = pytest_args[1:]

    plugin = JsonReportPlugin()
    started = time.perf_counter()
    exit_code = int(pytest.main(pytest_args, plugins=[plugin]))
    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)

    total = plugin.passed + plugin.failed + plugin.skipped + plugin.errors
    payload = {
        "total": total,
        "passed": plugin.passed,
        "failed": plugin.failed,
        "skipped": plugin.skipped,
        "errors": plugin.errors,
        "duration_ms": duration_ms,
        "exit_code": exit_code,
    }
    out_path = Path(args.report)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
