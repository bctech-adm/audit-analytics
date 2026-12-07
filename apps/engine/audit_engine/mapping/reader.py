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

from audit_engine.mapping.pdf import read_pdf_grid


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


Grid = list[list[str | None]]  # sheet cells as strings, file row order, blank -> None


def _decode_csv(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path.name}: CSV must be UTF-8 encoded") from exc


def _csv_rows(text: str, delimiter: str) -> Grid:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    return [[_cell_to_str(c) for c in row] for row in reader]


def _read_csv_rows(path: Path) -> Grid:
    text = _decode_csv(path)
    first_line = next((ln for ln in text.splitlines() if ln.strip()), "")
    return _csv_rows(text, ";" if first_line.count(";") > first_line.count(",") else ",")


def _read_xlsx_rows(path: Path) -> Grid:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb["Data"] if "Data" in wb.sheetnames else wb[wb.sheetnames[0]]
        return [[_cell_to_str(c) for c in row] for row in ws.iter_rows(values_only=True)]
    finally:
        wb.close()


def read_grids(path: str | Path) -> tuple[dict[str, Grid], str | None]:
    """({sheet name: raw grid}, csv delimiter) for layout detection (mapping.layout).

    XLSX: all visible sheets, delimiter None. PDF: one grid named "" (mapping.pdf). CSV: one grid named "", delimiter = the most
    frequent of ',' ';' tab over the first 60 lines (titles above the header carry none).
    """
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".csv":
        text = _decode_csv(p)
        head = "\n".join(text.splitlines()[:60])
        # ';' files use ',' as decimal separator: any line with >= 2 ';' settles it
        semi = any(ln.count(";") >= 2 for ln in head.splitlines())
        delimiter = ";" if semi else max(",\t", key=head.count)
        return {"": _csv_rows(text, delimiter)}, delimiter
    if ext == ".pdf":
        return {"": read_pdf_grid(p)}, None
    if ext != ".xlsx":
        raise ValueError(f"unsupported file extension: {ext or '(none)'}")
    from openpyxl import load_workbook

    wb = load_workbook(p, read_only=True, data_only=True)
    try:
        return {
            ws.title: [[_cell_to_str(c) for c in row] for row in ws.iter_rows(values_only=True)]
            for ws in wb.worksheets
            if ws.sheet_state == "visible"
        }, None
    finally:
        wb.close()


def read_grid(path: str | Path, sheet: str, delimiter: str | None) -> Grid:
    """One grid of the file, read exactly as a stored layout says."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return _csv_rows(_decode_csv(p), delimiter or ",")
    grids, _ = read_grids(p)
    if sheet not in grids:
        raise ValueError(f"sheet not found: {sheet!r}")
    return grids[sheet]


def first_row(grid: Grid) -> int | None:
    """Index of the first row with any non-blank cell."""
    return next((i for i, r in enumerate(grid) if any(c is not None for c in r)), None)


def split_grid(grid: Grid, start: int) -> tuple[dict[str, int], list[tuple[int, list[str | None]]]]:
    """({column name: cell position}, non-blank rows below header row ``start``).

    Rows are (grid index, cells padded to equal width). Duplicate headers get a " (2)",
    " (3)", ... suffix in file order.
    """
    header = grid[start]
    width = max(len(r) for r in grid[start:])
    rows = [
        (i, r + [None] * (width - len(r)))
        for i, r in enumerate(grid[start + 1 :], start + 1)
        if any(c is not None for c in r)
    ]
    columns: dict[str, int] = {}
    for i in range(width):
        base = ((header[i] if i < len(header) else None) or "").strip()
        if not base:
            # unnamed column: drop if entirely empty, else give a stable name
            if all(r[i] is None for _, r in rows):
                continue
            base = f"column_{i + 1}"
        name, n = base, 1
        while name in columns:
            n += 1
            name = f"{base} ({n})"
        columns[name] = i
    return columns, rows


def read_table(path: str | Path) -> pl.DataFrame:
    """Read a .csv or .xlsx file into a DataFrame where every column is Utf8.

    Layout-free: header = first non-blank row. Kept for uploads made before layouts existed
    (uploads.layout is NULL); new uploads are read through mapping.layout.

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
        grid = _read_csv_rows(p)
    elif ext == ".xlsx":
        grid = _read_xlsx_rows(p)
    else:
        raise ValueError(f"unsupported file extension: {ext or '(none)'}")
    start = first_row(grid)
    if start is None:
        raise ValueError("file has no header row")
    columns, rows = split_grid(grid, start)
    return pl.DataFrame(
        {n: [r[i] for _, r in rows] for n, i in columns.items()},
        schema=dict.fromkeys(columns, pl.Utf8),
    )


def source_signature(headers: list[str]) -> str:
    """SHA-256 hex of the normalized (lower-cased, stripped, sorted) header set.

    Used to look up a saved mapping_profile for same-shape uploads.
    """
    normalized = sorted({h.strip().lower() for h in headers})
    return hashlib.sha256("\n".join(normalized).encode("utf-8")).hexdigest()
