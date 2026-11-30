"""Typed polars frame from stored raw_rows (shared by worker and API export). Pure."""

from __future__ import annotations

import polars as pl

_DTYPES: dict[str, pl.DataType] = {
    "number": pl.Float64,
    "currency": pl.Float64,
    "text": pl.Utf8,
    "bool": pl.Boolean,
}


def build_frame(rows: list[dict], fields: list[dict]) -> pl.DataFrame:
    """Typed polars frame from stored rows.

    rows: ``[{"row_index": int, "data": {field_key: value}}]`` in row_index order.
    fields: ``[{"key": str, "data_type": str}]`` in template order.
    Strict casts: a value that does not match its declared type raises (fails the run)
    instead of silently becoming null.
    """
    cols = [pl.Series("row_index", [r["row_index"] for r in rows], dtype=pl.Int64)]
    for f in fields:
        key, dtype = f["key"], f["data_type"]
        values = [r["data"].get(key) for r in rows]
        if dtype == "date":
            s = pl.Series(key, values, dtype=pl.Utf8).str.to_date("%Y-%m-%d", strict=True)
        else:
            s = pl.Series(key, values, dtype=_DTYPES[dtype], strict=True)
        cols.append(s)
    return pl.DataFrame(cols)
