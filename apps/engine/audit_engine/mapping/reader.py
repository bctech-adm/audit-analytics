"""Read an uploaded file (CSV / XLSX) into an all-string DataFrame.

Step 1 of docs/MAPPING.md. Pure apart from reading the given file.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime
from pathlib import Path

import polars as pl


def _cell_to_str(value: object) -> str | None:
    """Convert one raw cell to str; blank -> None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.time() == datetime.min.time():
            return value.date().isoformat()
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = str(value)
    return text if text.strip() else None


def _read_csv_rows(path: Path) -> list[list[str | None]]:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path.name}: CSV must be UTF-8 encoded") from exc
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    return [[_cell_to_str(c) for c in row] for row in reader]


def _read_xlsx_rows(path: Path) -> list[list[str | None]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["Data"] if "Data" in wb.sheetnames else wb[wb.sheetnames[0]]
        return [[_cell_to_str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def read_table(path: str | Path) -> pl.DataFrame:
    """Read a .csv or .xlsx file into a DataFrame where every column is Utf8.

    - CSV: auto-detect ',' or ';' separator; UTF-8 (with/without BOM).
    - XLSX: sheet named "Data" if present, else the first sheet; first row = headers.
      Excel dates -> ISO "YYYY-MM-DD" (or "YYYY-MM-DDTHH:MM:SS" if time != 00:00),
      integral floats -> "123", other numbers -> str(value).
    - Headers stripped; blank cells -> null; fully blank rows dropped.
    Raises ValueError for unsupported extensions or a file without a header row.
    """
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".csv":
        rows = _read_csv_rows(p)
    elif ext == ".xlsx":
        rows = _read_xlsx_rows(p)
    else:
        raise ValueError(f"unsupported file extension: {ext or '(none)'}")

    # header row = first row that has any non-blank cell
    start = next((i for i, r in enumerate(rows) if any(c is not None for c in r)), None)
    if start is None:
        raise ValueError("file has no header row")
    header_cells = rows[start]
    body = rows[start + 1 :]
    width = max([len(header_cells), *(len(r) for r in body)])

    def cell(row: list[str | None], i: int) -> str | None:
        return row[i] if i < len(row) else None

    names: list[str] = []
    keep: list[int] = []
    for i in range(width):
        name = (cell(header_cells, i) or "").strip()
        if not name:
            # unnamed column: drop if entirely empty, else give a stable name
            if all(cell(r, i) is None for r in body):
                continue
            name = f"column_{i + 1}"
        names.append(name)
        keep.append(i)
    if len(set(names)) != len(names):
        raise ValueError("duplicate column headers in file")

    data_rows = [r for r in body if any(c is not None for c in r)]
    cols = {n: [cell(r, i) for r in data_rows] for n, i in zip(names, keep, strict=True)}
    return pl.DataFrame(cols, schema=dict.fromkeys(names, pl.Utf8))


def source_signature(headers: list[str]) -> str:
    """SHA-256 hex of the normalized (lower-cased, stripped, sorted) header set.

    Used to look up a saved mapping_profile for same-shape uploads.
    """
    normalized = sorted({h.strip().lower() for h in headers})
    return hashlib.sha256("\n".join(normalized).encode("utf-8")).hexdigest()
