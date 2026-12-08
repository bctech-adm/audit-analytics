"""Partner portfolio (C6): one summary row per engagement, derived only from its C4 index rows
so the counts match the working-paper index exactly. Pure."""

from __future__ import annotations

from datetime import date

# Sign-off levels of the KKP Uji Jurnal, in order; a stale sign-off does not count.
SIGNOFF_LEVELS = ("prepared", "reviewed", "approved")
APPROVER_SLOTS = ("partner", "eqr")


def signoff_level(prepared: dict | None, reviewed: dict | None) -> int:
    """0..3 fresh sign-off levels from the JE-0 index row (reviewed = highest reviewer slot)."""
    if not prepared or prepared["stale"]:
        return 0
    if not reviewed or reviewed["stale"]:
        return 1
    return 3 if reviewed["slot"] in APPROVER_SLOTS else 2


def summarize(eng: dict, rows: list[dict], today: date) -> dict:
    """Portfolio row for one engagement.

    eng: engagement with ``stage``, ``period_end``, ``report_date`` (date or None), ``locked_at``.
    rows: its C4 index rows (``wp_index.build_index``).
    """
    je0 = next(r for r in rows if r["ref"] == "JE-0")
    report = eng["report_date"]
    return {
        "papers_total": len(rows),
        "papers_done": sum(r["status"] == "done" for r in rows),
        "papers_in_progress": sum(r["status"] == "in_progress" for r in rows),
        "open_notes": sum(r["open_notes"] for r in rows),
        "signoff_level": signoff_level(je0["prepared"], je0["reviewed"]),
        "signoff_levels": len(SIGNOFF_LEVELS),
        "days_to_report": (report - today).days if report else None,
    }
