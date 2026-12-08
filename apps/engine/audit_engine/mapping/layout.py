"""File layout: which sheet/row holds the header and which rows are not data.

Lets client files be read as received (titles above the header, opening-balance, subtotal
and repeated-header rows) without editing them. ``detect_layout`` only SUGGESTS; the layout
is stored on the upload, shown to the human and logged before anything is ingested.
Deterministic. See docs/MAPPING.md.

Layout (JSON, uploads.layout):
    {"sheet": "GL_new",               # "" for CSV
     "delimiter": null,               # CSV only
     "header_row": 15,                # 1-based file row
     "skip": [SkipRule],              # first matching rule excludes the row
     "fill_down": ["No Jurnal"]}      # blank cells take the value of the kept row above
SkipRule:
    {"kind": "repeated_header"}                  the row repeats the header
    {"kind": "blank", "columns": [...]}          all listed columns are blank
    {"kind": "total", "blank_column": "Tanggal"} that column is blank and some cell starts
                                                 with total/jumlah/saldo awal/saldo akhir/...
                                                 (or the column itself starts with such a word)
    {"kind": "text_only", "date_column": ..., "columns": [...]}
                                                 no date in the date column and all listed
                                                 columns blank (PDF page titles and footers)
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import polars as pl

from audit_engine.mapping.detector import SYNONYMS, Suggestion, field_score, suggest
from audit_engine.mapping.reader import Grid, first_row, split_grid

HEADER_SCAN_ROWS = 60
_TOTAL = re.compile(
    r"\s*(sub\s*-?\s*total|grand\s+total|total|jumlah|saldo\s+(awal|akhir)"
    r"|(opening|beginning|closing|ending)\s+balance)\b",
    re.IGNORECASE,
)


_DATE_LIKE = re.compile(r"\s*\d{1,4}[-/. ](\d{1,2}|[A-Za-z]{3,9})\b")


@dataclass
class ReadResult:
    df: pl.DataFrame  # all Utf8, kept rows only
    source_rows: list[int]  # 1-based file row of each kept row
    excluded: list[dict]  # [{"row": 1-based file row, "reason": skip kind, "cells": [...]}]


def _header_score(row: list[str | None], fields: list[dict]) -> float:
    """Sum over template fields of the best matching cell in the row."""
    targets = [(f, SYNONYMS.get(f["key"], [])) for f in fields]
    if any(f["key"] == "amount" for f in fields):  # separate Debit/Kredit columns count too
        targets += [({"key": k}, SYNONYMS[k]) for k in ("debit", "credit")]
    cells = [c for c in row if c is not None and len(c) <= 60]
    return sum(max((field_score(c, f, syn) for c in cells), default=0.0) for f, syn in targets)


def _best_header(grid: Grid, fields: list[dict]) -> tuple[float, int | None]:
    """(score, row index); the first non-blank row when nothing matches."""
    best, at = 0.0, first_row(grid)
    for i, row in enumerate(grid[:HEADER_SCAN_ROWS]):
        score = _header_score(row, fields) if sum(c is not None for c in row) > 1 else 0.0
        if score > best:
            best, at = score, i
    return best, at


def suggest_skip(
    suggestions: list[Suggestion], fields: list[dict], pdf: bool = False
) -> list[dict]:
    """Skip rules derived from the suggested column mapping."""
    types = {f["key"]: f["data_type"] for f in fields}
    money: list[str] = []
    dates: list[str] = []
    account = None
    for s in suggestions:
        if s.transform and s.transform["kind"] == "debit_credit_amount":
            money += [s.transform["debit"], s.transform["credit"]]
        elif s.source_column is None or s.target_field is None:
            continue
        elif types[s.target_field] == "currency" and s.target_field != "balance":
            money.append(s.source_column)
        elif types[s.target_field] == "date" and s.source_column not in dates:
            dates.append(s.source_column)
        elif s.target_field == "account_no":
            account = s.source_column
    rules: list[dict] = [{"kind": "repeated_header"}]
    if money:
        rules.append({"kind": "blank", "columns": [*dates, *money]})
    anchor = dates[0] if dates else account
    if anchor:
        rules.append({"kind": "total", "blank_column": anchor})
    if pdf and money and dates:
        rules.append({"kind": "text_only", "date_column": dates[0], "columns": money})
    return rules


def detect_layout(
    grids: dict[str, Grid],
    delimiter: str | None,
    fields: list[dict],
    sheet: str | None = None,
    header_row: int | None = None,
    pdf: bool = False,
) -> dict:
    """Suggest the layout: sheet + row whose cells best match the template fields.

    A sheet named "Data" (filled templates) wins when it matches at all. ``sheet`` and
    ``header_row`` (1-based) fix the human's choice; the rest is still suggested.
    """
    if sheet is not None and sheet not in grids:
        raise ValueError(f"sheet not found: {sheet!r}")
    scored = {
        name: _best_header(grid, fields)
        for name, grid in grids.items()
        if sheet in (None, name) and first_row(grid) is not None
    }
    if not scored:
        raise ValueError("file has no header row")
    best = max(scored, key=lambda n: scored[n][0])  # ties: first sheet
    if "Data" in scored and scored["Data"][0] > 0:
        best = "Data"
    layout = {
        "sheet": best,
        "delimiter": delimiter,
        "header_row": header_row or scored[best][1] + 1,
        "skip": [],
        "fill_down": [],
    }
    df = apply_layout(grids[best], layout).df
    suggestions = suggest(df.columns, df.head(200).to_dicts(), fields)
    layout["skip"] = suggest_skip(suggestions, fields, pdf)
    return layout


def apply_layout(grid: Grid, layout: dict) -> ReadResult:
    """Read ``grid`` as the layout says. ValueError when the layout does not fit the file."""
    start = layout["header_row"] - 1
    if not 0 <= start < len(grid) or all(c is None for c in grid[start]):
        raise ValueError(f"header row {start + 1} is blank or outside the file")
    columns, rows = split_grid(grid, start)

    def pos(name: str | None) -> int:
        if name not in columns:
            raise ValueError(f"layout column not found: {name!r}")
        return columns[name]

    header = [c for c in grid[start] if c is not None]
    skip = []  # (kind, cell positions)
    for rule in layout["skip"]:
        kind = rule.get("kind")
        if kind == "repeated_header":
            skip.append((kind, []))
        elif kind == "blank" and rule.get("columns"):
            skip.append((kind, [pos(c) for c in rule["columns"]]))
        elif kind == "total":
            skip.append((kind, [pos(rule.get("blank_column"))]))
        elif kind == "text_only" and rule.get("columns"):
            cells = [pos(rule.get("date_column")), *(pos(c) for c in rule["columns"])]
            skip.append((kind, cells))
        else:
            raise ValueError(f"invalid skip rule: {rule}")

    def reason(row: list[str | None]) -> str | None:
        for kind, cells in skip:
            if kind == "repeated_header":
                hit = [c for c in row if c is not None] == header
            elif kind == "total":
                anchor = row[cells[0]]
                hit = (
                    any(c and _TOTAL.match(c) for c in row)
                    if anchor is None
                    else bool(_TOTAL.match(anchor))
                )
            elif kind == "text_only":
                hit = not _DATE_LIKE.match(row[cells[0]] or "") and all(
                    row[i] is None for i in cells[1:]
                )
            else:
                hit = all(row[i] is None for i in cells)
            if hit:
                return kind
        return None

    kept: list[list[str | None]] = []
    source_rows: list[int] = []
    excluded: list[dict] = []
    for i, row in rows:
        why = reason(row)
        if why:
            excluded.append(
                {"row": i + 1, "reason": why, "cells": [row[c] for c in columns.values()]}
            )
        else:
            kept.append(row)
            source_rows.append(i + 1)
    df = pl.DataFrame(
        {n: [r[i] for r in kept] for n, i in columns.items()},
        schema=dict.fromkeys(columns, pl.Utf8),
    )
    for name in layout["fill_down"]:
        pos(name)  # raises when missing
        df = df.with_columns(pl.col(name).forward_fill())
    return ReadResult(df, source_rows, excluded)
