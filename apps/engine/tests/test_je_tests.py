"""JE testing against the PT Maju Bersama sample: numbers must equal the sample KKP
(docs/sample data/Contoh Isian KKP Uji Jurnal – PT Maju Bersama (fiktif).xlsx)."""

from pathlib import Path

import polars as pl
import pytest

from audit_engine import run_audit
from audit_engine._types import Severity
from audit_engine.engine import MissingDatasetError
from audit_engine.tests.je_balance import je_balance
from audit_engine.tests.je_risk_screening import je_risk_screening, screen_lines
from audit_engine.tickmarks import DEFAULT_LEGEND

FIX = Path(__file__).resolve().parents[3] / "scripts" / "fixtures" / "je"

GL_ROLES = {
    "id": "journal_no",
    "date": "posting_date",
    "account": "account_no",
    "account_name": "account_name",
    "debit": "debit",
    "credit": "credit",
    "description": "description",
    "created_by": "created_by",
    "approved_by": "approved_by",
    "source": "source",
}
TB_ROLES = {
    "account": "account_no",
    "account_name": "account_name",
    "opening": "opening_balance",
    "closing": "closing_balance",
}
# Sample engagement parameters (KKP JE-3 "PARAMETER PENYARINGAN")
KKP_PARAMS = {
    "revenue_prefixes": ["4"],
    "estimate_prefixes": ["1209", "2301"],
    "window_start": "2026-12-28",
    "window_end": "2027-01-15",
    "unusual_users": ["dir01", "itadmin"],
    "round_multiple": 100_000_000,
    "performance_materiality": 1_500_000_000,
    "account_pairs": [
        {"debit_prefix": "12", "credit_prefix": "6", "label": "Dr Piutang – Cr Beban"}
    ],
}


def gl() -> pl.DataFrame:
    df = pl.read_csv(FIX / "gl_maju_bersama.csv", infer_schema=False)
    df.columns = [
        "journal_no", "transaction_date", "posting_date", "account_no", "account_name",
        "debit", "credit", "description", "created_by", "approved_by", "source",
    ]  # fmt: skip
    return df.with_row_index("row_index").with_columns(
        pl.col("row_index").cast(pl.Int64),
        pl.col("transaction_date", "posting_date").str.to_date(),
        pl.col("debit", "credit").cast(pl.Float64),
    )


def tb() -> pl.DataFrame:
    df = pl.read_csv(FIX / "tb_maju_bersama.csv", infer_schema=False)
    df.columns = ["account_no", "account_name", "opening_balance", "closing_balance"]
    return df.with_columns(pl.col("opening_balance", "closing_balance").cast(pl.Float64))


def test_je_balance_matches_kkp():
    findings = je_balance(gl(), GL_ROLES, {})
    s = findings[0].data
    assert len(findings) == 1 and findings[0].severity == Severity.INFO
    assert s["journal_count"] == 13 and s["row_count"] == 26
    assert s["total_debit"] == s["total_credit"] == 5_998_042_000
    assert (s["first_posting"], s["last_posting"]) == ("2026-01-15", "2027-01-09")
    months = {m["month"]: m for m in s["monthly"]}
    assert months["2026-12"]["journals"] == 4 and months["2027-01"]["debit"] == 325_000_000


def test_je_balance_flags_unbalanced_journal():
    df = gl().with_columns(
        pl.when(pl.col("row_index") == 0).then(1.0).otherwise(pl.col("debit")).alias("debit")
    )
    findings = je_balance(df, GL_ROLES, {})
    assert findings[0].severity == Severity.ERROR
    assert [f.data["journal_no"] for f in findings[1:]] == ["JV-0001"]
    assert findings[1].row_refs == [0, 1]


def test_je_balance_points_at_grouping_when_derived_journals_fail():
    # totals agree but every derived journal is one-sided: the grouping is the suspect
    df = gl().with_columns(
        ("AUTO-" + pl.col("row_index").cast(pl.Utf8).str.zfill(5)).alias("journal_no")
    )
    s = je_balance(df, GL_ROLES, {})[0]
    assert s.data["grouping_suspect"] and "pembentukan nomor jurnal" in s.summary
    # client numbers: same imbalance is a data finding, no hint
    assert not je_balance(gl().with_columns(
        pl.col("row_index").cast(pl.Utf8).alias("journal_no")), GL_ROLES, {}
    )[0].data["grouping_suspect"]  # fmt: skip
    assert not je_balance(gl(), GL_ROLES, {})[0].data["grouping_suspect"]


