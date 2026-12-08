import json
from pathlib import Path

import pytest
from openpyxl import Workbook

from audit_engine.mapping.detector import suggest
from audit_engine.mapping.journal_options import is_poor, journal_choice, journal_options
from audit_engine.mapping.layout import apply_layout, detect_layout
from audit_engine.mapping.reader import read_grid, read_grids
from audit_engine.mapping.transformer import transform

SEED = Path(__file__).parents[3] / "db" / "seed" / "templates"


def fields(name):
    return json.loads((SEED / f"{name}.v1.json").read_text(encoding="utf-8"))["fields"]


GL = fields("general-ledger")
TB = fields("trial-balance")

HEAD = [
    "TANGGAL",
    "NO. AKUN",
    "PERKIRAAN",
    "KETERANGAN TRANSAKSI",
    "DEBIT",
    "KREDIT",
    "SALDO AKHIR",
]
LEDGER = [
    ["BUKU BESAR"],
    ["Periode 2024", None, None, "NAMA PERUSAHAAN :", "PT CONTOH"],
    [],
    ["Kas"],
    HEAD,
    [None, "1101", "Kas", "Saldo Awal", None, None, 500],
    ["03/01/2024", "1101", "Kas", "Setor modal", 1000, 0, 1500],
    ["2024-01-25", "1101", "Kas", "Bayar listrik", 0, 250.5, 1249.5],
    [None, None, None, "Jumlah", 1000, 250.5, None],
    HEAD,
    [None, "3101", "Modal", "Saldo Awal", None, None, 0],
    ["03/01/2024", "3101", "Modal", "SETOR  modal", 0, 1000, -1000],
    ["25/01/2024", "6101", "Listrik", "Bayar listrik", 250.5, 0, 250.5],
]


