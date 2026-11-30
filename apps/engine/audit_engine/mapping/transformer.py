"""Apply a CONFIRMED mapping to raw data → canonical template columns.

Deterministic & replayable. Driven by declarative transform rules (stored as
mapping_rules.transform_json) so every run is auditable. See docs/MAPPING.md.
"""

from __future__ import annotations

import polars as pl


def transform(df: pl.DataFrame, rules: list[dict]) -> pl.DataFrame:
    """Transform raw df into the canonical template shape.

    rules: list of {source_column, target_field, transform} where transform is
    a declarative spec, e.g.:
        {"kind": "number", "decimal": ",", "thousands": "."}
        {"kind": "date", "format": "%d/%m/%Y"}
        {"kind": "sign_from_columns", "debit": "D", "credit": "K"}
        {"kind": "rename"}  # straight copy

    Returns a new DataFrame; never mutates the input.

    TODO: implement each transform kind. Unknown kinds must raise, not guess.
    """
    raise NotImplementedError("mapping transform — see docs/MAPPING.md")
