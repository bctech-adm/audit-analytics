"""KKP sheet listing evidence attachments (A4): ref, file name and SHA-256 per attachment."""

from __future__ import annotations

from openpyxl.worksheet.worksheet import Worksheet

from audit_engine.reports.kkp_je import _header, _title, _widths

KIND_LABELS = {"je_test": "JE-4", "topside": "JE-5", "finding": "JE-6", "fs_line": "Baris LK"}


def evidence_sheet(ws: Worksheet, rows: list[dict]) -> None:
    """rows: target_kind, target_ref, filename, file_sha256, file_size, description,
    uploaded_by, created_at (as stored in table evidence)."""
    _title(ws, "Bukti — Lampiran Bukti Audit",
           "File disimpan write-once; SHA-256 diverifikasi setiap kali diunduh.")  # fmt: skip
    _header(ws, 4, ["Kertas", "Ref", "Nama file", "SHA-256", "Ukuran (byte)", "Keterangan",
                    "Diunggah oleh", "Tanggal"])  # fmt: skip
    if not rows:
        ws.cell(5, 1, "— belum ada bukti terlampir —")
    for i, e in enumerate(rows, 5):
        created = e["created_at"]
        vals = [KIND_LABELS.get(e["target_kind"], e["target_kind"]), e["target_ref"],
                e["filename"], e["file_sha256"], e["file_size"], e.get("description") or "",
                e["uploaded_by"],
                created.isoformat(timespec="seconds") if hasattr(created, "isoformat")
                else created]  # fmt: skip
        for k, v in enumerate(vals, 1):
            ws.cell(i, k, v)
    _widths(ws, [10, 14, 36, 66, 14, 40, 20, 22])