def xlsx(tmp_path, sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    p = tmp_path / "f.xlsx"
    wb.save(p)
    return p


def read(path, tpl_fields, **kw):
    grids, delimiter = read_grids(path)
    layout = detect_layout(grids, delimiter, tpl_fields, **kw)
    return layout, apply_layout(read_grid(path, layout["sheet"], layout["delimiter"]), layout)


def test_ledger_read_as_received(tmp_path):
    layout, r = read(xlsx(tmp_path, {"Cover": [["PT CONTOH"]], "GL": LEDGER}), GL)
    assert (layout["sheet"], layout["header_row"]) == ("GL", 5)
    assert r.source_rows == [7, 8, 12, 13]
    assert [(e["row"], e["reason"]) for e in r.excluded] == [
        (6, "blank"),
        (9, "total"),
        (10, "repeated_header"),
        (11, "blank"),
    ]


def test_mixed_dates_numbers_and_journal_options(tmp_path):
    _, r = read(xlsx(tmp_path, {"GL": LEDGER}), GL)
    sugs = suggest(r.df.columns, r.df.to_dicts(), GL)
    t = {s.target_field: s for s in sugs if s.target_field}
    assert t["posting_date"].source_column == t["transaction_date"].source_column == "TANGGAL"
    assert t["account_no"].source_column == "NO. AKUN"
    assert t["account_name"].source_column == "PERKIRAAN"
    options = journal_options(r.df, sugs)
    best = options[0]  # nothing to merge: the plain rule wins the tie
    assert (best["method"], best["journals"], best["unbalanced"]) == ("group", 2, 0)
    assert [o["method"] for o in options[1:]] == ["group_match", "balance_run"]
    rule = {
        "source_column": "TANGGAL",
        "target_field": "posting_date",
        "transform": t["posting_date"].transform,
    }
    out = transform(r.df, [best["rule"], rule])
    assert out["journal_no"].to_list() == ["AUTO-00001", "AUTO-00002", "AUTO-00001", "AUTO-00002"]
    assert out["posting_date"].to_list() == ["2024-01-03", "2024-01-25", "2024-01-03", "2024-01-25"]


def test_journal_choice_compares_with_suggested(tmp_path):
    _, r = read(xlsx(tmp_path, {"GL": LEDGER}), GL)
    options = journal_options(r.df, suggest(r.df.columns, r.df.to_dicts(), GL))
    other = {"source_column": "DEBIT", "target_field": "debit", "transform": {"kind": "number"}}
    assert journal_choice([other], options) is None
    run = next(o for o in options if o["method"] == "balance_run")
    choice = journal_choice([other, run["rule"]], options)
    assert choice == {
        "method": "balance_run",
        "matched": True,
        "suggested_method": "group",
        "suggested_unbalanced": 0,
        "poor": False,  # 4 unbalanced: within the 2x + 10 margin
        "journals": run["journals"],
        "unbalanced": 4,
        "unbalanced_lines": 4,
    }
    edited = {**run["rule"], "transform": {**run["rule"]["transform"], "date_format": "%Y"}}
    choice = journal_choice([edited], options)
    assert (choice["matched"], choice["poor"]) == (False, False) and "unbalanced" not in choice


def test_is_poor_margin():
    options = [{"unbalanced": 2}, {"unbalanced": 14}, {"unbalanced": 15}, {"unbalanced": 8024}]
    assert [is_poor(o, options) for o in options] == [False, False, True, True]


def test_csv_titles_semicolon_and_fill_down(tmp_path):
    p = tmp_path / "j.csv"
    p.write_text(
        "JURNAL UMUM\nPT A, Jakarta\n\nNo Jurnal;Tanggal;No Akun;Debit;Kredit\n"
        "JV1;02/01/2024;1101;1.000,50;0\n;;4101;0;1.000,50\nJV2;03/01/2024;1101;5;0\n",
        encoding="utf-8",
    )
    layout, r = read(p, GL)
    assert (layout["delimiter"], layout["header_row"]) == (";", 4)
    assert r.df["No Jurnal"].to_list() == ["JV1", None, "JV2"]
    grid = read_grid(p, "", ";")
    r = apply_layout(grid, {**layout, "fill_down": ["No Jurnal", "Tanggal"]})
    assert r.df["No Jurnal"].to_list() == ["JV1", "JV1", "JV2"]


def test_balance_run_keeps_existing_numbers_and_breaks_on_date(tmp_path):
    p = tmp_path / "j.csv"
    p.write_text(
        "No,Tgl,D,K\n"
        ",2024-01-01,10,0\n,2024-01-01,0,4\n,2024-01-01,0,6\n"  # balanced
        ",2024-01-01,5,0\n"  # unbalanced, cut by the date change
        ",2024-01-02,7,0\nJV9,2024-01-02,1,0\n,2024-01-02,0,7\n",
        encoding="utf-8",
    )
    layout = {"sheet": "", "delimiter": ",", "header_row": 1, "skip": [], "fill_down": []}
    df = apply_layout(read_grid(p, "", ","), layout).df
    spec = {
        "kind": "journal_key",
        "method": "balance_run",
        "date": "Tgl",
        "date_format": "%Y-%m-%d",
        "debit": "D",
        "credit": "K",
    }
    rule = {"source_column": "No", "target_field": "journal_no", "transform": spec}
    out = transform(df, [rule])["journal_no"].to_list()
    assert [v[-1] for v in out] == ["1", "1", "1", "2", "3", "9", "4"]
    assert out[5] == "JV9"
    with pytest.raises(ValueError):
        transform(df, [{**rule, "transform": {**spec, "method": "x"}}])


def test_trial_balance_headings_and_total(tmp_path):
    rows = [
        ["NERACA SALDO"],
        ["Kode Akun", "Nama Akun", "Saldo Awal", "Saldo Akhir"],
        ["1000", "ASET", None, None],
        ["1101", "Kas", 10, 20],
        [None, "Total", 10, 20],
    ]
    layout, r = read(xlsx(tmp_path, {"TB": rows}), TB)
    assert layout["header_row"] == 2
    assert r.df.rows() == [("1101", "Kas", "10", "20")]
    assert [e["reason"] for e in r.excluded] == ["blank", "total"]


def test_human_override_duplicates_and_errors(tmp_path):
    p = xlsx(tmp_path, {"A": [["x", "x"], ["Tanggal", "Debit"], ["1", "2"]]})
    layout, r = read(p, GL, sheet="A", header_row=1)
    assert layout["header_row"] == 1
    assert r.df.columns == ["x", "x (2)"]
    grid = read_grid(p, "A", None)
    for bad in (
        {"header_row": 9},
        {"skip": [{"kind": "nope"}]},
        {"skip": [{"kind": "blank", "columns": ["zz"]}]},
        {"fill_down": ["zz"]},
    ):
        with pytest.raises(ValueError):
            apply_layout(grid, {**layout, **bad})
    with pytest.raises(ValueError):
        read(p, GL, sheet="B")


def test_dated_row_without_amount_is_kept_for_validation(tmp_path):
    rows = [HEAD, ["03/01/2024", "1101", "Kas", "Total loss", None, None, None]]
    _, r = read(xlsx(tmp_path, {"GL": rows}), GL)
    assert r.df.height == 1
    assert r.excluded == []


def test_group_match_merges_only_offsetting_groups_of_one_date(tmp_path):
    p = tmp_path / "j.csv"
    p.write_text(
        "No,Tgl,Ket,D,K\n"
        # compound payroll entry worded per account + an unrelated one-sided line
        ",2024-01-31,Gaji,100,0\n,2024-01-31,Tunjangan,30,0\n,2024-01-31,PPh,0,10\n"
        ",2024-01-31,Gaji Karyawan,0,120\n,2024-01-31,Obligasi,77,0\n"
        # pair with different wording, next to a balanced journal
        ",2024-02-01,Loan full payment,50.25,0\n,2024-02-01,Outgoing payment,0,50.25\n"
        ",2024-02-01,Bensin,5,0\n,2024-02-01,bensin,0,5\n"
        # offsets only across dates, or against a client-numbered line: stays unbalanced
        ",2024-03-01,Obligasi,0,77\nJV1,2024-03-01,Lain,77,0\n",
        encoding="utf-8",
    )
    layout = {"sheet": "", "delimiter": ",", "header_row": 1, "skip": [], "fill_down": []}
    df = apply_layout(read_grid(p, "", ","), layout).df
    spec = {
        "kind": "journal_key",
        "method": "group_match",
        "columns": ["Ket"],
        "date": "Tgl",
        "date_format": "%Y-%m-%d",
        "debit": "D",
        "credit": "K",
        "decimal": ".",
        "thousands": ",",
    }
    rule = {"source_column": "No", "target_field": "journal_no", "transform": spec}
    assert transform(df, [rule])["journal_no"].to_list() == [
        *["AUTO-M00001"] * 4,
        "AUTO-00002",
        *["AUTO-M00003"] * 2,
        *["AUTO-00004"] * 2,
        "AUTO-00005",
        "JV1",
    ]
