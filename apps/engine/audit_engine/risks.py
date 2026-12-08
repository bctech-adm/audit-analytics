"""Risk register (C3): risks of material misstatement per FS line x assertion, each linked to the
responses that answered it (audit tests, runs, KKP refs). Pure.

A risk is a working-paper entry (kind risk, ref R-n). The caller resolves each response ref to its
result (latest run of a test, a run's status, ...); `register()` joins them and flags risks with no
response, which must be visible on the dashboard.
"""

from __future__ import annotations

from audit_engine.mapping.fs_lines import FS_LINES
from audit_engine.tests.registry import all_tests

ASSERTIONS = {
    "existence": "Keberadaan / keterjadian",
    "completeness": "Kelengkapan",
    "accuracy": "Akurasi",
    "cutoff": "Pisah batas",
    "valuation": "Penilaian dan alokasi",
    "rights": "Hak dan kewajiban",
    "presentation": "Penyajian dan pengungkapan",
}
LEVELS = ("low", "medium", "high")
LEVEL_LABELS = {"low": "Rendah", "medium": "Sedang", "high": "Tinggi"}
FS_LEVEL_LABEL = "Tingkat laporan keuangan"  # fs_line "" = risk at FS level (e.g. override)
# Working-paper refs a response may point at (C4 will index them all).
KKP_REFS = {
    "JE-0": "Memo uji jurnal",
    "JE-1": "Pemahaman proses jurnal",
    "JE-2": "Kelengkapan populasi jurnal",
    "JE-2B": "Saldo berjalan buku besar",
    "JE-3": "Penyaringan jurnal berisiko",
    "JE-3B": "Pasangan akun tidak lazim",
    "JE-4": "Uji atribut jurnal",
    "JE-5": "Uji jurnal top-side",
    "JE-6": "Temuan",
    "LS": "Lead schedule",
    "AR": "Prosedur analitis",
    "SAD": "Ringkasan salah saji",
    "C2": "Materialitas",
}
RESPONSE_KINDS = ("test", "run", "kkp")


def check_risk(data: dict) -> None:
    """Cross-field rules on a validated risk; raises ValueError. Run refs are checked by the
    caller (they need the engagement's runs)."""
    if data["fs_line"] and data["fs_line"] not in FS_LINES:
        raise ValueError(f"baris LK {data['fs_line']} tidak dikenal")
    if data["fs_line"] and not data["assertion"]:
        raise ValueError("risiko pada baris LK butuh asersi")
    if data["assertion"] and data["assertion"] not in ASSERTIONS:
        raise ValueError(f"asersi harus salah satu dari {list(ASSERTIONS)}")
    if data["fraud"] and not data["significant"]:
        raise ValueError("risiko kecurangan selalu risiko signifikan (SA 240)")
    tests = set(all_tests())
    seen = set()
    for r in data["response_refs"]:
        key = (r["kind"], r["ref"])
        if key in seen:
            raise ValueError(f"respons ganda: {r['kind']} {r['ref']}")
        seen.add(key)
        if r["kind"] == "test" and r["ref"] not in tests:
            raise ValueError(f"uji audit {r['ref']} tidak ada")
        if r["kind"] == "kkp" and r["ref"] not in KKP_REFS:
            raise ValueError(f"ref KKP {r['ref']} tidak dikenal")


def register(risks: list[dict], results: dict[str, dict]) -> dict:
    """risks: current risk entries {ref, ...data}; results: {"kind:ref": result} for the response
    refs the caller could resolve. Returns rows (each response with its result) + counts."""
    rows = []
    for r in risks:
        responses = [{**x, "result": results.get(f"{x['kind']}:{x['ref']}")}
                     for x in r["response_refs"]]  # fmt: skip
        rows.append({
            **r,
            "fs_line_label": FS_LINES[r["fs_line"]][0] if r["fs_line"] else FS_LEVEL_LABEL,
            "assertion_label": ASSERTIONS.get(r["assertion"], ""),
            "responses": responses,
            "answered": bool(responses),
        })  # fmt: skip
    return {
        "rows": rows,
        "total": len(rows),
        "significant": sum(r["significant"] for r in rows),
        "fraud": sum(r["fraud"] for r in rows),
        "unanswered": [r["ref"] for r in rows if not r["answered"]],
    }
