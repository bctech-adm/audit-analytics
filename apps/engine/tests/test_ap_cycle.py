"""D1 AP cycle: templates + ap_unrecorded_liabilities."""

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from audit_engine._types import Severity
from audit_engine.engine import run_audit
from audit_engine.tests.ap_unrecorded_liabilities import ap_unrecorded_liabilities, check_params
from audit_engine.tests.registry import all_tests, required_datasets, required_roles

SEED = Path(__file__).parent / "../../../db/seed/templates"
AP_ROLES = json.loads((SEED / "ap-open-items.v1.json").read_text(encoding="utf-8"))["roles"]
CD_ROLES = json.loads((SEED / "cash-disbursements.v1.json").read_text(encoding="utf-8"))["roles"]


def _ap(rows):
    cols = ["supplier_code", "supplier_name", "invoice_no", "invoice_date", "amount"]
    return pl.DataFrame([dict(zip(cols, r, strict=True)) for r in rows]).with_row_index(
        "row_index", offset=1
    )


def _cd(rows):
    cols = ["payment_date", "payment_no", "supplier_code", "invoice_no", "invoice_date", "amount"]
    return pl.DataFrame(
        [dict(zip(cols, r, strict=True)) for r in rows],
        schema={"payment_date": pl.Date, "payment_no": pl.String, "supplier_code": pl.String,
                "invoice_no": pl.String, "invoice_date": pl.Date, "amount": pl.Float64},
    )  # fmt: skip


AP = _ap(
    [
        ("S1", "PT Satu", "A-1", date(2026, 10, 1), 100.0),
        ("S1", "PT Satu", "A-2", date(2026, 11, 1), 200.0),
        ("S2", "PT Dua", "B-1", date(2026, 12, 1), 300.0),
        ("S2", "PT Dua", "DN-1", date(2026, 12, 10), -50.0),
    ]
)


def _run(payments, **params):
    p = {"as_of": "2026-12-31", "_datasets": {"payments": (_cd(payments), CD_ROLES)}, **params}
    return ap_unrecorded_liabilities(AP, AP_ROLES, p)


def _unmatched(findings):
    return {f.data["payment_no"]: f for f in findings if f.data["kind"] == "unmatched"}


def test_templates_roles_cover_tests():
    assert "ap_unrecorded_liabilities" in all_tests()
    for code in ("ap_unrecorded_liabilities", "aging"):
        assert set(required_roles(code)) <= set(AP_ROLES)
    assert required_datasets("ap_unrecorded_liabilities") == ["payments"]
    assert {"date", "id", "party", "amount", "invoice_id", "invoice_date"} <= set(CD_ROLES)


def test_named_invoice_then_oldest_first_and_window():
    f = _run(
        [
            (date(2027, 1, 5), "P1", "S1", "A-2", None, 200.0),  # pays A-2 exactly
            (date(2027, 1, 6), "P2", "S2", None, None, 120.0),  # FIFO: B-1 partial
            (date(2026, 12, 31), "P0", "S1", "A-1", None, 100.0),  # on as_of: not subsequent
            (date(2027, 3, 15), "P9", "S1", "A-1", None, 100.0),  # after 60-day window
        ]
    )
    s = f[0].data
    assert s["kind"] == "summary" and s["window_end"] == "2027-03-01"
    assert (s["open_count"], s["open_total"], s["paid_total"]) == (3, 600.0, 320.0)
    assert (s["unpaid_count"], s["unpaid_total"]) == (2, 280.0)
    assert (s["debit_items"], s["debit_total"]) == (1, -50.0)
    assert (s["rows_in_window"], s["rows_before_as_of"], s["rows_after_window"]) == (2, 1, 1)
    assert s["payments_in_window"] == 2
    assert s["unmatched_count"] == 0 and len(f) == 1


