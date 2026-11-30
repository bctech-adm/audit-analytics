"""Read an uploaded file (CSV / XLSX) into an all-string DataFrame.

Step 1 of docs/MAPPING.md. Pure apart from reading the given file.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl


def read_table(path: str | Path) -> pl.DataFrame:
    """Read a .csv or .xlsx file into a DataFrame where every column is Utf8.

    - CSV: auto-detect ',' or ';' separator; UTF-8 (with/without BOM).
    - XLSX: sheet named "Data" if present, else the first sheet; first row = headers.
      Excel dates -> ISO "YYYY-MM-DD" (or "YYYY-MM-DDTHH:MM:SS" if time != 00:00),
      integral floats -> "123", other numbers -> str(value).
    - Headers stripped; blank cells -> null; fully blank rows dropped.
    Raises ValueError for unsupported extensions or a file without a header row.
    """
    raise NotImplementedError("reader — see docs/MAPPING.md")


def source_signature(headers: list[str]) -> str:
    """SHA-256 hex of the normalized (lower-cased, stripped, sorted) header set.

    Used to look up a saved mapping_profile for same-shape uploads.
    """
    raise NotImplementedError("reader — see docs/MAPPING.md")
