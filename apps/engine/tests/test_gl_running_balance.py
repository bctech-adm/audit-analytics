import polars as pl

from audit_engine._types import Severity
from audit_engine.tests.gl_running_balance import gl_running_balance

ROLES = {
    "account": "acc",
    "account_name": "name",
    "debit": "dr",
    "credit": "cr",
    "balance": "bal",
}


def frame(rows):
    return pl.DataFrame(
        rows,
        schema={
            "acc": pl.Utf8,
            "name": pl.Utf8,
            "dr": pl.Float64,
            "cr": pl.Float64,
            "bal": pl.Float64,
        },
        orient="row",
    ).with_row_index("row_index")


KAS = [
    ("1101", "Kas", 100.0, 0.0, 600.0),
    ("1101", "Kas", 0.0, 50.0, 550.0),
    ("1101", "Kas", 25.5, 0.0, 575.5),
    ("1101", "Kas", 0.0, 175.0, 400.5),
]


def run(rows, roles=ROLES):
    out = gl_running_balance(frame(rows), roles, {})
    by = {f.data["account_name"]: f for f in out if f.data["kind"] == "gl_balance"}
    return out[0], by, [f for f in out if f.data["kind"] == "account_conflict"]


def test_consistent_ledger_dr_and_cr_presentation():
    utang = [("2101", "Utang", 0.0, 10.0, 110.0), ("2101", "Utang", 30.0, 0.0, 80.0)]  # Cr+
    s, by, conflicts = run(KAS + utang)
    assert s.severity == Severity.INFO and s.data["ok_count"] == 2 and not conflicts
    assert (by["Kas"].data["opening"], by["Kas"].data["closing"]) == (500.0, 400.5)
    assert by["Utang"].data["opening"] == 100.0


def test_removed_or_changed_line_breaks_the_chain():
    s, by, _ = run([KAS[0], *KAS[2:]])
    assert s.severity == Severity.ERROR and s.data["break_count"] == 1
    assert by["Kas"].row_refs == [1]
    assert by["Kas"].data["breaks"] == [{"row": 1, "expected": 625.5, "actual": 575.5}]
    changed = [KAS[0], ("1101", "Kas", 0.0, 40.0, 550.0), *KAS[2:]]
    assert run(changed)[1]["Kas"].data["status"] == "break"


def test_reordered_lines_are_a_warning_with_true_opening():
    s, by, _ = run([KAS[2], KAS[0], KAS[3], KAS[1]])
    d = by["Kas"].data
    assert (d["status"], d["opening"], d["closing"]) == ("reordered", 500.0, 400.5)
    assert s.severity == Severity.WARNING and s.data["break_count"] == 0


def test_clearing_account_with_equal_opening_and_closing():
    rows = [
        ("1199", "Kliring", 10.0, 0.0, 10.0),
        ("1199", "Kliring", 20.0, 0.0, 30.0),
        ("1199", "Kliring", 0.0, 5.0, 25.0),
        ("1199", "Kliring", 0.0, 25.0, 0.0),
    ]
    for missing in (1, 2):  # must not pass as "only reordered"
        left = [r for i, r in enumerate(rows) if i != missing]
        assert run(left)[1]["Kliring"].data["status"] == "break"
    d = run([rows[2], rows[0], rows[3], rows[1]])[1]["Kliring"].data
    assert (d["status"], d["opening"]) == ("reordered", None)


def test_miscoded_account_number_is_a_conflict_not_a_break():
    rows = [KAS[0], ("2101", *KAS[1][1:]), *KAS[2:], ("2101", "Utang", 0.0, 10.0, -10.0)]
    s, by, conflicts = run(rows)
    assert by["Kas"].data["status"] == "ok" and by["Kas"].data["accounts"] == ["1101", "2101"]
    assert s.data["conflict_count"] == 2
    assert {(c.data["by"], c.data["key"]) for c in conflicts} == {
        ("account", "2101"),
        ("name", "Kas"),
    }
    # each use carries its lines for the drill-down
    by_account = next(c for c in conflicts if c.data["by"] == "account")
    assert [(u["value"], u["refs"]) for u in by_account.data["uses"]] == [
        ("Kas", [1]),
        ("Utang", [4]),
    ]
    assert by_account.row_refs == [1, 4]


def test_conflict_does_not_list_the_lines_of_a_large_use(monkeypatch):
    import audit_engine.tests.gl_running_balance as mod

    monkeypatch.setattr(mod, "REF_CAP", 2)
    _, _, conflicts = run([*KAS, ("1101", "Bank", 0.0, 1.0, 0.0)])
    uses = {u["value"]: u for u in conflicts[0].data["uses"]}
    assert (uses["Kas"]["lines"], uses["Kas"]["refs"], uses["Bank"]["refs"]) == (4, [], [4])
    assert conflicts[0].row_refs == [4]


def test_blank_balances():
    blank = [(*r[:4], None) for r in KAS]
    s, by, _ = run(blank)
    assert s.data["untestable"] and not by
    # a single line without balance carries its movement to the next
    _, by, _ = run([KAS[0], blank[1], *KAS[2:]])
    assert by["Kas"].data["status"] == "ok"


def test_without_account_names():
    roles = {k: v for k, v in ROLES.items() if k != "account_name"}
    _, by, conflicts = run(KAS, roles)
    assert by["1101"].data["status"] == "ok" and not conflicts


def test_kkp_sheet_je2b():
    from openpyxl import Workbook

    from audit_engine.reports.kkp_je import _je2b

    out = gl_running_balance(frame([KAS[0], *KAS[2:], ("1101", "X", 1.0, 0.0, 1.0)]), ROLES, {})
    ws = Workbook().active
    _je2b(ws, [{"severity": f.severity.value, "summary": f.summary, "data": f.data} for f in out])
    assert [ws.cell(6, c).value for c in (2, 7, 8)] == ["Kas", "Putus", 1]
    assert ws.cell(10, 1).value.startswith("Nomor akun 1101 dipakai untuk beberapa nama")
