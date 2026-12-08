import io
from dataclasses import asdict

from openpyxl import load_workbook

from audit_engine import run_audit
from audit_engine.reports.results import build_results_xlsx
from tests.test_je_tests import GL_ROLES, KKP_PARAMS, gl


def test_results_workbook():
    df = gl()
    res = run_audit(
        df,
        GL_ROLES,
        ["je_balance", "je_risk_screening", "contra_accounts"],
        {"je_risk_screening": KKP_PARAMS, "contra_accounts": {"contra_max_journals": 3}},
    )
    findings = [
        {**asdict(f), "severity": f.severity.value, "test_code": tr.test_code}
        for tr in res.results
        for f in tr.findings
    ]
    rows = [
        {"row_index": i, "data": {k: v for k, v in r.items() if k != "row_index"}}
        for i, r in enumerate(df.iter_rows(named=True))
    ]
    rows[0]["data"]["description"] = "=1+1"
    flagged = next(f for f in findings if f["data"].get("kind") == "journal")
    flagged["row_refs"] = sorted({0, *flagged["row_refs"]})
    xlsx = build_results_xlsx(
        meta=[("Klien", "PT X")], findings=findings, rows=rows, id_field="journal_no"
    )
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == [
        "Ringkasan",
        "Kriteria K1-K11",
        "Jurnal berisiko",
        "Lawan akun",
        "Baris GL jurnal berisiko",
    ]
    ws = wb["Jurnal berisiko"]
    head = [c.value for c in ws[1]]
    assert ws.max_row == 8 and ws.auto_filter.ref and ws.freeze_panes == "A2"
    assert ws.cell(2, head.index("No Jurnal") + 1).value == "GJ-1010"
    assert ws.cell(2, head.index("Kriteria") + 1).value == "K2, K3, K4, K5, K8, K10"
    lines = wb["Baris GL jurnal berisiko"]
    cells = [c for row in lines.iter_rows() for c in row if c.value == "=1+1"]
    assert cells and cells[0].data_type == "s"  # client text is never a formula
    assert wb["Kriteria K1-K11"]["A2"].value == "K1"


def test_results_of_tests_without_kinds():
    findings = [
        {"test_code": "gaps", "severity": "warning", "summary": "x", "row_refs": [1], "data": {}}
    ]
    xlsx = build_results_xlsx(meta=[], findings=findings, rows=[], id_field=None)
    assert load_workbook(io.BytesIO(xlsx)).sheetnames == ["Ringkasan", "gaps"]
