"""Test registry: maps test_code -> callable, with its required roles.

A test registers itself:

    @register("duplicates", roles=["id"])
    def duplicates(df, roles, params) -> list[Finding]: ...
"""

from __future__ import annotations

from collections.abc import Callable

import polars as pl

from audit_engine._types import Finding

TestFn = Callable[[pl.DataFrame, dict, dict], list[Finding]]

_REGISTRY: dict[str, TestFn] = {}
_ROLES: dict[str, list[str]] = {}


def register(code: str, roles: list[str]):
    def deco(fn: TestFn) -> TestFn:
        if code in _REGISTRY:
            raise ValueError(f"duplicate test code: {code}")
        _REGISTRY[code] = fn
        _ROLES[code] = roles
        return fn

    return deco


def get_test(code: str) -> TestFn:
    try:
        return _REGISTRY[code]
    except KeyError as e:
        raise KeyError(f"unknown test code: {code}") from e


def required_roles(code: str) -> list[str]:
    return _ROLES.get(code, [])


def all_tests() -> list[str]:
    return sorted(_REGISTRY)
