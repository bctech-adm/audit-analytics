"""A3 tick marks & cross-references: legend overlay, targets, backlinks, lead-sheet export."""

import io

import pytest
from openpyxl import load_workbook

from audit_engine.lead_sheets import lead_sheets
from audit_engine.reports.lead_sheets import build_lead_sheets
from audit_engine.tickmarks import (
    DEFAULT_LEGEND,
    backlinks,
    legend,
    parse_target,
    target_label,
)


def _mark(target, *symbols):
    return {"ref": target, "data": {"symbols": list(symbols), "note": ""}}


def test_parse_target_and_label():
    assert parse_target("je_test: GJ-1 ") == ("je_test", "GJ-1")
    assert target_label("fs_line:kas_setara_kas") == "Baris LK kas_setara_kas"
    for bad in ("GJ-1", "raw_row:5", "finding:", ""):
        with pytest.raises(ValueError):
            parse_target(bad)


def test_legend_defaults_overlaid_and_usage_counted():
    entries = [
        {"ref": "Σ", "data": {"meaning": "", "deleted": True}},  # removes a default
        {"ref": "✓", "data": {"meaning": "Diperiksa", "deleted": False}},  # re-worded default
        {"ref": "C", "data": {"meaning": "Dikonfirmasi", "deleted": False}},  # added symbol
    ]
    marks = [_mark("je_test:A", "✓", "C"), _mark("finding:1", "✓")]
    lg = {r["symbol"]: r for r in legend(entries, marks)}
    assert set(lg) == set(DEFAULT_LEGEND) - {"Σ"} | {"C"}
    assert lg["✓"] == {"symbol": "✓", "meaning": "Diperiksa", "default": True, "used": 2}
    assert lg["C"]["default"] is False and lg["C"]["used"] == 1 and lg["⊗"]["used"] == 0


def test_backlinks_point_back_to_sources():
    xrefs = [
        {"data": {"from_ref": "je_test:A", "to_ref": "finding:1"}},
        {"data": {"from_ref": "topside:T", "to_ref": "finding:1"}},
        {"data": {"from_ref": "finding:1", "to_ref": "fs_line:kas_setara_kas"}},
    ]
    assert backlinks(xrefs) == {
        "finding:1": ["je_test:A", "topside:T"],
        "fs_line:kas_setara_kas": ["finding:1"],
    }


def test_lead_sheets_export_marks_and_legend():
    tb = [{"account": "1101", "name": "Kas", "opening": 0, "closing": 10},
          {"account": "3101", "name": "Modal", "opening": 0, "closing": -10}]  # fmt: skip
    fs = {"1101": "kas_setara_kas", "3101": "modal_saham"}
    tm = {
        "legend": legend([], [_mark("fs_line:kas_setara_kas", "Σ", "↔")]),
        "marks": [{"ref": "fs_line:kas_setara_kas",
                   "data": {"symbols": ["Σ", "↔"], "note": "cocok ke TB"}}],
        "xrefs": [{"ref": "1", "data": {"from_ref": "adjustment:AJE-1",
                                        "to_ref": "fs_line:kas_setara_kas"}}],
    }  # fmt: skip
    prov = {"tb_upload_id": "u1", "tb_dataset_sha256": "ab" * 32, "fs_line_set": "sak-1",
            "entry_refs": [], "generated_at": "2026-12-08T00:00:00+00:00"}  # fmt: skip
    eng = {"client_name": "PT Contoh", "period_start": "2025-01-01", "period_end": "2025-12-31"}
    wb = load_workbook(io.BytesIO(build_lead_sheets(eng, lead_sheets(tb, [], fs), prov, None, tm)))
    ls0 = wb["LS-0 Ringkasan"]
    assert ls0["J11"].value == "Tick mark"
    kas = next(r for r in range(12, 15) if ls0.cell(r, 2).value.startswith("Kas"))
    assert ls0.cell(kas, 10).value == "Σ ↔ — cocok ke TB"
    assert "Tick mark: Σ ↔" in wb[ls0.cell(kas, 1).value]["A2"].value
    lg = wb["Legenda"]
    assert lg["A3"].value == "Tick mark engagement"
    assert [lg.cell(r, 1).value for r in range(5, 9)] == list(DEFAULT_LEGEND)
    assert lg["C6"].value == 1  # Σ used once
    assert [lg.cell(12, k).value for k in (1, 2, 3)] == ["1", "Penyesuaian AJE-1",
                                                       "Baris LK kas_setara_kas"]  # fmt: skip
    # without tickmarks the workbook keeps its old shape
    plain = load_workbook(io.BytesIO(build_lead_sheets(eng, lead_sheets(tb, [], fs), prov)))
    assert "Legenda" not in plain.sheetnames and plain["LS-0 Ringkasan"]["J11"].value is None
