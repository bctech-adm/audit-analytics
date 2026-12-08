"""Working-paper entries (KKP JE-0/4/5/6 + sign-off): validation and derived values. Pure.

Entries are insert-only versions; ``current()`` picks the latest per (kind, ref).
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

from audit_engine.adjustments import check_lines
from audit_engine.je1 import ASPECTS as JE1_ASPECTS
from audit_engine.risks import check_risk
from audit_engine.tickmarks import parse_target
from pydantic import BaseModel, ConfigDict, Field

Tick = Literal["✓", "✗", "N/A"] | None
ATTR_KEYS = ["A", "B", "C", "D", "E"]
# KKP sign-off slot -> (level, minimum user role). Admins manage users and never sign.
SIGNOFF_SLOTS = {
    "prepared": ("prepared", "staff"),
    "senior": ("reviewed", "senior"),
    "manager": ("reviewed", "manager"),
    "partner": ("approved", "partner"),
    "eqr": ("approved", "partner"),
}
SIGNOFF_ROLES = list(SIGNOFF_SLOTS)
ROLE_RANK = {"staff": 1, "senior": 2, "manager": 3, "partner": 4}
LEVEL_NEEDS = {"prepared": [], "reviewed": ["prepared"], "approved": ["prepared", "reviewed"]}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Attributes(_Base):
    A: Tick = None  # supporting documents
    B: Tick = None  # authorisation
    C: Tick = None  # account & period
    D: Tick = None  # amount accurate
    E: Tick = None  # business rationale


class MemoData(_Base):
    risk_ref: str = ""
    scope: str = ""
    system: str = ""
    extraction: str = ""  # extraction date & by whom
    analytics_tool: str = ""
    approach: str = ""
    conclusion: str = ""
    profit_per_tb: float | None = None
    topside_net: float | None = None
    profit_per_fs: float | None = None


class Je1Data(_Base):
    """JE-1 process understanding for one fixed aspect (ref = aspect number)."""

    description: str = ""
    evidence: Literal["Inquiry", "Inspeksi", "Observasi", "Kombinasi"] | None = None
    interviewee: str = ""  # name / position / date
    weakness: Literal["Ya", "Tidak"] | None = None
    wp_ref: str = ""


class JeTestData(_Base):
    attributes: Attributes = Attributes()
    reversal: Literal["Ya", "Tidak"] | None = None
    documents: str = ""
    wp_ref: str = ""
    finding_ref: str = ""
    deleted: bool = False


class TopsideData(_Base):
    type: Literal["Penyesuaian akhir periode", "Top-side", "Reklasifikasi", "Eliminasi konsolidasi"]
    description: str = ""
    debit_account: str = ""
    credit_account: str = ""
    amount: float | None = None
    made_by: str = ""
    approved_by: str = ""
    attributes: Attributes = Attributes()
    notes: str = ""
    finding_ref: str = ""
    deleted: bool = False


class FindingData(_Base):
    journal_ref: str = ""
    source: Literal["JE-4", "JE-5", "Lainnya"] = "JE-4"
    description: str = Field(min_length=1)
    category: Literal["Salah saji", "Defisiensi pengendalian", "Indikasi kecurangan", "Lainnya"]
    misstatement: float | None = None
    assertions: str = ""
    follow_up: str = ""
    communicated_via: (
        Literal[
            "SAD – usulan koreksi (SA 450)",
            "Management letter (SA 265)",
            "Komunikasi TCWG (SA 260/240)",
            "Tidak perlu",
        ]
        | None
    ) = None
    management_response: str = ""
    status: Literal["Terbuka", "Selesai"] = "Terbuka"
    deleted: bool = False


class SignoffData(_Base):
    """Client sends nothing; name, date, level, user and state hash are set by the server."""


class ReviewNoteData(_Base):
    """One message in a review-note thread; each reply is a new version of the same ref."""

    target_ref: Literal["je0", "je1", "je4", "je5", "je6", "paraf"]  # KKP tab the note points at
    text: str = Field(min_length=1)
    status: Literal["open", "answered", "closed"] = "open"


class AdjustmentLine(_Base):
    account: str
    debit: float = 0
    credit: float = 0


class AdjustmentData(_Base):
    """AJE / RJE / PAJE (audit_engine.adjustments). The server adds tb_upload_id."""

    type: Literal["AJE", "RJE", "PAJE"]
    lines: list[AdjustmentLine]
    reason: str = Field(min_length=1)
    finding_ref: str = ""
    deleted: bool = False


class MaterialityData(_Base):
    """C2 input; the server adds the TB benchmarks, OM/PM/trivial and the TB hash.
    Written only via PUT /engagements/{id}/materiality (ref "c2")."""

    benchmark: Literal["revenue", "total_assets", "profit_before_tax", "equity"]
    pct: float
    pm_pct: float
    trivial_pct: float
    rationale: str = Field(min_length=1)


class ChecklistData(_Base):
    """C1 stage checklist item state (ref = item code). The server adds the checklist version.
    Written only via PUT /engagements/{id}/checklist/{code}."""

    status: Literal["open", "done", "na"]
    note: str = ""


class ResponseRef(_Base):
    kind: Literal["test", "run", "kkp"]
    ref: str = Field(min_length=1)


class RiskData(_Base):
    """C3 risk (ref R-n); fs_line "" = FS-level risk. Written only via the risks route."""

    fs_line: str = ""
    assertion: str = ""
    description: str = Field(min_length=1)
    inherent: Literal["low", "medium", "high"]
    control: Literal["low", "medium", "high"]
    significant: bool = False
    fraud: bool = False
    response_refs: list[ResponseRef] = []
    deleted: bool = False


class TickmarkLegendData(_Base):
    """A3 legend symbol (ref = the symbol): adds, re-words or deletes one."""

    meaning: str = ""
    deleted: bool = False


class TickmarkData(_Base):
    """A3 marks on one target (ref = "kind:ref"); symbols must be in the engagement legend."""

    symbols: list[str] = []
    note: str = ""
    deleted: bool = False


class XrefData(_Base):
    """A3 one-way cross-reference between two targets ("kind:ref"); ref auto-numbered."""

    from_ref: str
    to_ref: str
    deleted: bool = False


MODELS: dict[str, type[_Base]] = {
    "memo": MemoData,
    "je1": Je1Data,
    "je_test": JeTestData,
    "topside": TopsideData,
    "finding": FindingData,
    "signoff": SignoffData,
    "review_note": ReviewNoteData,
    "adjustment": AdjustmentData,
    "materiality": MaterialityData,
    "checklist": ChecklistData,
    "risk": RiskData,
    "tickmark_legend": TickmarkLegendData,
    "tickmark": TickmarkData,
    "xref": XrefData,
}


def validate_data(kind: str, ref: str | None, data: dict) -> dict:
    """Validated, normalised entry data (JSON-ready). Raises ValueError on bad input."""
    if kind not in MODELS:
        raise ValueError(f"unknown kind: {kind}")
    if kind == "signoff" and ref not in SIGNOFF_ROLES:
        raise ValueError(f"sign-off role must be one of {SIGNOFF_ROLES}")
    if kind == "memo" and ref not in (None, "je0"):
        raise ValueError("memo ref must be 'je0'")
    if kind == "je1" and ref not in JE1_ASPECTS:
        raise ValueError(f"aspek JE-1 harus salah satu dari 1–{len(JE1_ASPECTS)}")
    if kind in ("je_test", "topside") and not (ref or "").strip():
        raise ValueError(f"{kind} needs a ref")
    out = MODELS[kind].model_validate(data).model_dump(mode="json")
    if kind == "checklist" and out["status"] == "na" and not out["note"].strip():
        raise ValueError("status N/A butuh alasan (catatan)")
    if kind == "risk":
        for r in out["response_refs"]:
            r["ref"] = r["ref"].strip()
        if not out["deleted"]:
            check_risk(out)
    if kind == "tickmark_legend":
        if not (ref or "").strip() or len(ref) > 8:
            raise ValueError("simbol tick mark wajib diisi (maks. 8 karakter)")
        if not out["deleted"] and not out["meaning"].strip():
            raise ValueError("arti simbol wajib diisi")
    if kind == "tickmark":
        parse_target(ref or "")
        out["symbols"] = list(dict.fromkeys(s.strip() for s in out["symbols"] if s.strip()))
        if not out["deleted"] and not out["symbols"]:
            raise ValueError("pilih minimal satu simbol (atau hapus tanda)")
    if kind == "xref":
        for end in ("from_ref", "to_ref"):
            out[end] = ":".join(parse_target(out[end]))
        if out["from_ref"] == out["to_ref"]:
            raise ValueError("referensi silang tidak boleh ke dirinya sendiri")
    if kind == "adjustment":
        for ln in out["lines"]:
            ln["account"] = ln["account"].strip()
        if not out["deleted"]:
            check_lines(out["lines"])
    return out


def attribute_result(attrs: dict | None) -> str:
    """KKP 'Hasil (auto)': any ✗ -> Pengecualian; all five filled -> Memuaskan."""
    vals = [(attrs or {}).get(k) for k in ATTR_KEYS]
    if "✗" in vals:
        return "Pengecualian"
    if all(vals):
        return "Memuaskan"
    return "Belum selesai"


def current(entries: list[dict]) -> dict[str, list[dict]]:
    """Latest version per (kind, ref), deleted ones dropped, grouped by kind (ordered by ref)."""
    latest: dict[tuple[str, str], dict] = {}
    for e in sorted(entries, key=lambda e: e["id"]):
        latest[(e["kind"], e["ref"])] = e
    out: dict[str, list[dict]] = {k: [] for k in MODELS}
    for (kind, _), e in sorted(latest.items(), key=lambda kv: (kv[0][0], _ref_key(kv[0][1]))):
        if not e["data"].get("deleted"):
            out[kind].append(e)
    return out


def _ref_key(ref: str):
    if ref.isdigit():
        return (0, int(ref), "")
    head, _, n = ref.rpartition("-")  # AJE-2 before AJE-10
    return (1, head, int(n)) if head and n.isdigit() else (1, ref, 0)


def latest(entries: list[dict], kind: str) -> list[dict]:
    """Latest version per ref of one kind, deleted ones included (legend deletions hide a
    default symbol, so they must stay visible)."""
    out = {e["ref"]: e for e in sorted(entries, key=lambda e: e["id"]) if e["kind"] == kind}
    return list(out.values())


def next_ref(entries: list[dict], kind: str) -> str:
    """Next sequential number for auto-numbered kinds (finding, review_note, xref)."""
    nums = [int(e["ref"]) for e in entries if e["kind"] == kind and e["ref"].isdigit()]
    return str(max(nums, default=0) + 1)


def next_adjustment_ref(entries: list[dict], type_: str) -> str:
    """Adjustments are numbered per type: AJE-1, AJE-2, RJE-1 ..."""
    nums = [int(n) for e in entries if e["kind"] == "adjustment"
            for t, _, n in [e["ref"].partition("-")] if t == type_ and n.isdigit()]  # fmt: skip
    return f"{type_}-{max(nums, default=0) + 1}"


def review_note_error(
    prev: dict | None, status: str, role: str | None, user_id: str
) -> tuple[int, str] | None:
    """(HTTP status, reason) why this user may not post this note version; None = allowed.

    `prev`: current version of the note (None = new note). Closing or reopening a note is
    the reviewer's call: only the user who opened it, or a manager/partner.
    """
    if prev is None:
        return None if status == "open" else (400, "catatan baru harus berstatus open")
    was = prev["data"]["status"]
    if "closed" in (was, status):
        reviewer = prev["data"].get("opened_by") == user_id or ROLE_RANK.get(role or "", 0) >= 3
        if not reviewer:
            return (
                403,
                "hanya pembuka catatan atau manajer/partner yang boleh menutup/membuka ulang",
            )
    return None


def state_hash(cur: dict[str, list[dict]], run_id) -> str:
    """Fingerprint of the working paper a reviewer signs: current entry versions + the run."""
    items = sorted(
        (k, e["ref"], e["id"])
        for k, es in cur.items()
        # notes discuss the paper; checklists and risks are papers of their own
        if k not in ("signoff", "review_note", "checklist", "risk", "tickmark_legend")
        for e in es
    )
    payload = json.dumps({"run_id": str(run_id) if run_id else None, "entries": items})
    return hashlib.sha256(payload.encode()).hexdigest()


def signoff_error(
    slot: str, role: str | None, user_id: str, signoffs: list[dict], open_notes: int = 0
) -> tuple[int, str] | None:
    """(HTTP status, reason) why this user may not sign `slot` now; None = allowed.

    `signoffs`: current sign-off entries with `stale` set. Only fresh ones count: a stale
    sign-off no longer vouches for the paper. `open_notes`: review notes not yet closed;
    approval is refused while any exist.
    """
    level, min_role = SIGNOFF_SLOTS[slot]
    if ROLE_RANK.get(role or "", 0) < ROLE_RANK[min_role]:
        return 403, f"paraf {slot} butuh peran minimal {min_role}"
    fresh = [e for e in signoffs if not e.get("stale")]
    if any(e["ref"] != slot and e["data"].get("user_id") == user_id for e in fresh):
        return 409, "pengguna yang sama tidak boleh memaraf lebih dari satu kolom"
    have = {SIGNOFF_SLOTS[e["ref"]][0] for e in fresh if e["ref"] in SIGNOFF_SLOTS}
    missing = [lv for lv in LEVEL_NEEDS[level] if lv not in have]
    if missing:
        return 409, f"paraf {slot} butuh paraf {', '.join(missing)} yang berlaku lebih dulu"
    if level == "approved" and open_notes:
        return 409, f"masih ada {open_notes} catatan reviu yang belum ditutup"
    return None


def open_notes(cur: dict[str, list[dict]]) -> int:
    return sum(e["data"]["status"] != "closed" for e in cur["review_note"])


def summary(cur: dict[str, list[dict]]) -> dict:
    tests = cur["je_test"]
    tops = cur["topside"]
    finds = cur["finding"]
    res = [attribute_result(e["data"]["attributes"]) for e in tests]
    tres = [attribute_result(e["data"]["attributes"]) for e in tops]
    return {
        "je_tested": len(tests),
        "je_tested_value": round(
            sum(float(e["data"].get("snapshot", {}).get("value") or 0) for e in tests), 2
        ),
        "je_exceptions": res.count("Pengecualian"),
        "je_incomplete": res.count("Belum selesai"),
        "topside_tested": len(tops),
        "topside_exceptions": tres.count("Pengecualian"),
        "findings": len(finds),
        "findings_open": sum(e["data"]["status"] == "Terbuka" for e in finds),
        "misstatement_total": round(sum(e["data"].get("misstatement") or 0 for e in finds), 2),
        "fraud_indications": sum(e["data"]["category"] == "Indikasi kecurangan" for e in finds),
        "notes_open": open_notes(cur),
        "adjustments": {
            t: sum(e["data"]["type"] == t for e in cur["adjustment"])
            for t in ("AJE", "RJE", "PAJE")
        },
    }
