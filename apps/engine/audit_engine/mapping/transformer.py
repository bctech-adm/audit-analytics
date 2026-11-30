"""Apply a CONFIRMED mapping to raw data → canonical template columns.

Deterministic & replayable. Driven by declarative transform rules (stored as
mapping_rules.transform_json) so every run is auditable. See docs/MAPPING.md.
"""

from __future__ import annotations

import polars as pl


def transform(df: pl.DataFrame, rules: list[dict]) -> pl.DataFrame:
    """Transform raw df (all Utf8 columns) into the canonical template shape.

    rules: list of {source_column, target_field, transform} where transform is
    a declarative spec. Supported kinds (frozen, docs/API.md):
        {"kind": "rename"}                                   straight copy (trimmed string)
        {"kind": "number", "decimal": ",", "thousands": "."} ID/EN number -> "1000000.5"
        {"kind": "date", "format": "%d/%m/%Y"}               -> ISO "YYYY-MM-DD"
        {"kind": "map", "values": {"DB": "D", "CR": "K"}}    value mapping (unmapped kept)
        {"kind": "debit_credit_amount", "debit": "<col>", "credit": "<col>",
         "decimal": ",", "thousands": "."}                   -> abs amount of the non-zero side
        {"kind": "debit_credit_direction", "debit": "<col>", "credit": "<col>",
         "decimal": ",", "thousands": ".", "debit_value": "D", "credit_value": "K"}
    For debit_credit_* kinds source_column may be None.

    Output: a NEW DataFrame with exactly one Utf8 column per rule (named
    target_field, in rules order). Values that cannot be parsed are passed
    through unchanged so the validator can report them precisely. Empty -> null.
    Unknown kinds, missing source columns, or duplicate targets raise ValueError.
    Never mutates the input.
    """
    raise NotImplementedError("mapping transform — see docs/MAPPING.md")
