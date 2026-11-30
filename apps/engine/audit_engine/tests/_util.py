"""Small helpers shared by audit tests (not a test itself)."""

from __future__ import annotations

import polars as pl


def refs(df: pl.DataFrame) -> list[int]:
    """row_index values for df rows; positional index if no row_index column."""
    if "row_index" in df.columns:
        return [int(i) for i in df.get_column("row_index").to_list()]
    return list(range(df.height))


def with_ref(df: pl.DataFrame) -> pl.DataFrame:
    """Return a copy of df with a '__ref' column holding row_index (or positional index)."""
    if "row_index" in df.columns:
        return df.with_columns(pl.col("row_index").cast(pl.Int64).alias("__ref"))
    return df.with_row_index("__ref").with_columns(pl.col("__ref").cast(pl.Int64))
