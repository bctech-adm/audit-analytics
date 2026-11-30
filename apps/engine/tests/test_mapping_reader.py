from datetime import date, datetime

import polars as pl
import pytest
from openpyxl import Workbook

from audit_engine.mapping.reader import read_table, source_signature


def test_csv_semicolon_with_bom_blank_rows(tmp_path):
    p = tmp_path / "a.csv"
    content = "﻿Tanggal; Ref ;Nominal\n02/01/2026;A1;1.500,00\n;;\n03/01/2026;;5\n"
    p.write_bytes(content.encode("utf-8"))
    df = read_table(p)
    assert df.columns == ["Tanggal", "Ref", "Nominal"]
    assert all(t == pl.Utf8 for t in df.dtypes)
    assert df.rows() == [("02/01/2026", "A1", "1.500,00"), ("03/01/2026", None, "5")]


def test_csv_comma(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("a,b\n1,x\n", encoding="utf-8")
    assert read_table(p).rows() == [("1", "x")]


def test_xlsx_prefers_data_sheet_and_formats(tmp_path):
    wb = Workbook()
    wb.active.title = "Other"
    wb.active.append(["zzz"])
    ws = wb.create_sheet("Data")
    ws.append(["d", "n", "f", "t", "blank"])
    ws.append([date(2026, 1, 31), 12.0, 1.5, datetime(2026, 1, 31, 10, 30), None])
    ws.append([None, None, None, None, None])
    p = tmp_path / "a.xlsx"
    wb.save(p)
    df = read_table(p)
    assert df.columns == ["d", "n", "f", "t", "blank"]
    assert df.rows() == [("2026-01-31", "12", "1.5", "2026-01-31T10:30:00", None)]


def test_xlsx_first_sheet_fallback(tmp_path):
    wb = Workbook()
    wb.active.append(["h"])
    wb.active.append(["v"])
    p = tmp_path / "a.xlsx"
    wb.save(p)
    assert read_table(p).rows() == [("v",)]


def test_errors(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    with pytest.raises(ValueError):
        read_table(tmp_path / "a.txt")
    (tmp_path / "e.csv").write_text("\n\n")
    with pytest.raises(ValueError):
        read_table(tmp_path / "e.csv")


def test_source_signature_order_case_insensitive():
    assert source_signature(["A ", "b"]) == source_signature(["B", "a"])
    assert source_signature(["a"]) != source_signature(["a", "b"])
    assert len(source_signature(["a"])) == 64
