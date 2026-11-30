import json
from pathlib import Path

from audit_engine.mapping.detector import suggest
from audit_engine.mapping.reader import read_table
from audit_engine.mapping.transformer import transform

TEMPLATE = Path(__file__).parents[3] / "db/seed/templates/bank-statement.v1.json"


def fields():
    return json.loads(TEMPLATE.read_text(encoding="utf-8"))["fields"]


def rules_of(sugs):
    return [
        {"source_column": s.source_column, "target_field": s.target_field, "transform": s.transform}
        for s in sugs
        if s.target_field
    ]


def by_target(sugs):
    return {s.target_field: s for s in sugs if s.target_field}


def test_acceptance_bank_statement_raw_csv(tmp_path):
    p = tmp_path / "raw.csv"
    p.write_text(
        "Tanggal;No. Ref;Keterangan;Pihak;Debit;Kredit;Saldo\n"
        "02/01/2026;TRX-1;TRSF A;PT A;1.500.000,00;;10.000.000,00\n"
        "03/01/2026;TRX-2;SETOR;PT B;;2.000.000,50;12.000.000,50\n",
        encoding="utf-8",
    )
    df = read_table(p)
    sugs = suggest(df.columns, df.head(5).to_dicts(), fields())
    t = by_target(sugs)
    assert t["transaction_date"].source_column == "Tanggal"
    assert t["transaction_date"].transform == {"kind": "date", "format": "%d/%m/%Y"}
    for src, tgt in [
        ("No. Ref", "doc_no"),
        ("Keterangan", "description"),
        ("Pihak", "counterparty"),
    ]:
        assert t[tgt].source_column == src
        assert t[tgt].transform == {"kind": "rename"}
    assert t["balance"].source_column == "Saldo"
    assert t["balance"].transform == {"kind": "number", "decimal": ",", "thousands": "."}
    base = {"debit": "Debit", "credit": "Kredit", "decimal": ",", "thousands": "."}
    assert t["amount"].source_column is None
    assert t["amount"].transform == {"kind": "debit_credit_amount", **base}
    assert t["direction"].source_column is None
    assert t["direction"].transform == {
        "kind": "debit_credit_direction",
        **base,
        "debit_value": "D",
        "credit_value": "K",
    }
    # Debit / Kredit source columns themselves map to nothing
    dc = {s.source_column: s.target_field for s in sugs if s.source_column in ("Debit", "Kredit")}
    assert dc == {"Debit": None, "Kredit": None}
    targets = [s.target_field for s in sugs if s.target_field]
    assert len(targets) == len(set(targets))

    out = transform(df, rules_of(sugs))
    assert set(out.columns) == {f["key"] for f in fields()}
    assert out["transaction_date"].to_list() == ["2026-01-02", "2026-01-03"]
    assert out["amount"].to_list() == ["1500000.0", "2000000.5"]
    assert out["direction"].to_list() == ["D", "K"]
    assert out["balance"].to_list() == ["10000000.0", "12000000.5"]
    assert out["doc_no"].to_list() == ["TRX-1", "TRX-2"]


def test_filled_template_headers_exact_label():
    f = fields()
    headers = [x["label"].upper() for x in f]  # case-insensitive exact label
    rows = [
        {
            "TANGGAL TRANSAKSI": "2026-01-31",
            "NOMINAL": "1500000.00",
            "JENIS (D/K)": "D",
            "SALDO": "25000000.00",
        }
    ]
    sugs = suggest(headers, rows, f)
    assert all(s.confidence == 1.0 for s in sugs)
    t = by_target(sugs)
    assert set(t) == {x["key"] for x in f}
    assert t["transaction_date"].transform == {"kind": "date", "format": "%Y-%m-%d"}
    assert t["amount"].transform == {"kind": "number", "decimal": ".", "thousands": ","}
    assert t["direction"].transform == {"kind": "rename"}


def test_en_numbers_and_db_cr_map():
    headers = ["Date", "Reference", "Remarks", "Amount", "DB/CR"]
    rows = [
        {"Date": "01/31/2026", "Amount": "1,500,000.00", "DB/CR": "DB"},
        {"Date": "02/01/2026", "Amount": "2,000.50", "DB/CR": "CR"},
    ]
    t = by_target(suggest(headers, rows, fields()))
    assert t["transaction_date"].transform == {"kind": "date", "format": "%m/%d/%Y"}
    assert t["amount"].transform == {"kind": "number", "decimal": ".", "thousands": ","}
    assert t["direction"].source_column == "DB/CR"
    assert t["direction"].transform == {"kind": "map", "values": {"DB": "D", "CR": "K"}}
    assert t["doc_no"].source_column == "Reference"
    assert t["description"].source_column == "Remarks"


def test_unmatched_column_and_no_derived_without_both_sides():
    sugs = suggest(["Foo", "Debit"], [{"Foo": "x", "Debit": "1"}], fields())
    assert [(s.source_column, s.target_field) for s in sugs] == [("Foo", None), ("Debit", None)]


def test_number_format_en_vs_id_samples():
    f = [{"key": "v", "label": "V", "data_type": "currency", "rules": {}}]
    en = suggest(["V"], [{"V": "1500000.00"}], f)[0].transform
    ide = suggest(["V"], [{"V": "1.500.000,00"}], f)[0].transform
    assert en["decimal"] == "." and ide["decimal"] == ","


def test_deterministic():
    h = ["Tgl", "Uraian", "Debet", "Credit"]
    r = [{"Tgl": "01-02-2026", "Debet": "1.000", "Credit": None}]
    assert suggest(h, r, fields()) == suggest(h, r, fields())
