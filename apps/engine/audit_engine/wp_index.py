"""Working-paper index (C4): one row per KKP ref with status, item count, evidence, open review
notes, preparer and reviewer. Pure: the caller loads the entries, the latest run's tests and the
evidence list.

JE-0..JE-6 (incl. JE-1) share one sign-off set (the KKP Uji Jurnal is signed as a whole). Other papers have no
sign-off yet: their preparer is the author of the latest entry and the reviewer is empty.
"""

from __future__ import annotations

from audit_engine.checklists import CLOSED, ITEMS
from audit_engine.je1 import ASPECTS as JE1_ASPECTS
from audit_engine.je1 import is_complete
from audit_engine.risks import KKP_REFS

STATUSES = ("not_started", "in_progress", "done")
# KKP ref -> test codes whose presence in the latest finished GL run fills the sheet
RUN_SHEETS = {
    "JE-2": ("je_balance",),
    "JE-2B": ("gl_running_balance", "tb_rollforward"),
    "JE-3": ("je_risk_screening",),
    "JE-3B": ("contra_accounts",),
}
NOTE_TARGETS = {
    "je0": "JE-0",
    "je1": "JE-1",
    "paraf": "JE-0",
    "je4": "JE-4",
    "je5": "JE-5",
    "je6": "JE-6",
}
EVIDENCE_TARGETS = {"je_test": "JE-4", "topside": "JE-5", "finding": "JE-6", "fs_line": "LS"}
REVIEW_SLOTS = ("eqr", "partner", "manager", "senior")  # highest level first
TITLES = {
    **KKP_REFS,
    "AJE": "Jurnal penyesuaian",
    "RR": "Register risiko",
    "CL": "Checklist tahapan",
    "EV": "Bukti audit",
}
ORDER = ["JE-0", "JE-1", "JE-2", "JE-2B", "JE-3", "JE-3B", "JE-4", "JE-5", "JE-6",
         "C2", "LS", "AR", "AJE", "SAD", "RR", "CL", "EV"]  # fmt: skip


def _count_status(n: int, open_: int) -> str:
    return "not_started" if n == 0 else "in_progress" if open_ else "done"


def _sign(e: dict | None) -> dict | None:
    if not e:
        return None
    d = e["data"]
    return {"name": d.get("name"), "date": d.get("date"), "slot": e["ref"],
            "stale": bool(e.get("stale"))}  # fmt: skip


def _last_author(entries: list[dict]) -> dict | None:
    if not entries:
        return None
    e = max(entries, key=lambda e: e["id"])
    return {"name": e.get("author"), "date": str(e.get("created_at") or "")[:10] or None,
            "slot": None, "stale": False}  # fmt: skip