def test_unmatched_basis_and_severity():
    f = _run(
        [
            (date(2027, 1, 5), "P1", "S1", "A-2", None, 260.0),  # 60 over named invoice
            (date(2027, 1, 6), "P2", "S1", "X-9", date(2026, 12, 20), 500.0),  # not in AP, Dec
            (date(2027, 1, 7), "P3", "S9", None, date(2027, 1, 2), 80.0),  # next-period invoice
            (date(2027, 1, 8), "P4", "S9", None, None, 40.0),  # below threshold
            (date(2027, 1, 9), "P5", "S2", None, None, 400.0),  # 300 FIFO, 100 left >= 50
        ],
        threshold=50,
    )
    u = _unmatched(f)
    assert set(u) == {"P1", "P2", "P3", "P4", "P5"}
    assert u["P1"].data["unmatched"] == 60.0 and u["P1"].data["basis"] == "inspect"
    assert u["P2"].data["basis"] == "invoice_before_as_of" and u["P2"].data["matched"] == 0.0
    assert u["P2"].data["supplier_in_ap"] and u["P2"].severity == Severity.WARNING
    assert u["P3"].data["basis"] == "invoice_after_as_of" and u["P3"].severity == Severity.INFO
    assert not u["P3"].data["supplier_in_ap"]
    assert u["P4"].data["basis"] == "below_threshold" and u["P4"].severity == Severity.INFO
    assert u["P5"].data["matched"] == 300.0 and u["P5"].severity == Severity.WARNING
    s = f[0].data
    assert (s["unmatched_total"], s["flagged_count"], s["flagged_total"]) == (780.0, 3, 660.0)
    # named payment not in AP never consumes other invoices: A-1 stays unpaid
    assert s["paid_total"] == 500.0 and s["unpaid_total"] == 100.0


def test_named_payments_applied_before_fifo():
    # P1 (FIFO, earlier) must not consume A-1, which P2 names later
    f = _run(
        [
            (date(2027, 1, 2), "P1", "S1", None, None, 100.0),
            (date(2027, 1, 3), "P2", "S1", "A-1", None, 100.0),
        ]
    )
    assert f[0].data["unmatched_count"] == 0 and f[0].data["paid_total"] == 200.0


def test_repeated_invoice_no_of_one_supplier_paid_oldest_first():
    ap = _ap(
        [
            ("S1", "PT Satu", "INV-9", date(2026, 11, 1), 100.0),
            ("S1", "PT Satu", "INV-9", date(2026, 12, 1), 50.0),  # second instalment
        ]
    )
    p = {"as_of": "2026-12-31", "_datasets": {"payments": (_cd(
        [(date(2027, 1, 10), "P1", "S1", "INV-9", None, 120.0)]), CD_ROLES)}}  # fmt: skip
    s = ap_unrecorded_liabilities(ap, AP_ROLES, p)[0].data
    assert (s["paid_total"], s["unpaid_total"], s["unmatched_count"]) == (120.0, 30.0, 0)


def test_next_period_payment_never_consumes_year_end_invoice():
    # P1 (January goods) must not settle A-1/A-2; P2 (December support) does
    f = _run(
        [
            (date(2027, 1, 5), "P1", "S1", None, date(2027, 1, 3), 100.0),
            (date(2027, 1, 20), "P2", "S1", None, date(2026, 10, 1), 100.0),
        ]
    )
    u = _unmatched(f)
    assert set(u) == {"P1"} and u["P1"].data["basis"] == "invoice_after_as_of"
    assert u["P1"].data["matched"] == 0.0 and f[0].data["paid_total"] == 100.0


def test_split_payment_counted_once_and_empty_window_rejected():
    f = _run(
        [
            (date(2027, 1, 5), "P1", "S1", "A-1", None, 100.0),
            (date(2027, 1, 5), "P1", "S1", "A-2", None, 200.0),
        ]
    )
    assert (f[0].data["payments_in_window"], f[0].data["rows_in_window"]) == (1, 2)
    with pytest.raises(ValueError, match="window end"):
        _run([], window_end="2026-12-01")
    with pytest.raises(ValueError, match="window end"):
        _run([], window_days=0)


def test_repeatable_and_via_engine():
    rows = [(date(2027, 1, 5), "P1", "S7", None, None, 75.0)]
    a = [(x.summary, x.row_refs, x.data) for x in _run(rows)]
    assert a == [(x.summary, x.row_refs, x.data) for x in _run(rows)]
    res = run_audit(
        AP,
        AP_ROLES,
        ["ap_unrecorded_liabilities"],
        {"ap_unrecorded_liabilities": {"as_of": "2026-12-31"}},
        {"payments": (_cd(rows), CD_ROLES)},
    )
    fs = res.results[0].findings
    assert fs[0].data["unmatched_total"] == 75.0 and fs[1].severity == Severity.WARNING
    for x in fs:
        json.dumps(x.data)


def test_check_params_rejects_empty_window():
    check_params({"as_of": "2026-12-31", "window_days": 30})
    check_params({"window_end": "2027-01-31"})  # as_of from the data: not checkable here
    for bad in ({"window_days": 0}, {"as_of": "2026-12-31", "window_end": "2026-12-31"}):
        with pytest.raises(ValueError):
            check_params(bad)