def test_screening_matches_kkp_je3():
    findings = je_risk_screening(gl(), GL_ROLES, KKP_PARAMS)
    s = findings[0].data
    assert (s["journal_count"], s["flagged_journals"], s["priority_journals"]) == (13, 7, 6)
    by = {c["code"]: c for c in s["criteria"]}
    expected_counts = {"K1": 2, "K2": 5, "K3": 2, "K4": 3, "K5": 3, "K6": 1, "K7": 2, "K8": 3,
                       "K9": 1, "K10": 1}  # fmt: skip
    assert {c: by[c]["journal_count"] for c in expected_counts} == expected_counts
    assert by["K10"]["line_value"] == 200_000_000
    assert by["K1"]["line_value"] == 2_350_000_000  # SJ-0988 + GJ-0990 revenue lines
    j = {f.data["journal_no"]: f.data["criteria"] for f in findings[1:]}
    assert j["GJ-1010"] == ["K2", "K3", "K4", "K5", "K8", "K10"]  # = KKP JE-4 row 3
    assert j["SJ-0988"] == ["K1", "K2", "K3", "K8", "K9"]  # = KKP JE-4 row 1
    assert findings[1].data["journal_no"] == "GJ-1010"  # most criteria first


def test_screening_line_flags_match_data_gl_sheet():
    lines = screen_lines(gl(), GL_ROLES, KKP_PARAMS)
    # Data_GL column V (Jml Kriteria, K1..K9) for SJ-0988 lines = 4 and 5
    sj = lines.filter(pl.col("journal_no") == "SJ-0988")
    assert (sj["criteria_count"] - sj["K10"]).to_list() == [4, 5]


def test_screening_runs_with_defaults():
    findings = je_risk_screening(gl(), GL_ROLES, {})
    used = {c["code"]: c["used"] for c in findings[0].data["criteria"]}
    assert used["K2"] is False and used["K9"] is False and used["K4"] is True


def test_rollforward_needs_tb():
    with pytest.raises(MissingDatasetError):
        run_audit(gl(), GL_ROLES, ["tb_rollforward"])


def test_rollforward_complete_and_difference():
    res = run_audit(gl(), GL_ROLES, ["tb_rollforward"], datasets={"tb": (tb(), TB_ROLES)})
    f = res.results[0].findings
    assert f[0].data["exception_count"] == 0 and f[0].data["account_count"] == 16
    kas = next(x.data for x in f[1:] if x.data["account"] == "1101")
    assert (kas["debit"], kas["credit"], kas["computed_closing"]) == (
        250_000_000,
        140_600_000,
        1_609_400_000,
    )
    assert "_datasets" not in res.results[0].params  # frames never reach the audit log

    bad_tb = (
        tb()
        .with_columns(
            pl.when(pl.col("account_no") == "4101")
            .then(pl.col("closing_balance") + 35_000_000)
            .otherwise(pl.col("closing_balance"))
            .alias("closing_balance")
        )
        .filter(pl.col("account_no") != "6501")
    )
    f = run_audit(gl(), GL_ROLES, ["tb_rollforward"], {}, {"tb": (bad_tb, TB_ROLES)})
    errs = {x.data["account"]: x.data for x in f.results[0].findings[1:]
            if x.severity == Severity.ERROR}  # fmt: skip
    assert set(errs) == {"4101", "6501"}
    assert errs["4101"]["difference"] == -35_000_000
    assert errs["6501"]["in_tb"] is False


