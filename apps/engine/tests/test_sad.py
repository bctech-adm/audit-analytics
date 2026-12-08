"""Summary of audit differences: PAJE + uncorrected JE-6 misstatements vs materiality."""

from audit_engine.sad import summarise

FS_MAP = {"4101": "pendapatan", "1201": "piutang_usaha", "6101": "beban_umum",
          "2101": "utang_usaha"}  # fmt: skip
ADJ = [
    {"ref": "AJE-1", "type": "AJE", "reason": "koreksi", "finding_ref": "1", "lines": [
        {"account": "6101", "debit": 900, "credit": 0},
        {"account": "2101", "debit": 0, "credit": 900}]},
    # overstated revenue, not booked: profit -500
    {"ref": "PAJE-1", "type": "PAJE", "reason": "cut-off penjualan", "finding_ref": "2",
     "lines": [{"account": "4101", "debit": 500, "credit": 0},
               {"account": "1201", "debit": 0, "credit": 500}]},
    {"ref": "PAJE-2", "type": "PAJE", "reason": "selisih kecil", "finding_ref": "", "lines": [
        {"account": "6101", "debit": 40, "credit": 0},
        {"account": "9999", "debit": 0, "credit": 40}]},
]  # fmt: skip
FINDINGS = [
    {"ref": "1", "category": "Salah saji", "misstatement": 900, "description": "dikoreksi"},
    {"ref": "2", "category": "Salah saji", "misstatement": 500, "description": "di PAJE-1"},
    {"ref": "3", "category": "Salah saji", "misstatement": -300.5, "description": "terbuka"},
    {"ref": "4", "category": "Defisiensi pengendalian", "misstatement": 10_000, "description": "x"},
    {"ref": "5", "category": "Salah saji", "misstatement": None, "description": "tanpa nilai"},
]
PARAMS = {"om": 1000, "pm": 750, "trivial_pct": 5}


def test_items_skip_corrected_and_non_misstatement_findings():
    out = summarise(ADJ, FINDINGS, FS_MAP, PARAMS)
    assert [(i["source"], i["ref"]) for i in out["items"]] == [
        ("PAJE", "PAJE-1"), ("PAJE", "PAJE-2"), ("JE-6", "3")]  # fmt: skip
    paje1, paje2, f3 = out["items"]
    assert paje1["amount"] == 500 and paje1["profit"] == -500
    assert paje1["by_line"] == {"pendapatan": 500, "piutang_usaha": -500}
    assert f3["amount"] == 300.5 and f3["profit"] is None and f3["by_line"] == {}
    assert paje2["unmapped_accounts"] == ["9999"]


def test_trivial_items_listed_not_accumulated():
    out = summarise(ADJ, FINDINGS, FS_MAP, PARAMS)
    assert out["params"]["trivial_threshold"] == 50
    assert [i["trivial"] for i in out["items"]] == [False, True, False]
    t = out["totals"]
    assert (t["items"], t["trivial"], t["accumulated"], t["profit"], t["unallocated"]) == (
        3, 1, 800.5, -500, 300.5)  # fmt: skip
    assert out["level"] == "above_pm"
    assert out["unmapped_net"] == 0  # PAJE-2 (unmapped 9999) is trivial
    assert [(ln["code"], ln["net"], ln["flagged"]) for ln in out["lines"]] == [
        ("piutang_usaha", -500, False), ("pendapatan", 500, False)]  # fmt: skip


def test_levels_and_missing_materiality():
    assert summarise(ADJ, FINDINGS, FS_MAP, {**PARAMS, "om": 800})["level"] == "above_om"
    assert summarise(ADJ, FINDINGS, FS_MAP, {**PARAMS, "pm": 900})["level"] == "below_pm"
    out = summarise(ADJ, FINDINGS, FS_MAP, {"om": None, "pm": None, "trivial_pct": 5})
    assert out["level"] == "no_materiality" and out["totals"]["trivial"] == 0
    assert out["params"]["trivial_threshold"] is None
    assert out["unmapped_net"] == -40  # PAJE-2 counted now: credit 9999, debit 6101 mapped


def test_line_flag_at_pm():
    out = summarise(ADJ, [], FS_MAP, {**PARAMS, "pm": 500})
    assert {ln["code"]: ln["flagged"] for ln in out["lines"]} == {
        "piutang_usaha": True, "pendapatan": True}  # fmt: skip


def test_kkp_export():
    import io

    from openpyxl import load_workbook

    from audit_engine.reports.sad import build_sad

    xlsx = build_sad(
        {"client_name": "PT Contoh", "period_start": "2025-01-01", "period_end": "2025-12-31"},
        summarise(ADJ, FINDINGS, FS_MAP, PARAMS),
        {"tb_upload_id": "u1", "tb_dataset_sha256": "ab" * 32, "entry_refs": ["PAJE-1"],
         "finding_refs": ["3"], "generated_at": "2026-12-07"},
    )  # fmt: skip
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == ["SAD-0 Ringkasan", "SAD-1 Item", "SAD-2 Baris LK"]
    s0 = wb["SAD-0 Ringkasan"]
    assert (s0["B7"].value, s0["B9"].value, s0["B12"].value) == (
        50, 800.5, "Melebihi PM, di bawah OM")  # fmt: skip
    assert s0["B15"].value == "ab" * 32
    items = list(wb["SAD-1 Item"].iter_rows(min_row=5, values_only=True))
    assert items[0][:7] == ("PAJE", "PAJE-1", "cut-off penjualan", "2", 500, -500, "Tidak")
    assert items[1][6] == "Ya" and items[1][7] == "9999"
    lines = list(wb["SAD-2 Baris LK"].iter_rows(min_row=5, values_only=True))
    assert [r[1:3] for r in lines] == [("Piutang usaha", -500), ("Pendapatan", 500)]
