"""Audit tests. Importing a test module registers it via @register.

Add new tests here so they self-register when audit_engine is imported.
"""

from audit_engine.tests import (
    aging,
    benford,
    contra_accounts,
    duplicates,
    fuzzy_duplicates,
    gaps,
    gaps_dates,
    gl_running_balance,
    je_balance,
    je_risk_screening,
    join_match,
    outliers,
    sampling_mus,
    sampling_random,
    stratification,
    summarization,
    tb_fluctuation,
    tb_rollforward,
)

__all__ = [
    "aging",
    "benford",
    "contra_accounts",
    "duplicates",
    "fuzzy_duplicates",
    "gaps",
    "gaps_dates",
    "gl_running_balance",
    "je_balance",
    "je_risk_screening",
    "join_match",
    "outliers",
    "sampling_mus",
    "sampling_random",
    "stratification",
    "summarization",
    "tb_fluctuation",
    "tb_rollforward",
]
