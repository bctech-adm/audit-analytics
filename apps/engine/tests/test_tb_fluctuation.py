"""B4 analytical review: fluctuation per FS line vs prior year + key ratios."""

import polars as pl

from audit_engine import run_audit
from audit_engine.tests.registry import all_tests
from audit_engine.tests.tb_fluctuation import analyse

CUR = [
    {"account": "1101", "name": "Kas", "opening": 800, "current": 900},
    {"account": "1201", "name": "Piutang", "opening": 1000, "current": 3000},  # planted
    {"account": "2101", "name": "Utang Usaha", "opening": -500, "current": -600},
    {"account": "4101", "name": "Penjualan", "opening": 0, "current": -12000},
    {"account": "5101", "name": "HPP", "opening": 0, "current": 7300},
    {"account": "9999", "name": "Suspense", "opening": 0, "current": 10},
]
FS_MAP = {"1101": "kas_setara_kas", "1201": "piutang_usaha", "2101": "utang_usaha",
          "4101": "pendapatan", "5101": "beban_pokok"}  # fmt: skip
PY = [
    {"account": "1101", "name": "Kas", "closing": 800},
    {"account": "1201", "name": "Piutang", "closing": 1000},
    {"account": "2101", "name": "Utang Usaha", "closing": -500},
    {"account": "4101", "name": "Penjualan", "closing": -10000},
    {"account": "5101", "name": "HPP", "closing": 6000},
    {"account": "1301", "name": "Persediaan lama", "closing": 50},  # closed during the year
]


def _line(out, code):
    return next(ln for ln in out["lines"] if ln["code"] == code)


def test_planted_fluctuation_flagged_with_py_tb():
    out = analyse(CUR, PY, {**FS_MAP, "1301": "persediaan"}, {"pm": 500})
    ar = _line(out, "piutang_usaha")
    assert (ar["py"], ar["change"], ar["change_pct"], ar["threshold"]) == (1000, 2000, 200, 500)
    assert ar["flagged"] and ar["py_source"] == "tb_py"
    rev = _line(out, "pendapatan")  # -2,000 change, threshold max(500, 1,000) -> flagged
    assert (rev["change"], rev["threshold"], rev["flagged"]) == (-2000, 1000, True)
    assert _line(out, "beban_pokok")["flagged"]  # 1,300 > max(500, 600)
    assert not _line(out, "kas_setara_kas")["flagged"]  # 100 < 500
    inv = _line(out, "persediaan")  # account gone this year: current 0, change -50
    assert (inv["current"], inv["change"], inv["flagged"]) == (0, -50, False)
    assert out["flagged_count"] == 3
    assert [a["account"] for a in out["unmapped"]] == ["9999"]


def test_without_py_tb_balance_sheet_uses_opening_and_pl_has_no_py():
    out = analyse(CUR, None, FS_MAP, {"pm": 500})
    assert _line(out, "piutang_usaha")["py"] == 1000
    assert _line(out, "piutang_usaha")["py_source"] == "opening"
    rev = _line(out, "pendapatan")
    assert (rev["py"], rev["flagged"], rev["py_source"]) == (None, False, "none")
    assert out["params"]["py_source"] == "opening"


def test_threshold_pct_when_pm_missing():
    out = analyse(CUR, PY, FS_MAP, {"pct": 25})
    assert _line(out, "kas_setara_kas")["threshold"] == 200
    assert not _line(out, "kas_setara_kas")["flagged"]  # 100 < 200
    assert _line(out, "utang_usaha")["flagged"] is False  # 100 < 125


def test_ratios_current_and_py():
    r = {x["code"]: x for x in analyse(CUR, PY, FS_MAP, {})["ratios"]}
    assert r["current_ratio"]["current"] == round(3900 / 600, 2)
    assert r["current_ratio"]["py"] == round(1800 / 500, 2)
    assert r["gpm_pct"]["current"] == round(4700 / 12000 * 100, 2)
    assert r["dso_days"]["current"] == round(3000 / 12000 * 365, 2)
    assert r["dpo_days"]["py"] == round(500 / 6000 * 365, 2)
    no_py = {x["code"]: x for x in analyse(CUR, None, FS_MAP, {})["ratios"]}
    assert no_py["gpm_pct"]["py"] is None and no_py["current_ratio"]["py"] == 3.6


def test_registered_and_runs_through_engine():
    assert "tb_fluctuation" in all_tests()
    roles = {"account": "acct", "account_name": "nm", "opening": "op", "closing": "cl"}
    cur = pl.DataFrame({"acct": [c["account"] for c in CUR], "nm": [c["name"] for c in CUR],
                        "op": [float(c["opening"]) for c in CUR],
                        "cl": [float(c["current"]) for c in CUR]})  # fmt: skip
    py = pl.DataFrame({"acct": [p["account"] for p in PY], "nm": [p["name"] for p in PY],
                       "op": [0.0] * len(PY), "cl": [float(p["closing"]) for p in PY]})  # fmt: skip
    res = run_audit(cur, roles, ["tb_fluctuation"], {"tb_fluctuation": {"pm": 500,
                    "fs_map": FS_MAP}}, datasets={"tb_py": (py, roles)})  # fmt: skip
    f = res.results[0].findings
    assert f[0].data["kind"] == "summary" and f[0].data["flagged_count"] == 3
    assert {x.data["code"] for x in f[1:]} == {"piutang_usaha", "pendapatan", "beban_pokok"}
    # no FS map: judged per account
    res = run_audit(cur, roles, ["tb_fluctuation"], {"tb_fluctuation": {"pm": 500}},
                    datasets={"tb_py": (py, roles)})
    assert {x.data["account"] for x in res.results[0].findings[1:]} == {"1201", "4101", "5101"}
