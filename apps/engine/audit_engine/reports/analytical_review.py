"""KKP analytical review (B4) as .xlsx. Pure: inputs -> bytes.

AR-0 summarises provenance (TB and PY dataset SHA-256, threshold, adjustment refs) and the key
ratios; AR-1 lists every FS line with its accounts, the flag and an empty column for the
management explanation (auditor input). Input = output of `tb_fluctuation.analyse` plus the
provenance the API adds.
"""

from __future__ import annotations

import io

from openpyxl import Workbook

from audit_engine.reports.kkp_je import (
    AUTO_FILL,
    BOLD,
    INPUT_FILL,
    MONEY,
    _header,
    _kv,
    _title,
    _widths,
)

PY_LABEL = {"tb_py": "TB tahun lalu", "opening": "Saldo awal TB", "none": "Tidak ada PY"}
COLS = ["Bagian", "Baris LK / Akun", "Nama Akun", "PY", "Audited", "Perubahan", "%", "Ambang",
        "Status", "Sumber PY", "Penjelasan manajemen", "Paraf / ref bukti"]  # fmt: skip


def _status(r: dict) -> str:
    if r["py"] is None:
        return "Tidak dibandingkan"
    return "Di atas ambang" if r["flagged"] else "Wajar"


def build_analytical_review(engagement: dict, review: dict, provenance: dict) -> bytes:
    """engagement: client_name, period_start, period_end; review: analyse() output;
    provenance: tb_upload_id, tb_dataset_sha256, py_upload_id, py_dataset_sha256, entry_refs,
    generated_at."""
    p = review["params"]
    wb = Workbook()
    ws = wb.active
    ws.title = "AR-0 Ringkasan"
    _title(ws, "AR-0 Ringkasan Analytical Review",
           "Saldo debit (+), kredit (-). Audited = TB + AJE + RJE. Ditandai bila |perubahan| > "
           "max(PM x k, |PY| x %).")  # fmt: skip
    _kv(ws, 3, "Klien", engagement.get("client_name"))
    _kv(ws, 4, "Periode", f"{engagement.get('period_start')} s.d. {engagement.get('period_end')}")
    _kv(ws, 5, "Materialitas pelaksanaan (PM)", p["pm"], money=True)
    _kv(ws, 6, "Ambang", f"max(PM x {p['k']:g}, |PY| x {p['pct']:g}%)")
    _kv(ws, 7, "Sumber PY", PY_LABEL[p["py_source"]] + (
        "" if p["py_source"] == "tb_py" else " (akun laba rugi tidak dibandingkan)"))  # fmt: skip
    _kv(ws, 8, "ID unggahan TB", provenance.get("tb_upload_id"))
    _kv(ws, 9, "SHA-256 dataset TB (diverifikasi saat ekspor)", provenance.get("tb_dataset_sha256"))
    _kv(ws, 10, "ID unggahan TB tahun lalu", provenance.get("py_upload_id") or "—")
    _kv(ws, 11, "SHA-256 dataset TB tahun lalu", provenance.get("py_dataset_sha256") or "—")
    _kv(ws, 12, "Jurnal penyesuaian", ", ".join(provenance.get("entry_refs") or []) or "—")
    _kv(ws, 13, "Akun belum dipetakan (tidak dianalisis)", len(review["unmapped"]))
    _kv(ws, 14, "Fluktuasi di atas ambang", review["flagged_count"])
    _kv(ws, 15, "Dibuat", provenance.get("generated_at"))
    _header(ws, 17, ["Rasio", "Tahun berjalan", "Tahun lalu"])
    for i, r in enumerate(review["ratios"], 18):
        ws.cell(i, 1, r["name"])
        ws.cell(i, 2, r["current"]).number_format = "#,##0.00"
        ws.cell(i, 3, r["py"]).number_format = "#,##0.00"
    _widths(ws, [44, 66, 16])

    ar = wb.create_sheet("AR-1 Fluktuasi")
    _title(ar, "AR-1 Fluktuasi per baris LK",
           "Baris tebal = baris LK; di bawahnya akun-akunnya. Isi penjelasan manajemen dan ref "
           "bukti untuk setiap baris yang di atas ambang (kolom kuning).")  # fmt: skip
    _header(ar, 4, COLS)
    row = 5

    def put(r: dict, section: str, label: str, name: str | None, bold: bool) -> None:
        nonlocal row
        vals = [section, label, name, r["py"], r["current"], r["change"],
                None if r["change_pct"] is None else r["change_pct"] / 100, r["threshold"],
                _status(r), PY_LABEL[r["py_source"]]]  # fmt: skip
        for c, v in enumerate(vals, 1):
            cell = ar.cell(row, c, v)
            if bold:
                cell.font = BOLD
            if 4 <= c <= 8:
                cell.number_format = "0.0%" if c == 7 else MONEY
        if r["flagged"]:
            ar.cell(row, 9).fill = AUTO_FILL
            for c in (11, 12):
                ar.cell(row, c).fill = INPUT_FILL
        row += 1

    for ln in review["lines"]:
        put(ln, ln["section"], ln["name"], None, True)
        for a in ln["accounts"]:
            put(a, "", a["account"], a["name"], False)
    _widths(ar, [24, 34, 34, 18, 18, 18, 9, 16, 18, 16, 44, 18])
    ar.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
