"""Working-paper entries (KKP JE-0/4/5/6 + sign-off): validation and derived values. Pure.

Entries are insert-only versions; ``current()`` picks the latest per (kind, ref).
"""

from __future__ import annotations

import hashlib
import json
from typing import Literal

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
    conclusion: str = ""
    profit_per_tb: float | None = None
    topside_net: float | None = None
    profit_per_fs: float | None = None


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


MODELS: dict[str, type[_Base]] = {
    "memo": MemoData,
    "je_test": JeTestData,
    "topside": TopsideData,
    "finding": FindingData,
    "signoff": SignoffData,
}


def validate_data(kind: str, ref: str | None, data: dict) -> dict:
    """Validated, normalised entry data (JSON-ready). Raises ValueError on bad input."""
    if kind not in MODELS:
        raise ValueError(f"unknown kind: {kind}")
    if kind == "signoff" and ref not in SIGNOFF_ROLES:
        raise ValueError(f"sign-off role must be one of {SIGNOFF_ROLES}")
    if kind == "memo" and ref not in (None, "je0"):
        raise ValueError("memo ref must be 'je0'")
    if kind in ("je_test", "topside") and not (ref or "").strip():
        raise ValueError(f"{kind} needs a ref")
    return MODELS[kind].model_validate(data).model_dump(mode="json")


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
    return (0, int(ref), "") if ref.isdigit() else (1, 0, ref)


def next_finding_ref(entries: list[dict]) -> str:
    nums = [int(e["ref"]) for e in entries if e["kind"] == "finding" and e["ref"].isdigit()]
    return str(max(nums, default=0) + 1)


def state_hash(cur: dict[str, list[dict]], run_id) -> str:
    """Fingerprint of the working paper a reviewer signs: current entry versions + the run."""
    items = sorted((k, e["ref"], e["id"]) for k, es in cur.items() if k != "signoff" for e in es)
    payload = json.dumps({"run_id": str(run_id) if run_id else None, "entries": items})
    return hashlib.sha256(payload.encode()).hexdigest()


def signoff_error(
    slot: str, role: str | None, user_id: str, signoffs: list[dict]
) -> tuple[int, str] | None:
    """(HTTP status, reason) why this user may not sign `slot` now; None = allowed.

    `signoffs`: current sign-off entries with `stale` set. Only fresh ones count: a stale
    sign-off no longer vouches for the paper.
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
    return None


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
    }
