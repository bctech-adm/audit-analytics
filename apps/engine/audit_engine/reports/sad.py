"""KKP summary of audit differences (B5) as .xlsx. Pure: inputs -> bytes.

SAD-0 summarises materiality, the clearly-trivial threshold, the accumulated total and the
conclusion level plus provenance; SAD-1 lists every item; SAD-2 the net effect per FS line.
Input = output of `audit_engine.sad.summarise` plus the provenance the API adds.
"""

from __future__ import annotations

import io

from openpyxl import Workbook

from audit_engine.reports.kkp_je import AUTO_FILL, MONEY, _header, _kv, _title, _widths

LEVEL_LABEL = {
    "below_pm": "Di bawah PM",
    "above_pm": "Melebihi PM, di bawah OM",
    "above_om": "Melebihi OM",
    "no_materiality": "Materialitas belum diisi",
}


def build_sad(engagement: dict, sad: dict, provenance: dict) -> bytes:
    """engagement: client_name, period_start, period_end; sad: summarise() output;
    provenance: tb_upload_id, tb_dataset_sha256, entry_refs, finding_refs, generated_at."""
    p, t = sad["params"], sad["totals"]
    wb = Workbook()
    ws = wb.active
    ws.title = "SAD-0 Ringkasan"
    _title(ws, "SAD-0 Ringkasan Salah Saji yang Tidak Dikoreksi (SA 450)",
           "Item = PAJE + temuan JE-6 'Salah saji' yang belum dikoreksi. Item <= batas jelas "
           "tidak material tidak diakumulasi.")  # fmt: skip
    _kv(ws, 3, "Klien", engagement.get("client_name"))
    _kv(ws, 4, "Periode", f"{engagement.get('period_start')} s.d. {engagement.get('period_end')}")
    _kv(ws, 5, "Materialitas keseluruhan (OM)", p["om"], money=True)
    _kv(ws, 6, "Materialitas pelaksanaan (PM)", p["pm"], money=True)
    _kv(ws, 7, f"Batas jelas tidak material (OM x {p['trivial_pct']:g}%)",
        p["trivial_threshold"], money=True)  # fmt: skip
    _kv(ws, 8, "Jumlah item / di bawah batas", f"{t['items']} / {t['trivial']}")
    _kv(ws, 9, "Akumulasi salah saji (di atas batas)", t["accumulated"], money=True)
    _kv(ws, 10, "Dampak ke laba (PAJE, baris laba rugi)", t["profit"], money=True)
    _kv(ws, 11, "Temuan JE-6 tanpa alokasi baris LK", t["unallocated"], money=True)
    _kv(ws, 12, "Kesimpulan", LEVEL_LABEL[sad["level"]])
    ws.cell(12, 2).fill = AUTO_FILL
    _kv(ws, 13, "Pertimbangan kualitatif auditor", "", inp=True)
    _kv(ws, 14, "ID unggahan TB", provenance.get("tb_upload_id") or "—")
    _kv(ws, 15, "SHA-256 dataset TB (diverifikasi saat ekspor)",
        provenance.get("tb_dataset_sha256") or "—")  # fmt: skip
    _kv(ws, 16, "Jurnal penyesuaian", ", ".join(provenance.get("entry_refs") or []) or "—")
    _kv(ws, 17, "Temuan JE-6", ", ".join(provenance.get("finding_refs") or []) or "—")
    _kv(ws, 18, "Dibuat", provenance.get("generated_at"))
    _widths(ws, [46, 66])

    it = wb.create_sheet("SAD-1 Item")
    _title(it, "SAD-1 Daftar item salah saji",
           "Dampak laba negatif = laba turun bila dikoreksi. Temuan JE-6 tidak punya akun, "
           "sehingga dampak laba dan baris LK kosong.")  # fmt: skip
    _header(it, 4, ["Sumber", "Ref", "Uraian", "Ref temuan", "Jumlah", "Dampak laba",
                    "Jelas tidak material", "Akun belum dipetakan"])  # fmt: skip
    for r, x in enumerate(sad["items"], 5):
        vals = [x["source"], x["ref"], x["description"], x["finding_ref"], x["amount"],
                x["profit"], "Ya" if x["trivial"] else "Tidak",
                ", ".join(x["unmapped_accounts"])]  # fmt: skip
        for c, v in enumerate(vals, 1):
            cell = it.cell(r, c, v)
            if c in (5, 6):
                cell.number_format = MONEY
    _widths(it, [10, 10, 48, 12, 18, 18, 18, 24])
    it.freeze_panes = "A5"

    ln = wb.create_sheet("SAD-2 Baris LK")
    _title(
        ln,
        "SAD-2 Dampak bersih per baris LK",
        "Hanya item di atas batas. Debit (+), kredit (-). Ditandai bila |dampak| >= PM.",
    )
    _header(ln, 4, ["Bagian", "Baris LK", "Dampak bersih", "Status"])
    rows = [(x["section"], x["name"], x["net"], x["flagged"]) for x in sad["lines"]]
    if sad["unmapped_net"]:
        rows.append(("", "Akun belum dipetakan", sad["unmapped_net"], False))
    for r, (section, name, net, flagged) in enumerate(rows, 5):
        ln.cell(r, 1, section)
        ln.cell(r, 2, name)
        ln.cell(r, 3, net).number_format = MONEY
        ln.cell(r, 4, ">= PM" if flagged else "")
        if flagged:
            ln.cell(r, 4).fill = AUTO_FILL
    _widths(ln, [24, 44, 18, 10])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
