"""Audit orchestration. Pure: no DB, no network. See docs/ENGINE.md."""

from __future__ import annotations

import time

import polars as pl

from audit_engine._types import RunResult, TestResult
from audit_engine.tests.registry import get_test, required_roles


class MissingRoleError(ValueError):
    """Raised when the template does not provide a role a test needs."""


def run_audit(
    df: pl.DataFrame,
    roles: dict[str, str],
    test_codes: list[str],
    params: dict[str, dict] | None = None,
) -> RunResult:
    """Run the requested audit tests over a read-only dataset.

    Args:
        df: ingested dataset (never mutated).
        roles: maps a role name ("amount", "date", "id", ...) to a column in ``df``.
        test_codes: which registered tests to run.
        params: per-test parameters, keyed by test_code.

    Returns:
        RunResult with one TestResult per test. Persistence is the worker's job.
    """
    params = params or {}
    results: list[TestResult] = []

    for code in test_codes:
        test = get_test(code)
        needed = required_roles(code)
        missing = [r for r in needed if r not in roles]
        if missing:
            raise MissingRoleError(f"test '{code}' needs roles {missing}")

        p = params.get(code, {})
        start = time.perf_counter()
        findings = test(df, roles, p)  # pure function; must not mutate df
        duration_ms = int((time.perf_counter() - start) * 1000)
        results.append(TestResult(code, p, findings, duration_ms))

    return RunResult(results=results)