def test_kkp_workbook_matches_sample_layout():
    import io
    from dataclasses import asdict

    from openpyxl import load_workbook

    from audit_engine.reports.kkp_je import build_kkp_je

    res = run_audit(
        gl(),
        GL_ROLES,
        ["je_balance", "je_risk_screening", "tb_rollforward"],
        {"je_risk_screening": KKP_PARAMS},
        {"tb": (tb(), TB_ROLES)},
    )
    findings = {
        tr.test_code: [{**asdict(f), "severity": f.severity.value} for f in tr.findings]
        for tr in res.results
    }
    xlsx = build_kkp_je(
        engagement={
            "client_name": "PT Maju Bersama (fiktif)",
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "balance_date": "2026-12-31",
            "overall_materiality": 2e9,
            "performance_materiality": 1.5e9,
        },
        gl=gl(),
        gl_roles=GL_ROLES,
        findings=findings,
        screening_params=KKP_PARAMS,
        provenance={"run_id": "r1", "dataset_sha256": "abc"},
    )
    wb = load_workbook(io.BytesIO(xlsx))
    assert wb.sheetnames == [
        "JE-0",
        "JE-1",
        "JE-2",
        "JE-3",
        "JE-3B",
        "JE-4",
        "JE-5",
        "JE-6",
        "Data_GL",
        "Legenda",
    ]
    assert wb["JE-0"]["B28"].value == 13
    assert (wb["JE-0"]["B31"].value, wb["JE-0"]["B32"].value) == (7, 6)
    assert wb["JE-0"]["A15"].value == "SUMBER DATA & PENDEKATAN"
    je1 = wb["JE-1"]  # no entries: every aspect listed, inputs empty
    assert [je1.cell(4, k).value for k in (1, 2, 6)] == ["No", "Aspek", "Ada Kelemahan?"]
    assert je1["A17"].value == 13 and je1["C17"].value is None
    assert wb["JE-2"]["B4"].value == 5_998_042_000
    assert wb["JE-2"]["A17"].value == "1101" and wb["JE-2"]["G17"].value == 1_609_400_000
    assert [wb["JE-3"].cell(18 + i, 4).value for i in range(10)] == [2, 5, 2, 3, 3, 1, 2, 3, 1, 1]
    je4 = [wb["JE-4"].cell(10 + i, 2).value for i in range(6)]
    assert je4[0] == "GJ-1010" and set(je4) == {
        "GJ-1010", "SJ-0988", "GJ-0512", "GJ-0990", "GJ-0301", "GJ-1002"
    }  # fmt: skip
    data_gl = wb["Data_GL"]
    assert (
        data_gl.max_row == 27 and data_gl["X19"].value == 5
    )  # SJ-0988 revenue line: K1,K2,K3,K8,K9


def test_kkp_workbook_fills_workpaper_entries():
    import io
    from dataclasses import asdict

    from openpyxl import load_workbook

    from audit_engine.reports.kkp_je import build_kkp_je

    res = run_audit(
        gl(), GL_ROLES, ["je_balance", "je_risk_screening"], {"je_risk_screening": KKP_PARAMS}
    )
    findings = {
        tr.test_code: [{**asdict(f), "severity": f.severity.value} for f in tr.findings]
        for tr in res.results
    }
    ticks = {"A": "✓", "B": "✗", "C": "✗", "D": "✓", "E": "✓"}
    wp = {
        "memo": [
            {
                "ref": "je0",
                "data": {
                    "scope": "Seluruh jurnal FY2026",
                    "profit_per_tb": 4.85e9,
                    "system": "SAP Business One",
                    "analytics_tool": "IDEA 11",
                },
            }
        ],
        "je1": [
            {
                "ref": "7",
                "data": {
                    "description": "Sistem tidak memblokir maker = checker",
                    "evidence": "Kombinasi",
                    "interviewee": "Rina S. / IT",
                    "weakness": "Ya",
                    "wp_ref": "JE-6 #4",
                },
            }
        ],
        "je_test": [
            {
                "ref": "SJ-0988",
                "data": {"attributes": ticks, "reversal": "Tidak", "finding_ref": "1"},
            },
            {
                "ref": "GJ-0991",
                "data": {"attributes": {}, "snapshot": {"value": 95_600_000, "criteria": ["K2"]}},
            },
        ],
        "topside": [{"ref": "TS-01", "data": {"type": "Top-side", "amount": 210_000_000}}],
        "finding": [
            {
                "ref": "1",
                "data": {
                    "description": "Pisah batas",
                    "category": "Salah saji",
                    "misstatement": 1.75e9,
                    "status": "Selesai",
                },
            }
        ],
        "signoff": [
            {"ref": "manager", "data": {"name": "C. Hartono", "date": "2027-02-06"}},
            {
                "ref": "prepared",
                "data": {"name": "A. Santoso", "date": "2027-02-01"},
                "stale": True,
            },
        ],
    }
    wb = load_workbook(io.BytesIO(build_kkp_je(
        engagement={"client_name": "x", "period_start": None, "period_end": None,
                    "balance_date": None},
        gl=gl(), gl_roles=GL_ROLES, findings=findings, screening_params=KKP_PARAMS,
        provenance={}, workpaper=wp, tickmarks=TICKMARKS,
    )))  # fmt: skip
    je4 = wb["JE-4"]
    rows = {je4.cell(r, 2).value: r for r in range(10, 20) if je4.cell(r, 2).value}
    r = rows["SJ-0988"]
    assert [je4.cell(r, k).value for k in range(10, 16)] == ["✓", "✗", "✗", "✓", "✓", "Tidak"]
    assert je4.cell(r, 19).value == "1" and je4.cell(r, 18).value.startswith("=IF(")
    assert je4.cell(rows["GJ-0991"], 6).value == 95_600_000  # tested below priority -> appended
    assert (
        wb["JE-0"]["B13"].value == "Seluruh jurnal FY2026"
        and wb["JE-0"]["B44"].value == "C. Hartono"
        and wb["JE-0"]["B42"].value.startswith("A. Santoso (kedaluwarsa")
        and (wb["JE-0"]["B16"].value, wb["JE-0"]["B19"].value) == ("SAP Business One", "IDEA 11")
        and wb["JE-0"]["B18"].value is None
    )
    je1 = wb["JE-1"]
    assert [je1.cell(11, k).value for k in range(1, 8)] == [
        7, "Pemisahan tugas pembuat – penyetuju (maker-checker)",
        "Sistem tidak memblokir maker = checker", "Kombinasi", "Rina S. / IT", "Ya", "JE-6 #4",
    ]  # fmt: skip
    assert wb["JE-5"]["B4"].value == 4.85e9 and wb["JE-5"]["B12"].value == "TS-01"
    assert wb["JE-6"]["D9"].value == "Pisah batas" and wb["JE-6"]["F9"].value == 1.75e9
    # A3: marks column at the end of JE-4/5/6, engagement legend + cross-refs on Legenda
    assert je4.cell(9, 20).value == "Tick mark" and je4.cell(r, 20).value == "✓ ⊗ — cek faktur"
    assert je4.cell(rows["GJ-0991"], 20).value is None  # no marks
    assert wb["JE-5"].cell(12, 18).value == "Σ" and wb["JE-6"].cell(9, 12).value == "↔"
    lg = wb["Legenda"]
    assert lg["A17"].value == "Tick mark engagement" and lg["A19"].value == "✓"
    assert [lg.cell(26, k).value for k in (1, 2, 3)] == ["1", "JE-4 SJ-0988", "JE-6 1"]


