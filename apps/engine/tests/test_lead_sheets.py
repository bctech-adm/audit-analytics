"""Lead sheets: TB accounts grouped by confirmed FS line with PY / adjustments / audited."""

from audit_engine.lead_sheets import lead_sheets

TB = [
    {"account": "1101", "name": "Kas", "opening": 800, "closing": 1000.10},
    {"account": "1102", "name": "Bank", "opening": 200, "closing": 300},
    {"account": "2101", "name": "Utang Usaha", "opening": -100, "closing": -400},
    {"account": "6101", "name": "Beban Gaji", "opening": 0, "closing": 2000},
    {"account": "9999", "name": "Suspense", "opening": 0, "closing": -2900.10},
]
FS_MAP = {"1101": "kas_setara_kas", "1102": "kas_setara_kas", "2101": "utang_usaha",
          "6101": "beban_umum"}  # fmt: skip
ENTRIES = [
    {"ref": "AJE-1", "type": "AJE", "lines": [
        {"account": "6101", "debit": 50, "credit": 0},
        {"account": "2101", "debit": 0, "credit": 50}]},
    {"ref": "RJE-1", "type": "RJE", "lines": [
        {"account": "1102", "debit": 0.1, "credit": 0},
        {"account": "1101", "debit": 0, "credit": 0.1}]},
    {"ref": "PAJE-1", "type": "PAJE", "lines": [
        {"account": "6101", "debit": 7, "credit": 0},
        {"account": "2101", "debit": 0, "credit": 7}]},
]  # fmt: skip


def test_lines_in_chart_order_with_totals():
    out = lead_sheets(TB, ENTRIES, FS_MAP)
    assert [ln["code"] for ln in out["lines"]] == ["kas_setara_kas", "utang_usaha", "beban_umum"]
    kas = out["lines"][0]
    assert kas["section"] == "Aset lancar"
    assert [a["account"] for a in kas["accounts"]] == ["1101", "1102"]
    assert kas["totals"] == {"py": 1000, "unadjusted": 1300.1, "aje": 0, "rje": 0,
                             "audited": 1300.1, "paje": 0}  # fmt: skip
    ap = out["lines"][1]["totals"]
    assert (ap["py"], ap["aje"], ap["audited"], ap["paje"]) == (-100, -50, -450, -7)


def test_drilldown_refs_and_unmapped_accounts_kept():
    out = lead_sheets(TB, ENTRIES, FS_MAP)
    rows = {a["account"]: a for ln in out["lines"] for a in ln["accounts"]}
    assert rows["6101"]["refs"] == ["AJE-1", "PAJE-1"]
    assert rows["1101"]["refs"] == ["RJE-1"] and rows["1101"]["audited"] == 1000
    assert [r["account"] for r in out["unmapped"]] == ["9999"]
    assert out["totals"]["unadjusted"] == 0 and out["totals"]["audited"] == 0


def test_unknown_fs_code_is_unmapped():
    out = lead_sheets(TB[:1], [], {"1101": "no_such_line"})
    assert out["lines"] == [] and out["unmapped"][0]["account"] == "1101"


def test_xlsx_has_summary_line_sheets_and_unmapped():
    import io

    from openpyxl import load_workbook

    from audit_engine.reports.lead_sheets import build_lead_sheets

    xlsx = build_lead_sheets(
        {"client_name": "PT Contoh", "period_start": "2025-01-01", "period_end": "2025-12-31"},
        lead_sheets(TB, ENTRIES, FS_MAP),
        {"tb_upload_id": "u1", "tb_dataset_sha256": "ab" * 32, "fs_line_set": "sak-1",
         "entry_refs": ["AJE-1", "RJE-1", "PAJE-1"], "generated_at": "2026-12-07T00:00:00+00:00"},
    )  # fmt: skip
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == ["LS-0 Ringkasan", "LS-1", "LS-2", "LS-3", "Belum dipetakan"]
    ls0 = wb["LS-0 Ringkasan"]
    assert ls0["B7"].value == "ab" * 32
    assert ls0["B12"].value == "Kas dan setara kas" and ls0["H12"].value == 1300.1
    ls3 = wb["LS-3"]
    assert ls3["A5"].value == "6101" and ls3["I5"].value == "AJE-1, PAJE-1"


def test_xlsx_evidence_sheet_lists_refs_and_hashes():
    import io
    from datetime import UTC, datetime

    from openpyxl import load_workbook

    from audit_engine.reports.lead_sheets import build_lead_sheets

    ev = [{"target_kind": "fs_line", "target_ref": "kas_setara_kas", "filename": "rek-koran.pdf",
           "file_sha256": "cd" * 32, "file_size": 1234, "description": "Konfirmasi bank",
           "uploaded_by": "Auditor", "created_at": datetime(2026, 12, 8, tzinfo=UTC)}]  # fmt: skip
    prov = {"tb_upload_id": "u1", "tb_dataset_sha256": "ab" * 32, "fs_line_set": "sak-1",
            "entry_refs": [], "generated_at": "2026-12-08T00:00:00+00:00"}  # fmt: skip
    eng = {"client_name": "PT Contoh", "period_start": "2025-01-01", "period_end": "2025-12-31"}
    wb = load_workbook(io.BytesIO(build_lead_sheets(eng, lead_sheets(TB, [], FS_MAP), prov, ev)))
    b = wb["Bukti"]
    assert [c.value for c in b[5]][:5] == ["Baris LK", "kas_setara_kas", "rek-koran.pdf",
                                           "cd" * 32, 1234]  # fmt: skip
    assert b["H5"].value == "2026-12-08T00:00:00+00:00"
    empty = load_workbook(io.BytesIO(build_lead_sheets(eng, lead_sheets(TB, [], FS_MAP), prov, [])))
    assert empty["Bukti"]["A5"].value.startswith("—")
