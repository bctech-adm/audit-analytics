"""Read the tables of a text PDF (ledger, trial balance, bank statement) into one raw grid.

Deterministic: only the text and its position in the file are used (no OCR, no LLM). The result
goes through the same layout / mapping / validation steps as a spreadsheet. A PDF has no real
cells, so the extraction must be agreed to the totals of the document (docs/MAPPING.md).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

Grid = list[list[str | None]]
Band = tuple[float, float]  # x0, x1 of one column

MAX_PAGES = 300
_MIN_CELLS = 3  # a line with fewer cells is a title, a wrapped text or a footer


def read_pdf_grid(path: str | Path) -> Grid:
    """Rows of all pages in reading order. ValueError when there is no usable text."""
    stat = Path(path).stat()
    return _read(str(path), stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=4)  # extraction is slow and the stored file is immutable
def _read(path: str, _mtime: int, _size: int) -> Grid:
    import pdfplumber

    try:
        pdf = pdfplumber.open(path)
    except Exception as exc:  # pdfminer raises many types (damaged, password, not a PDF)
        raise ValueError("PDF tidak dapat dibuka (rusak atau memakai kata sandi)") from exc
    with pdf:
        if len(pdf.pages) > MAX_PAGES:
            raise ValueError(
                f"PDF memiliki {len(pdf.pages)} halaman; maksimal {MAX_PAGES}. "
                "Bagi per periode atau minta Excel/CSV dari klien"
            )
        pages: list[Grid | list[list[dict]]] = []
        ruled = []
        for page in pdf.pages:
            table = _ruled_page(page)
            ruled.append(table is not None)
            pages.append(table if table is not None else _lines(page))
            page.close()
    if not any(pages):
        raise ValueError(
            "PDF tidak memuat teks (kemungkinan hasil pindai/scan). "
            "Minta PDF asli dari sistem atau file Excel/CSV"
        )
    free = [ln for p, is_ruled in zip(pages, ruled, strict=True) if not is_ruled for ln in p]
    bands = _bands(free)
    grid: Grid = []
    for page, is_ruled in zip(pages, ruled, strict=True):
        grid += page if is_ruled else _to_rows(page, bands)
    return grid


def _ruled_page(page) -> Grid | None:
    """Rows of a page whose tables are drawn with lines; None when they are not."""
    tables = [
        t for t in page.find_tables() if len(t.rows) > 1 and max(len(r.cells) for r in t.rows) > 2
    ]
    if not tables:
        return None
    parts: list[tuple[float, list[list[str | None]]]] = []
    for t in tables:
        rows = [[_clean(c) for c in row] for row in t.extract()]
        parts.append((t.bbox[1], rows))
    for line in _lines(page):
        mid = (line[0]["top"] + line[0]["bottom"]) / 2
        if not any(t.bbox[1] <= mid <= t.bbox[3] for t in tables):
            parts.append((line[0]["top"], [[" ".join(c["text"] for c in line)]]))
    return [row for _, rows in sorted(parts, key=lambda p: p[0]) for row in rows]


def _clean(cell: str | None) -> str | None:
    return " ".join(cell.split()) or None if cell else None


def _lines(page) -> list[list[dict]]:
    """Text lines of a page, each a list of cells {x0, x1, top, bottom, text}.

    Words closer than 0.8 x the text height belong to one cell (a monospaced blank is 0.6 x).
    """
    lines: list[list[dict]] = []
    for w in sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"])):
        if lines and abs(w["top"] - lines[-1][0]["top"]) <= 3:
            lines[-1].append(w)
        else:
            lines.append([w])
    out = []
    for words in lines:
        cells: list[dict] = []
        for w in sorted(words, key=lambda w: w["x0"]):
            height = w["bottom"] - w["top"]
            if cells and w["x0"] - cells[-1]["x1"] < 0.8 * height:
                cells[-1]["text"] += " " + w["text"]
                cells[-1]["x1"] = max(cells[-1]["x1"], w["x1"])
            else:
                cells.append({k: w[k] for k in ("x0", "x1", "top", "bottom", "text")})
        out.append(cells)
    return out


def _bands(lines: list[list[dict]]) -> list[Band]:
    """Columns = x ranges separated by (almost) empty vertical strips in the table lines."""
    table = [ln for ln in lines if len(ln) >= _MIN_CELLS]
    if not table:
        return []
    width = int(max(c["x1"] for ln in table for c in ln)) + 2
    cover = [0] * width
    for ln in table:
        for c in ln:
            for x in range(max(0, int(c["x0"])), int(c["x1"]) + 1):
                cover[x] += 1
    allowed = int(0.02 * len(table))  # a few overlong texts may cross a gap
    bands: list[Band] = []
    start = None
    for x, n in enumerate([*cover, 0]):
        if n > allowed and start is None:
            start = x
        elif n <= allowed and start is not None:
            bands.append((start, x))
            start = None
    return bands


def _band_of(cell: dict, bands: list[Band]) -> int:
    """Band with the largest overlap; the nearest one when there is none."""

    def fit(i: int) -> tuple[float, int]:
        x0, x1 = bands[i]
        return min(cell["x1"], x1) - max(cell["x0"], x0), -i

    return max(range(len(bands)), key=fit)


def _to_rows(lines: list[list[dict]], bands: list[Band]) -> Grid:
    rows: Grid = []
    above: dict | None = None  # {"row", "bottom", "x0": {band: x0}} of the table line above
    for cells in lines:
        if not bands:
            rows.append([" ".join(c["text"] for c in cells)])
            continue
        row: list[str | None] = [None] * len(bands)
        left: dict[int, float] = {}
        for c in cells:
            i = _band_of(c, bands)
            row[i] = c["text"] if row[i] is None else f"{row[i]} {c['text']}"
            left.setdefault(i, c["x0"])
        top, bottom = cells[0]["top"], cells[0]["bottom"]
        if len(cells) == 1 and above:
            # wrapped text: one cell right below, aligned with a text of the line above
            ((i, x0),) = left.items()
            if (
                i > 0
                and above["row"][i] is not None
                and abs(above["x0"][i] - x0) <= 2
                and top - above["bottom"] < 0.6 * (bottom - top)
                and not any(ch.isdigit() for ch in row[i][:1])
            ):
                above["row"][i] += " " + row[i]
                above["bottom"] = bottom
                continue
        rows.append(row)
        above = {"row": row, "bottom": bottom, "x0": left} if len(cells) >= _MIN_CELLS else None
    return rows
