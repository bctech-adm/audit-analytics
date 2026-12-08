"""Audit orchestration. Pure: no DB, no network. See docs/ENGINE.md."""

from __future__ import annotations

import time

import polars as pl

from audit_engine._types import RunResult, TestResult
from audit_engine.tests.registry import get_test, required_datasets, required_roles


class MissingRoleError(ValueError):
    """Raised when the template does not provide a role a test needs."""


class MissingDatasetError(ValueError):
    """Raised when a test needs an auxiliary dataset (e.g. the TB) that was not supplied."""


def run_audit(
    df: pl.DataFrame,
    roles: dict[str, str],
    test_codes: list[str],
    params: dict[str, dict] | None = None,
    datasets: dict[str, tuple[pl.DataFrame, dict[str, str]]] | None = None,
) -> RunResult:
    """Run the requested audit tests over a read-only dataset.

    Args:
        df: ingested dataset (never mutated).
        roles: maps a role name ("amount", "date", "id", ...) to a column in ``df``.
        test_codes: which registered tests to run.
        params: per-test parameters, keyed by test_code.
        datasets: auxiliary read-only datasets by name, each ``(df, roles)``.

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
        call_params = p
        aux = required_datasets(code)
        if aux:
            absent = [n for n in aux if n not in (datasets or {})]
            if absent:
                raise MissingDatasetError(f"test '{code}' needs datasets {absent}")
            call_params = {**p, "_datasets": {n: datasets[n] for n in aux}}
        start = time.perf_counter()
        findings = test(df, roles, call_params)  # pure function; must not mutate df
        duration_ms = int((time.perf_counter() - start) * 1000)
        results.append(TestResult(code, p, findings, duration_ms))

    return RunResult(results=results)