def build_index(
    cur: dict[str, list[dict]],
    run_tests: list[str] | None,
    evidence: list[dict],
    has_tb: bool,
) -> list[dict]:
    """Index rows in KKP order.

    cur: current working-paper entries by kind (``workpaper.current``); sign-offs carry
        ``stale``; JE-4/5 entries carry ``result`` (``attribute_result``).
    run_tests: test codes of the latest finished GL run (None = no run yet).
    evidence: attachments, each with ``target_kind``.
    has_tb: an ingested trial balance exists (lead sheets, analytics, SAD can be built).
    """
    tests = set(run_tests or [])
    notes = {ref: 0 for ref in ORDER}
    for e in cur["review_note"]:
        if e["data"]["status"] != "closed":
            notes[NOTE_TARGETS[e["data"]["target_ref"]]] += 1
    ev = {ref: 0 for ref in ORDER}
    for x in evidence:
        ev[EVIDENCE_TARGETS[x["target_kind"]]] += 1
    ev["EV"] = len(evidence)

    signs = {e["ref"]: e for e in cur["signoff"]}
    je_prepared = _sign(signs.get("prepared"))
    je_reviewed = _sign(next((signs[s] for s in REVIEW_SLOTS if s in signs), None))

    memo = cur["memo"][0]["data"] if cur["memo"] else None
    risks = cur["risk"]
    unanswered = sum(not e["data"]["response_refs"] for e in risks)
    checklist = {e["ref"]: e["data"]["status"] for e in cur["checklist"]}
    closed = sum(checklist.get(i["code"]) in CLOSED for i in ITEMS)
    findings_open = sum(e["data"]["status"] == "Terbuka" for e in cur["finding"])
    tb_status = "done" if has_tb else "not_started"

    rows: dict[str, dict] = {
        "JE-0": {"status": "done" if memo and memo.get("conclusion", "").strip()
                 else "in_progress" if memo else "not_started",
                 "items": None, "detail": "Kesimpulan terisi" if memo
                 and memo.get("conclusion", "").strip() else "Kesimpulan belum diisi"},
        "C2": {"status": "done" if cur["materiality"] else "not_started", "items": None,
               "detail": "Materialitas tersimpan" if cur["materiality"] else "Belum dihitung"},
        "LS": {"status": tb_status, "items": None, "detail": "Dari TB terakhir" if has_tb
               else "Belum ada TB"},
        "AR": {"status": tb_status, "items": None, "detail": "Dari TB terakhir" if has_tb
               else "Belum ada TB"},
        "SAD": {"status": tb_status, "items": None,
                "detail": "Dari temuan JE-6 dan TB terakhir" if has_tb else "Belum ada TB"},
        "AJE": {"status": _count_status(len(cur["adjustment"]), 0),
                "items": len(cur["adjustment"]), "detail": "AJE / RJE / PAJE"},
        "RR": {"status": _count_status(len(risks), unanswered), "items": len(risks),
               "detail": f"{unanswered} tanpa respons"},
        "CL": {"status": "not_started" if closed == 0 else "done" if closed == len(ITEMS)
               else "in_progress", "items": len(ITEMS), "detail": f"{closed}/{len(ITEMS)} selesai"},
        "EV": {"status": _count_status(len(evidence), 0), "items": len(evidence),
               "detail": "Lampiran di semua ref"},
    }  # fmt: skip
    je1_done = sum(is_complete(e["data"]) for e in cur["je1"])
    rows["JE-1"] = {"status": _count_status(len(cur["je1"]), len(JE1_ASPECTS) - je1_done),
                    "items": len(cur["je1"]),
                    "detail": f"{je1_done}/{len(JE1_ASPECTS)} aspek terdokumentasi"}  # fmt: skip
    for ref, codes in RUN_SHEETS.items():
        ran = bool(tests & set(codes))
        rows[ref] = {"status": "done" if ran else "not_started", "items": None,
                     "detail": "Dari run terakhir" if ran else "Belum diuji pada run terakhir"}  # fmt: skip
    for ref, kind in (("JE-4", "je_test"), ("JE-5", "topside")):
        es = cur[kind]
        incomplete = sum(e.get("result") == "Belum selesai" for e in es)
        exceptions = sum(e.get("result") == "Pengecualian" for e in es)
        rows[ref] = {"status": _count_status(len(es), incomplete), "items": len(es),
                     "detail": f"{incomplete} belum selesai, {exceptions} pengecualian"}  # fmt: skip
    rows["JE-6"] = {"status": _count_status(len(cur["finding"]), findings_open),
                    "items": len(cur["finding"]), "detail": f"{findings_open} terbuka"}  # fmt: skip

    authors = {"C2": cur["materiality"], "AJE": cur["adjustment"], "RR": risks,
               "CL": cur["checklist"]}  # fmt: skip
    out = []
    for ref in ORDER:
        je = ref.startswith("JE-")
        out.append({
            "ref": ref,
            "title": TITLES[ref],
            **rows[ref],
            "evidence": ev[ref],
            "open_notes": notes[ref],
            "prepared": je_prepared if je else _last_author(authors.get(ref, [])),
            "reviewed": je_reviewed if je else None,
        })  # fmt: skip
    return out
