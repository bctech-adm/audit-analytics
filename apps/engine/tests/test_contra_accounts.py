"""Contra-account pairs: contra_accounts test and K11 of je_risk_screening."""

import io
import time

import polars as pl
import pytest
from openpyxl import load_workbook
from test_je_tests import GL_ROLES, KKP_PARAMS, gl

from audit_engine import run_audit
from audit_engine._types import Severity
from audit_engine.reports.kkp_je import build_kkp_je
from audit_engine.tests._contra import RULES, category_of, check_params
from audit_engine.tests.contra_accounts import contra_accounts
from audit_engine.tests.je_risk_screening import je_risk_screening, screen_lines

RARE = {"contra_max_journals": 3}
CATS = {
    "kas": ["1101"],
    "piutang": ["12"],
    "persediaan": ["13"],
    "aset_tetap": ["15"],
    "utang_usaha": ["2101"],
    "ekuitas": ["3"],
    "pendapatan": ["4"],
    "beban": ["6"],
}
ROLES = {k: GL_ROLES[k] for k in ("id", "date", "account", "debit", "credit")}


def journals(*js: tuple) -> pl.DataFrame:
    """js: (journal_no, [(account, debit, credit), ...])"""
    rows = [(no, a, float(d), float(c)) for no, lines in js for a, d, c in lines]
    df = pl.DataFrame(rows, schema=["journal_no", "account_no", "debit", "credit"], orient="row")
    return df.with_row_index("row_index").with_columns(
        pl.col("row_index").cast(pl.Int64),
        pl.lit("2026-05-05").str.to_date().alias("posting_date"),
    )


def pairs(df, params=None) -> dict:
    out = contra_accounts(df, ROLES, params or {})[1:]
    return {(f.data["debit_account"], f.data["credit_account"]): f for f in out}


def anomalies(p: dict) -> set:
    return {k for k, f in p.items() if f.data["anomaly"]}


def k11(df, params) -> list[str]:
    lines = screen_lines(df, ROLES, params)
    return lines.filter(pl.col("K11") == 1)["journal_no"].unique().sort().to_list()


def routine(n: int) -> list[tuple]:
    sales = [(f"S{i:03}", [("1201", 100, 0), ("4101", 0, 100)]) for i in range(n)]
    cost = [(f"C{i:03}", [("6105", 50, 0), ("1101", 0, 50)]) for i in range(n)]
    return sales + cost


def test_pairs_one_to_one_one_to_many_and_many_to_many():
    df = journals(
        ("A", [("1101", 60, 0), ("1101", 40, 0), ("4101", 0, 100)]),
        ("B", [("1201", 111, 0), ("4101", 0, 100), ("2105", 0, 11)]),
        ("C", [("1201", 100, 0), ("5101", 60, 0), ("4101", 0, 100), ("1301", 0, 60)]),
        ("D", [("1101", 5, 0)]),
    )
    before = df.clone()
    p = pairs(df)
    assert p["1101", "4101"].data["amount"] == 100  # lines of one account are aggregated
    assert p["1201", "2105"].data["amount"] == 11
    assert p["1201", "2105"].data["uncertain_count"] == 0
    c = [j for f in p.values() for j in f.data["top_journals"] if j["journal_no"] == "C"]
    assert len(c) == 4 and not any(j["certain"] for j in c)
    assert sum(j["amount"] for j in c) == pytest.approx(160)
    s = contra_accounts(df, ROLES, {})[0].data
    assert s["no_contra_journals"] == 1 and s["anomaly_count"] == 0
    assert df.equals(before)


def test_rare_pair_is_flagged_only_with_enough_history():
    df = journals(
        *routine(100),
        ("X", [("1201", 10, 0), ("6105", 0, 10)]),  # both accounts are used routinely
        ("Y", [("6999", 10, 0), ("1101", 0, 10)]),  # 6999 is used once: cannot be judged
    )
    p = pairs(df, RARE)
    assert anomalies(p) == {("1201", "6105")}
    f = p["1201", "6105"]
    assert f.severity == Severity.WARNING and f.row_refs == [400, 401]
    assert not p["6999", "1101"].data["judgeable"]
    assert contra_accounts(df, ROLES, RARE)[0].data["unjudged_pair_count"] == 1
    flagged = screen_lines(df, ROLES, RARE).filter(pl.col("K11") == 1)
    # debit side only, as K10
    assert flagged.select("journal_no", "account_no").rows() == [("X", "1201")]


def test_rare_limits_are_inclusive():
    def found(journal_count: int, n_routine: int) -> bool:
        odd = [(f"X{i}", [("1201", 9, 0), ("6105", 0, 9)]) for i in range(journal_count)]
        return ("1201", "6105") in anomalies(pairs(journals(*routine(n_routine), *odd), RARE))

    assert found(3, 100) and not found(4, 100)
    assert found(1, 19) and not found(1, 18)  # 1/20 = 5% is still rare, 1/19 is not


@pytest.mark.parametrize(("dr", "cr"), list(RULES))
def test_every_rule_flags_its_pair_but_not_the_reverse(dr, cr):
    a, b = CATS[dr][0], CATS[cr][0]
    df = journals(("J", [(a, 1, 0), (b, 0, 1)]))
    assert pairs(df, {"account_categories": CATS})[a, b].data["reasons"] == [RULES[dr, cr]]
    assert k11(df, {"account_categories": CATS}) == ["J"]
    rev = journals(("J", [(b, 1, 0), (a, 0, 1)]))
    assert k11(rev, {"account_categories": CATS}) == []


