"""C4 working-paper index: every ref listed, counts match the underlying entries."""

from audit_engine.checklists import ITEMS
from audit_engine.wp_index import ORDER, build_index

KINDS = ("memo", "je1", "je_test", "topside", "finding", "signoff", "review_note", "adjustment",
         "materiality", "checklist", "risk")  # fmt: skip


def entry(i, kind, ref, data, **extra):
    return {"id": i, "kind": kind, "ref": ref, "data": data, "author": f"user{i}",
            "created_at": "2026-12-08T10:00:00", **extra}  # fmt: skip


def empty():
    return {k: [] for k in KINDS}


def by_ref(rows):
    return {r["ref"]: r for r in rows}


def test_empty_engagement_lists_every_ref_not_started():
    rows = build_index(empty(), None, [], False)
    assert [r["ref"] for r in rows] == ORDER
    assert all(r["title"] for r in rows)
    st = {r["ref"]: r["status"] for r in rows}
    assert set(st.values()) == {"not_started"}
    assert by_ref(rows)["CL"]["items"] == len(ITEMS)
    assert all(r["prepared"] is None and r["reviewed"] is None for r in rows)


def test_counts_status_notes_evidence_and_signoffs():
    cur = empty()
    cur["memo"] = [entry(1, "memo", "je0", {"conclusion": "OK"})]
    cur["je1"] = [entry(19, "je1", "1", {"description": "SJ dari modul Sales", "weakness": "Tidak"}),
                  entry(20, "je1", "7", {"description": "", "weakness": "Ya"})]  # fmt: skip
    cur["je_test"] = [entry(2, "je_test", "J1", {}, result="Memuaskan"),
                      entry(3, "je_test", "J2", {}, result="Belum selesai")]  # fmt: skip
    cur["topside"] = [entry(4, "topside", "T1", {}, result="Pengecualian")]
    cur["finding"] = [entry(5, "finding", "1", {"status": "Terbuka"}),
                      entry(6, "finding", "2", {"status": "Selesai"})]  # fmt: skip
    cur["review_note"] = [
        entry(7, "review_note", "1", {"target_ref": "je4", "status": "open"}),
        entry(8, "review_note", "2", {"target_ref": "paraf", "status": "answered"}),
        entry(9, "review_note", "3", {"target_ref": "je6", "status": "closed"}),
    ]
    cur["signoff"] = [
        entry(10, "signoff", "prepared", {"name": "Ani", "date": "2026-12-01"}),
        entry(11, "signoff", "senior", {"name": "Budi", "date": "2026-12-02"}, stale=True),
        entry(12, "signoff", "manager", {"name": "Citra", "date": "2026-12-03"}),
    ]
    cur["adjustment"] = [entry(13, "adjustment", "AJE-1", {"type": "AJE"})]
    cur["risk"] = [entry(14, "risk", "R-1", {"response_refs": []}),
                   entry(15, "risk", "R-2", {"response_refs": [{"kind": "test", "ref": "x"}]})]  # fmt: skip
    cur["checklist"] = [entry(16, "checklist", ITEMS[0]["code"], {"status": "done"}),
                        entry(17, "checklist", ITEMS[1]["code"], {"status": "open"})]  # fmt: skip
    cur["materiality"] = [entry(18, "materiality", "c2", {})]
    evidence = [{"target_kind": "je_test"}, {"target_kind": "je_test"},
                {"target_kind": "finding"}, {"target_kind": "fs_line"}]  # fmt: skip

    r = by_ref(build_index(cur, ["je_balance", "tb_rollforward"], evidence, True))

    assert r["JE-0"]["status"] == "done" and r["JE-0"]["open_notes"] == 1  # paraf note
    assert (r["JE-1"]["items"], r["JE-1"]["status"]) == (2, "in_progress")
    assert r["JE-1"]["detail"] == "1/13 aspek terdokumentasi"
    assert (r["JE-2"]["status"], r["JE-2B"]["status"]) == ("done", "done")
    assert (r["JE-3"]["status"], r["JE-3B"]["status"]) == ("not_started", "not_started")
    assert (r["JE-4"]["items"], r["JE-4"]["status"], r["JE-4"]["open_notes"]) == (
        2,
        "in_progress",
        1,
    )
    assert (r["JE-5"]["items"], r["JE-5"]["status"]) == (1, "done")
    assert (r["JE-6"]["items"], r["JE-6"]["status"], r["JE-6"]["open_notes"]) == (
        2,
        "in_progress",
        0,
    )
    assert (r["JE-4"]["evidence"], r["JE-6"]["evidence"], r["LS"]["evidence"]) == (2, 1, 1)
    assert r["EV"]["items"] == r["EV"]["evidence"] == 4
    assert (r["AJE"]["items"], r["AJE"]["status"]) == (1, "done")
    assert (r["RR"]["items"], r["RR"]["status"]) == (2, "in_progress")
    assert r["RR"]["detail"] == "1 tanpa respons"
    assert (r["CL"]["status"], r["CL"]["detail"]) == ("in_progress", f"1/{len(ITEMS)} selesai")
    assert r["C2"]["status"] == r["LS"]["status"] == r["SAD"]["status"] == "done"
    # JE refs share the KKP Uji Jurnal sign-off; the highest reviewer slot wins
    for ref in ("JE-0", "JE-4", "JE-6"):
        assert r[ref]["prepared"]["name"] == "Ani"
        assert (r[ref]["reviewed"]["name"], r[ref]["reviewed"]["slot"]) == ("Citra", "manager")
    # other papers: preparer = author of the latest entry, no reviewer yet
    assert r["RR"]["prepared"]["name"] == "user15" and r["RR"]["reviewed"] is None
    assert r["LS"]["prepared"] is None
    assert sum(r[k]["open_notes"] for k in r) == 2  # closed note not counted
