"""C3 risk register: validation, join with response results, KKP export."""

import io

import pytest
from openpyxl import load_workbook

from audit_engine.reports.risk_register import build_risk_register, result_text
from audit_engine.risks import check_risk, register


def risk(**kw):
    base = {"fs_line": "pendapatan", "assertion": "existence", "description": "Pendapatan fiktif",
            "inherent": "high", "control": "medium", "significant": True, "fraud": True,
            "response_refs": []}  # fmt: skip
    return {**base, **kw}


def test_valid_risks_pass():
    check_risk(risk())
    check_risk(risk(fs_line="", assertion="", response_refs=[
        {"kind": "test", "ref": "je_risk_screening"}, {"kind": "kkp", "ref": "JE-4"}]))  # fmt: skip


@pytest.mark.parametrize(
    "kw, msg",
    [
        ({"fs_line": "nope"}, "baris LK"),
        ({"assertion": ""}, "butuh asersi"),
        ({"assertion": "nope"}, "asersi"),
        ({"significant": False}, "kecurangan"),
        ({"response_refs": [{"kind": "test", "ref": "nope"}]}, "uji audit"),
        ({"response_refs": [{"kind": "kkp", "ref": "JE-9"}]}, "ref KKP"),
        ({"response_refs": [{"kind": "kkp", "ref": "JE-4"}] * 2}, "ganda"),
    ],
)
def test_invalid_risks_rejected(kw, msg):
    with pytest.raises(ValueError, match=msg):
        check_risk(risk(**kw))


def test_register_flags_unanswered_and_joins_results():
    res = {"run_id": "abcdef12-0000", "status": "done", "findings": 3, "summary": "3 jurnal"}
    reg = register(
        [{**risk(response_refs=[{"kind": "test", "ref": "benford"},
                                {"kind": "kkp", "ref": "JE-4"}]), "ref": "R-1"},
         {**risk(fs_line="", assertion="", fraud=False, significant=False), "ref": "R-2"}],
        {"test:benford": res},
    )  # fmt: skip
    assert reg["unanswered"] == ["R-2"]
    assert (reg["total"], reg["significant"], reg["fraud"]) == (2, 1, 1)
    r1, r2 = reg["rows"]
    assert r1["fs_line_label"] == "Pendapatan" and r1["assertion_label"].startswith("Keberadaan")
    assert r2["fs_line_label"] == "Tingkat laporan keuangan" and not r2["answered"]
    assert result_text(r1["responses"][0]) == "3 temuan (run abcdef12): 3 jurnal"
    assert result_text(r1["responses"][1]) == "Lihat KKP"
    assert result_text({"kind": "test", "ref": "gaps", "result": None}) == "Belum dijalankan"

    xlsx = build_risk_register({"client_name": "PT A"}, reg, {"entry_ids": [7, 9]})
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == ["RR-0 Ringkasan", "RR-1 Risiko-Respons"]
    assert wb["RR-0 Ringkasan"]["B7"].value == "R-2"
    rows = [[c.value for c in row] for row in wb["RR-1 Risiko-Respons"].iter_rows(min_row=5)]
    assert [(r[0], r[8]) for r in rows] == [
        ("R-1", "Uji audit benford"), ("R-1", "JE-4 Uji atribut jurnal"), ("R-2", "TANPA RESPONS")]  # fmt: skip
