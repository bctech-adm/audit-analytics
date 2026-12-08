"""A3 tick marks in KKP exports: the marks text per target and the legend + cross-ref section.

``tm`` = ``{"legend": [{symbol, meaning}], "marks": [{ref, data: {symbols, note}}],
"xrefs": [{ref, data: {from_ref, to_ref}}]}`` (current entries, as in GET /workpaper).
"""

from __future__ import annotations

from openpyxl.worksheet.worksheet import Worksheet

from audit_engine.reports.kkp_je import BOLD, _header
from audit_engine.tickmarks import target_label


def marks_text(tm: dict | None, target: str) -> str:
    """``"✓ Σ — catatan"`` for one target, "" if it has no marks."""
    m = next((m for m in (tm or {}).get("marks", []) if m["ref"] == target), None)
    if not m:
        return ""
    text = " ".join(m["data"]["symbols"])
    return f"{text} — {m['data']['note']}" if m["data"].get("note") else text


def legend_section(ws: Worksheet, row: int, tm: dict) -> None:
    """Engagement tick-mark legend, then every cross-reference, starting at `row`."""
    ws.cell(row, 1, "Tick mark engagement").font = BOLD
    _header(ws, row + 1, ["Simbol", "Arti", "Dipakai"])
    r = row + 2
    for s in tm.get("legend", []):
        ws.cell(r, 1, s["symbol"])
        ws.cell(r, 2, s["meaning"])
        ws.cell(r, 3, s.get("used", 0))
        r += 1
    r += 1
    ws.cell(r, 1, "Referensi silang").font = BOLD
    _header(ws, r + 1, ["No", "Dari", "Ke"])
    r += 2
    if not tm.get("xrefs"):
        ws.cell(r, 1, "— belum ada referensi silang —")
    for x in tm.get("xrefs", []):
        ws.cell(r, 1, x["ref"])
        ws.cell(r, 2, target_label(x["data"]["from_ref"]))
        ws.cell(r, 3, target_label(x["data"]["to_ref"]))
        r += 1
