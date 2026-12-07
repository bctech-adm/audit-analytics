"""KKP risk register (C3) as .xlsx. Pure: inputs -> bytes.

RR-0 summarises the counts plus provenance; RR-1 lists risk -> procedure -> result, one row per
response, and one flagged row for a risk without any response.
Input = output of `audit_engine.risks.register` plus the provenance the API adds.
"""

from __future__ import annotations

import io

from openpyxl import Workbook

from audit_engine.reports.kkp_je import AUTO_FILL, ERR_FONT, WRAP, _header, _kv, _title, _widths
from audit_engine.risks import KKP_REFS, LEVEL_LABELS

KIND_LABELS = {"test": "Uji audit", "run": "Run", "kkp": "KKP"}


def procedure(resp: dict) -> str:
    if resp["kind"] == "kkp":
        return f"{resp['ref']} {KKP_REFS.get(resp['ref'], '')}".strip()
    return f"{KIND_LABELS[resp['kind']]} {resp['ref']}"


def result_text(resp: dict) -> str:
    """One-line result of a response (also used by the web page)."""
    res = resp.get("result")
    if resp["kind"] == "kkp":
        return "Lihat KKP"
    if not res:
        return "Belum dijalankan"
    if res["status"] != "done":
        return f"Run {res['status']}"
    text = f"{res['findings']} temuan (run {str(res['run_id'])[:8]})"
    return f"{text}: {res['summary']}" if res.get("summary") else text


def build_risk_register(engagement: dict, reg: dict, provenance: dict) -> bytes:
    """engagement: client_name, period_start, period_end; reg: register() output;
    provenance: risk_refs, entry_ids, generated_at."""
    wb = Workbook()
    ws = wb.active
    ws.title = "RR-0 Ringkasan"
    _title(ws, "RR-0 Register risiko salah saji material (SA 315 / SA 330)",
           "Setiap risiko (baris LK x asersi) harus punya respons: uji audit, run, atau ref KKP.")  # fmt: skip
    _kv(ws, 3, "Klien", engagement.get("client_name"))
    _kv(ws, 4, "Periode", f"{engagement.get('period_start')} s.d. {engagement.get('period_end')}")
    _kv(ws, 5, "Jumlah risiko", reg["total"])
    _kv(ws, 6, "Risiko signifikan / kecurangan", f"{reg['significant']} / {reg['fraud']}")
    c = _kv(ws, 7, "Risiko tanpa respons", ", ".join(reg["unanswered"]) or "—")
    if reg["unanswered"]:
        c.font = ERR_FONT
    _kv(
        ws,
        8,
        "Versi entri (id)",
        ", ".join(str(i) for i in provenance.get("entry_ids") or []) or "—",
    )
    _kv(ws, 9, "Dibuat", provenance.get("generated_at"))
    _widths(ws, [36, 70])

    rr = wb.create_sheet("RR-1 Risiko-Respons")
    _title(rr, "RR-1 Risiko -> prosedur -> hasil",
           "Hasil uji audit = run selesai terakhir di perikatan yang memuat uji tersebut.")  # fmt: skip
    _header(rr, 4, ["Ref", "Baris LK", "Asersi", "Uraian risiko", "Inheren", "Pengendalian",
                    "Signifikan", "Kecurangan", "Prosedur", "Hasil"])  # fmt: skip
    r = 5
    for x in reg["rows"]:
        base = [x["ref"], x["fs_line_label"], x["assertion_label"], x["description"],
                LEVEL_LABELS[x["inherent"]], LEVEL_LABELS[x["control"]],
                "Ya" if x["significant"] else "Tidak", "Ya" if x["fraud"] else "Tidak"]  # fmt: skip
        for resp in x["responses"] or [None]:
            vals = base + ([procedure(resp), result_text(resp)] if resp
                           else ["TANPA RESPONS", ""])  # fmt: skip
            for col, v in enumerate(vals, 1):
                cell = rr.cell(r, col, v)
                cell.alignment = WRAP
            if resp is None:
                rr.cell(r, 9).font = ERR_FONT
            else:
                rr.cell(r, 10).fill = AUTO_FILL
            r += 1
    _widths(rr, [8, 28, 22, 44, 10, 12, 11, 11, 30, 44])
    rr.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