def test_longest_prefix_wins():
    cats = {"kas": ["1"], "piutang": ["12"], "beban": ["6"]}
    assert category_of("1201", cats) == "piutang"
    assert category_of("1101", cats) == "kas"
    assert category_of("9", cats) is None


def test_rule_on_uncertain_pair_is_listed_but_not_k11():
    p = {"account_categories": {**CATS, "beban": ["5", "6"]}}
    df = journals(("S", [("1201", 100, 0), ("5101", 60, 0), ("4101", 0, 100), ("1301", 0, 60)]))
    assert ("5101", "4101") in anomalies(pairs(df, p))
    assert k11(df, p) == []


def test_rare_uncertain_pair_is_k11():
    odd = ("X", [("1201", 10, 0), ("6105", 5, 0), ("4101", 0, 10), ("1101", 0, 5)])
    assert k11(journals(*routine(100), odd), RARE) == ["X"]


def test_k11_off_without_params_and_untestable_on_thin_history():
    def k(params):
        s = je_risk_screening(gl(), GL_ROLES, params)[0].data
        return s, next(c for c in s["criteria"] if c["code"] == "K11")

    _, off = k(KKP_PARAMS)
    assert not off["used"] and off["untestable"] is None
    s, thin = k({**KKP_PARAMS, **RARE})
    assert not thin["used"] and "riwayat" in thin["untestable"]
    assert (s["flagged_journals"], s["priority_journals"]) == (7, 6)  # sample KKP unchanged
    assert contra_accounts(gl(), GL_ROLES, RARE)[0].data["untestable"]
    _, on = k({**KKP_PARAMS, **RARE, "account_categories": CATS})
    assert on["used"] and on["journal_count"] == 1
    assert k11(gl(), {"account_categories": CATS}) == ["GJ-1010"]


def test_categories_matching_nothing_are_untestable_not_zero():
    for cats in ({"kas": ["99"], "beban": ["98"]}, {"kas": ["1101"]}):
        p = {"account_categories": cats}
        s = contra_accounts(gl(), GL_ROLES, p)[0].data
        assert "tidak cocok" in s["untestable"] and not s["rules_apply"]
        k = je_risk_screening(gl(), GL_ROLES, p)[0].data["criteria"][-1]
        assert k["code"] == "K11" and not k["used"] and k["untestable"]


@pytest.mark.parametrize(
    "bad",
    [
        {"account_categories": None},
        {"account_categories": {"kas": "1101"}},
        {"account_categories": {"kas": [""]}},
        {"account_categories": {"laba": ["3"]}},
        {"contra_max_share": None},
        {"contra_max_share": 0},
        {"contra_max_journals": "3"},
    ],
)
def test_check_params_rejects_wrong_shapes(bad):
    with pytest.raises(ValueError):
        check_params(bad)
    check_params({**RARE, "account_categories": CATS})
    check_params({})


def test_kkp_contains_contra_sheet():
    def book(codes, extra):
        p = {**KKP_PARAMS, **extra}
        res = run_audit(gl(), GL_ROLES, codes, dict.fromkeys(codes, p))
        findings = {
            t.test_code: [
                {"severity": f.severity.value, "summary": f.summary, "data": f.data}
                for f in t.findings
            ]
            for t in res.results
        }
        eng = dict.fromkeys(["client_name", "period_start", "period_end", "balance_date"])
        return load_workbook(io.BytesIO(build_kkp_je(
            engagement=eng, gl=gl(), gl_roles=GL_ROLES, findings=findings,
            screening_params=p, provenance={},
        )))  # fmt: skip

    codes = ["je_balance", "je_risk_screening"]
    wb = book([*codes, "contra_accounts"], {**RARE, "account_categories": CATS})
    ws = wb["JE-3B"]
    assert [ws.cell(14, k).value for k in (1, 3, 5, 9)] == ["1201", "6105", 1, "GJ-1010"]
    assert "Jarang" in wb["JE-3"]["B12"].value and wb["JE-3"]["A28"].value == "K11"
    assert book([*codes, "contra_accounts"], RARE)["JE-3B"]["B6"].value == "Tidak dapat diuji"
    assert book(codes, {})["JE-3B"]["B4"].value == "Belum diuji pada run ini"


def test_planted_pairs_in_large_gl():
    usual = [("1201", "4101"), ("1101", "1201"), ("1301", "2101"), ("2101", "1101"),
             ("6201", "2201"), ("6501", "1101")]  # fmt: skip
    js = []
    for i in range(25_000):
        d, c = usual[i % 6]
        js.append((f"J{i:05}", [(d, 1000 + i, 0), (c, 0, 1000 + i)]))
    js += [("X1", [("1201", 7, 0), ("6501", 0, 7)]), ("X2", [("2101", 7, 0), ("4101", 0, 7)])]
    df = journals(*js)
    start = time.perf_counter()
    p = pairs(df, RARE)
    hits = k11(df, RARE)
    elapsed = time.perf_counter() - start
    assert anomalies(p) == {("1201", "6501"), ("2101", "4101")}
    assert hits == ["X1", "X2"]
    assert elapsed < 2
