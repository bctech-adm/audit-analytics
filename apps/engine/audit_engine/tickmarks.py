"""Tick marks & cross-references (A3) on working-paper items. Pure.

A target is a working-paper item addressed as ``"kind:ref"`` (``je_test:J-001``, ``finding:2``,
``fs_line:BS-01``, ``adjustment:AJE-1`` ...), never a raw GL line. The engagement legend is the
built-in DEFAULT_LEGEND plus legend entries (ref = symbol) that add, re-word or delete a symbol.
"""

from __future__ import annotations

DEFAULT_LEGEND = {
    "✓": "Diperiksa ke dokumen pendukung, sesuai",
    "Σ": "Dijumlah ulang (footing/cross-footing), sesuai",
    "↔": "Dicocokkan ke buku besar / neraca saldo / KKP lain, sesuai",
    "⊗": "Pengecualian, lihat temuan JE-6",
}
TARGET_KINDS = {
    "je_test": "JE-4",
    "topside": "JE-5",
    "finding": "JE-6",
    "fs_line": "Baris LK",
    "adjustment": "Penyesuaian",
}


def parse_target(target: str) -> tuple[str, str]:
    """``"kind:ref"`` -> (kind, ref). Raises ValueError for an unknown kind or an empty ref."""
    kind, sep, ref = (target or "").partition(":")
    if not sep or kind not in TARGET_KINDS or not ref.strip():
        raise ValueError(
            f"target harus berbentuk kind:ref, kind salah satu dari {list(TARGET_KINDS)}"
        )
    return kind, ref.strip()


def target_label(target: str) -> str:
    """``"je_test:J-001"`` -> ``"JE-4 J-001"`` (KKP sheet + ref)."""
    kind, _, ref = target.partition(":")
    return f"{TARGET_KINDS.get(kind, kind)} {ref}"


def legend(entries: list[dict], marks: list[dict]) -> list[dict]:
    """Current legend: defaults overlaid with legend entries ``{ref: symbol, data: {meaning,
    deleted}}``, each with how many current marks ``{data: {symbols}}`` use it."""
    out = {s: {"symbol": s, "meaning": m, "default": True} for s, m in DEFAULT_LEGEND.items()}
    for e in entries:  # current versions, deleted ones included (they hide a default)
        if e["data"].get("deleted"):
            out.pop(e["ref"], None)
        else:
            out[e["ref"]] = {"symbol": e["ref"], "meaning": e["data"]["meaning"],
                             "default": e["ref"] in DEFAULT_LEGEND}  # fmt: skip
    for row in out.values():
        row["used"] = sum(row["symbol"] in m["data"].get("symbols", []) for m in marks)
    return list(out.values())


def backlinks(xrefs: list[dict]) -> dict[str, list[str]]:
    """to_ref -> from_refs of the current cross-references ``{data: {from_ref, to_ref}}``."""
    out: dict[str, list[str]] = {}
    for x in xrefs:
        out.setdefault(x["data"]["to_ref"], []).append(x["data"]["from_ref"])
    return out
