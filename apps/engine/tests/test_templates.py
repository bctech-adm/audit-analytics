"""Tests for the Excel template generator and marker reader."""

import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from audit_engine.templates.generator import generate_xlsx, read_marker

SEED = Path(__file__).parent / "../../../db/seed/templates/bank-statement.v1.json"


@pytest.fixture
def seed() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


@pytest.fixture
def xlsx(seed, tmp_path) -> Path:
    return generate_xlsx(seed, seed["fields"], tmp_path / "bank-statement-v1.xlsx")


def _cells(path: Path) -> dict:
    wb = load_workbook(path)
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}


def test_sheets_and_headers(seed, xlsx):
    wb = load_workbook(xlsx)
    assert wb.sheetnames == ["Data", "Petunjuk", "__meta"]
    assert wb.active.title == "Data"
    data = wb["Data"]
    assert [c.value for c in data[1]] == [f["label"] for f in seed["fields"]]
    assert data.freeze_panes == "A2"
    # required -> bold header, guidance comment
    assert data["A1"].font.bold
    assert "Tanggal transaksi" in data["A1"].comment.text


def test_validations(seed, xlsx):
    data = load_workbook(xlsx)["Data"]
    keys = [f["key"] for f in seed["fields"]]
    col = {k: chr(ord("A") + i) for i, k in enumerate(keys)}
    by_range = {str(dv.sqref): dv for dv in data.data_validations.dataValidation}

    direction = by_range[f"{col['direction']}2:{col['direction']}5000"]
    assert direction.type == "list"
    assert direction.formula1 == '"D,K"'

    amount = by_range[f"{col['amount']}2:{col['amount']}5000"]
    assert amount.type == "decimal"
    assert amount.operator == "greaterThanOrEqual"
    assert amount.formula1 == "0"

    assert by_range[f"{col['transaction_date']}2:{col['transaction_date']}5000"].type == "date"
    assert f"{col['doc_no']}2:{col['doc_no']}5000" not in by_range


def test_petunjuk_sheet(seed, xlsx):
    ws = load_workbook(xlsx)["Petunjuk"]
    assert seed["name"] in ws["A1"].value
    rows = list(ws.iter_rows(values_only=True))
    header_idx = next(i for i, r in enumerate(rows) if r[0] == "Kolom")
    assert list(rows[header_idx]) == [
        "Kolom",
        "Kunci",
        "Tipe",
        "Wajib",
        "Unik",
        "Aturan",
        "Petunjuk",
        "Contoh",
    ]
    body = rows[header_idx + 1 : header_idx + 1 + len(seed["fields"])]
    assert [r[1] for r in body] == [f["key"] for f in seed["fields"]]
    direction = next(r for r in body if r[1] == "direction")
    assert direction[3] == "Ya"
    assert "D, K" in direction[5]


def test_meta_hidden_and_marker_roundtrip(seed, xlsx):
    meta = load_workbook(xlsx)["__meta"]
    assert meta.sheet_state == "hidden"
    assert read_marker(xlsx) == ("bank-statement", 1)
    assert read_marker(str(xlsx)) == ("bank-statement", 1)


def test_deterministic_cells(seed, tmp_path):
    a = generate_xlsx(seed, seed["fields"], tmp_path / "a.xlsx")
    b = generate_xlsx(seed, seed["fields"], tmp_path / "b.xlsx")
    assert _cells(a) == _cells(b)


def test_read_marker_none_for_non_templates(tmp_path):
    csv = tmp_path / "data.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    assert read_marker(csv) is None

    plain = tmp_path / "plain.xlsx"
    wb = Workbook()
    wb.active["A1"] = "x"
    wb.save(plain)
    assert read_marker(plain) is None

    corrupt = tmp_path / "corrupt.xlsx"
    corrupt.write_bytes(b"not a zip")
    assert read_marker(corrupt) is None
    assert read_marker(tmp_path / "missing.xlsx") is None