TICKMARKS = {
    "legend": [{"symbol": s, "meaning": m, "used": 1} for s, m in DEFAULT_LEGEND.items()],
    "marks": [
        {"ref": "je_test:SJ-0988", "data": {"symbols": ["✓", "⊗"], "note": "cek faktur"}},
        {"ref": "topside:TS-01", "data": {"symbols": ["Σ"], "note": ""}},
        {"ref": "finding:1", "data": {"symbols": ["↔"], "note": ""}},
    ],
    "xrefs": [{"ref": "1", "data": {"from_ref": "je_test:SJ-0988", "to_ref": "finding:1"}}],
}


def test_criteria_without_data_are_untestable_not_zero():
    blank = gl().with_columns(
        pl.lit(None, pl.Utf8).alias("source"), pl.lit("  ").alias("created_by")
    )
    s = je_risk_screening(blank, GL_ROLES, KKP_PARAMS)[0].data
    by = {c["code"]: c for c in s["criteria"]}
    assert {c for c in by if by[c]["untestable"]} == {"K1", "K3", "K8"}
    assert not any(by[c]["used"] for c in ("K1", "K3", "K8"))
    assert by["K8"]["untestable"] == "kolom User Pembuat kosong di data GL"
    assert by["K4"]["journal_count"] == 3  # others unaffected
    lines = screen_lines(blank, GL_ROLES, KKP_PARAMS)
    assert lines.select(pl.sum_horizontal("K1", "K3", "K8").sum()).item() == 0

    full = je_risk_screening(gl(), GL_ROLES, KKP_PARAMS)[0].data
    assert all(c["untestable"] is None for c in full["criteria"])


def test_kkp_shows_untestable_criteria_and_missing_tb():
    import io
    from dataclasses import asdict

    from openpyxl import load_workbook

    from audit_engine.reports.kkp_je import build_kkp_je

    blank = gl().with_columns(pl.lit(None, pl.Utf8).alias("source"))
    res = run_audit(
        blank, GL_ROLES, ["je_balance", "je_risk_screening"], {"je_risk_screening": KKP_PARAMS}
    )
    xlsx = build_kkp_je(
        engagement={
            "client_name": "X",
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "balance_date": "2026-12-31",
        },
        gl=blank,
        gl_roles=GL_ROLES,
        findings={
            tr.test_code: [{**asdict(f), "severity": f.severity.value} for f in tr.findings]
            for tr in res.results
        },
        screening_params=KKP_PARAMS,
        provenance={},
    )
    wb = load_workbook(io.BytesIO(xlsx))
    k1 = [wb["JE-3"].cell(18, c).value for c in (1, 3, 4, 5)]
    assert k1 == ["K1", "Tidak", "Tidak dapat diuji", None]
    assert "TB belum tersedia" in wb["JE-2"]["B13"].value
