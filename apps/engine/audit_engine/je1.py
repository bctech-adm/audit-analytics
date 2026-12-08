"""KKP Uji Jurnal JE-1: understanding of the journal-entry process and its controls (SA 240,
SA 315). Fixed aspects as in the sample KKP; the auditor documents each one in-app.
"""

from __future__ import annotations

# ref ("1".."13") -> aspect, in KKP order
ASPECTS = {
    "1": "Jenis jurnal otomatis dari sub-sistem (penjualan, pembelian, payroll, persediaan)",
    "2": "Jurnal manual: siapa yang membuat dan jenis transaksinya",
    "3": "Jurnal berulang (recurring)",
    "4": "Jurnal penyesuaian akhir periode",
    "5": "Jurnal top-side / konsolidasi di luar sistem",
    "6": "Otorisasi jurnal manual (matriks otorisasi, batas nilai)",
    "7": "Pemisahan tugas pembuat – penyetuju (maker-checker)",
    "8": "Hak akses posting (superuser, direksi, IT)",
    "9": "Penutupan periode (period lock) dan pembukaan kembali",
    "10": "Lokasi dokumen pendukung (voucher, approval log di sistem)",
    "11": "Hasil ITGC terkait (manajemen akses, change management)",
    "12": "Proses penutupan buku & penyusunan laporan keuangan (timeline)",
    "13": 'Karakteristik "jurnal tidak biasa" untuk klien ini (dasar kriteria JE-3)',
}
EVIDENCE = ("Inquiry", "Inspeksi", "Observasi", "Kombinasi")


def is_complete(data: dict) -> bool:
    """An aspect is documented once it has a description and a weakness answer."""
    return bool(data.get("description", "").strip()) and data.get("weakness") in ("Ya", "Tidak")
