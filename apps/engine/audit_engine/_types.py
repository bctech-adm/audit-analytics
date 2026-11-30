"""Shared types for the engine. Kept tiny and dependency-light."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class DataType(str, Enum):
    DATE = "date"
    NUMBER = "number"
    CURRENCY = "currency"
    TEXT = "text"
    BOOL = "bool"


@dataclass
class Finding:
    """One result row from an audit test."""

    severity: Severity
    summary: str
    row_refs: list[int] = field(default_factory=list)  # row_index values in raw_rows
    data: dict = field(default_factory=dict)            # test-specific detail (e.g. digit stats)


@dataclass
class TestResult:
    test_code: str
    params: dict
    findings: list[Finding]
    duration_ms: int


@dataclass
class RunResult:
    results: list[TestResult]
    # worker turns this into audit_runs / audit_findings / audit_log rows
