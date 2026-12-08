"""KKP lead sheets (one sheet per financial-statement line) as .xlsx. Pure: inputs -> bytes.

LS-0 summarises every FS line with provenance (TB dataset SHA-256, FS chart, adjustment refs);
LS-n lists the accounts of one line; "Belum dipetakan" lists TB accounts without a confirmed
FS line. Input = output of `audit_engine.lead_sheets.lead_sheets`.
"""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from audit_engine.lead_sheets import KEYS, _total
from audit_engine.reports.evidence import evidence_sheet
from audit_engine.reports.kkp_je import BOLD, MONEY, _header, _kv, _title, _widths

COLS = ["PY (saldo awal)", "Unadjusted", "AJE", "RJE", "Audited", "PAJE (tidak dibukukan)"]


def _money_row(ws: Worksheet, row: int, start: int, values: dict, bold: bool = False) -> None:
    for i, k in enumerate(KEYS):
        c = ws.cell(row, start + i, values[k])
        c.number_format = MONEY
        if bold:
            c.font = BOLD


def _accounts(ws: Worksheet, title: str, note: str, rows: list[dict], totals: dict | None):
    _title(ws, title, note)
    _header(ws, 4, ["No Akun", "Nama Akun", *COLS, "Ref Penyesuaian"])
    r = 5
    for a in rows:
        ws.cell(r, 1, a["account"])
        ws.cell(r, 2, a["name"])
        _money_row(ws, r, 3, a)
        ws.cell(r, 9, ", ".join(a["refs"]))
        r += 1
    if totals:
        ws.cell(r, 2, "Total").font = BOLD
        _money_row(ws, r, 3, totals, bold=True)
    _widths(ws, [12, 36, 18, 18, 16, 16, 18, 18, 24])
    ws.freeze_panes = "A5"


def build_lead_sheets(
    engagement: dict, sheets: dict, provenance: dict, evidence: list[dict] | None = None
) -> bytes:
    """engagement: client_name, period_start, period_end; sheets: lead_sheets() output;
    provenance: tb_upload_id, tb_dataset_sha256, fs_line_set, entry_refs, generated_at;
    evidence: attachments linked to FS lines; given → a "Bukti" sheet lists them."""
    wb = Workbook()
    ws = wb.active
    ws.title = "LS-0 Ringkasan"
    _title(ws, "LS-0 Ringkasan Lead Schedule",
           "Saldo debit (+), kredit (-). Audited = Unadjusted + AJE + RJE; PAJE hanya dicatat "
           "(ringkasan selisih), tidak dibukukan. PY = saldo awal TB.")  # fmt: skip
    _kv(ws, 3, "Klien", engagement.get("client_name"))
    _kv(ws, 4, "Periode", f"{engagement.get('period_start')} s.d. {engagement.get('period_end')}")
    _kv(ws, 5, "Bagan baris LK", provenance.get("fs_line_set"))
    _kv(ws, 6, "ID unggahan TB", provenance.get("tb_upload_id"))
    _kv(ws, 7, "SHA-256 dataset TB (diverifikasi saat ekspor)", provenance.get("tb_dataset_sha256"))
    _kv(ws, 8, "Jurnal penyesuaian", ", ".join(provenance.get("entry_refs") or []) or "—")
    _kv(ws, 9, "Dibuat", provenance.get("generated_at"))
    _header(ws, 11, ["Sheet", "Baris LK", "Bagian", *COLS])
    r = 12
    for i, line in enumerate(sheets["lines"], 1):
        name = f"LS-{i}"
        ws.cell(r, 1, name)
        ws.cell(r, 2, line["name"])
        ws.cell(r, 3, line["section"])
        _money_row(ws, r, 4, line["totals"])
        _accounts(wb.create_sheet(name), f"{name} {line['name']}", line["section"],
                  line["accounts"], line["totals"])  # fmt: skip
        r += 1
    if sheets["unmapped"]:
        ws.cell(r, 1, "Belum dipetakan")
        ws.cell(r, 2, "Akun tanpa baris LK terkonfirmasi")
        _money_row(ws, r, 4, _total(sheets["unmapped"]))
        _accounts(wb.create_sheet("Belum dipetakan"), "Akun belum dipetakan ke baris LK",
                  "Konfirmasi baris LK di halaman pemetaan akun.", sheets["unmapped"], None)  # fmt: skip
        r += 1
    ws.cell(r, 2, "Total (harus 0 bila TB seimbang)").font = BOLD
    _money_row(ws, r, 4, sheets["totals"], bold=True)
    _widths(ws, [16, 44, 26, 18, 18, 16, 16, 18, 18])
    if evidence is not None:
        evidence_sheet(wb.create_sheet("Bukti"), evidence)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
