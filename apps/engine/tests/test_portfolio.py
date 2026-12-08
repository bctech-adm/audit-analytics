"""C6 portfolio row: every figure is a direct aggregate of the C4 index rows."""

from datetime import date

from test_wp_index import empty, entry

from audit_engine.portfolio import signoff_level, summarize
from audit_engine.wp_index import build_index


def sign(slot, stale=False):
    return {"name": "X", "date": "2026-12-01", "slot": slot, "stale": stale}


def test_signoff_level():
    assert signoff_level(None, None) == 0
    assert signoff_level(sign("prepared", stale=True), sign("partner")) == 0
    assert signoff_level(sign("prepared"), None) == 1
    assert signoff_level(sign("prepared"), sign("manager", stale=True)) == 1
    assert signoff_level(sign("prepared"), sign("senior")) == 2
    assert signoff_level(sign("prepared"), sign("eqr")) == 3


def test_summary_matches_index_rows():
    cur = empty()
    cur["memo"] = [entry(1, "memo", "je0", {"conclusion": "OK"})]
    cur["je_test"] = [entry(2, "je_test", "J1", {}, result="Belum selesai")]
    cur["review_note"] = [
        entry(3, "review_note", "n1", {"status": "open", "target_ref": "je4"}),
        entry(4, "review_note", "n2", {"status": "closed", "target_ref": "je5"}),
        entry(5, "review_note", "n3", {"status": "open", "target_ref": "paraf"}),
    ]
    cur["signoff"] = [entry(6, "signoff", "prepared", {"name": "A", "date": "2026-12-01"}),
                      entry(7, "signoff", "manager", {"name": "B", "date": "2026-12-02"})]  # fmt: skip
    rows = build_index(cur, None, [], False)
    eng = {"stage": "response", "period_end": date(2026, 12, 31),
           "report_date": date(2027, 3, 31), "locked_at": None}  # fmt: skip
    s = summarize(eng, rows, date(2027, 3, 1))
    assert s["open_notes"] == sum(r["open_notes"] for r in rows) == 2
    assert s["papers_total"] == len(rows)
    assert s["papers_done"] == sum(r["status"] == "done" for r in rows) == 1  # JE-0 memo
    assert s["papers_in_progress"] == 1  # JE-4
    assert s["signoff_level"] == 2 and s["signoff_levels"] == 3
    assert s["days_to_report"] == 30
    assert summarize({**eng, "report_date": None}, rows, date(2027, 3, 1))["days_to_report"] is None
    assert summarize(eng, rows, date(2027, 4, 2))["days_to_report"] == -2
