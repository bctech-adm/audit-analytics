"""Suggest the financial-statement line (fixed Indonesian SAK chart "sak-1") per account.

SUGGESTS ONLY: the auditor confirms every line before it is used (docs/MAPPING.md).
Deterministic: the account category (id-1) picks the default line, a keyword on the account
name refines it within that category. No LLM.
"""

from __future__ import annotations

from audit_engine.mapping.accounts import _has, normalize
from audit_engine.tests._contra import ID_CATEGORIES

FS_LINE_SET = "sak-1"
# Frozen: a stored map pins only the set name. Any change to FS_LINES is a new set (sak-2).
FS_LINES: dict[str, tuple[str, str]] = {
    "kas_setara_kas": ("Kas dan setara kas", "Aset lancar"),
    "piutang_usaha": ("Piutang usaha", "Aset lancar"),
    "piutang_lain": ("Piutang lain-lain", "Aset lancar"),
    "persediaan": ("Persediaan", "Aset lancar"),
    "pajak_dibayar_dimuka": ("Pajak dibayar di muka", "Aset lancar"),
    "biaya_dibayar_dimuka": ("Biaya dibayar di muka dan uang muka", "Aset lancar"),
    "investasi": ("Investasi", "Aset tidak lancar"),
    "aset_tetap": ("Aset tetap - neto", "Aset tidak lancar"),
    "aset_takberwujud": ("Aset takberwujud", "Aset tidak lancar"),
    "aset_pajak_tangguhan": ("Aset pajak tangguhan", "Aset tidak lancar"),
    "aset_lain": ("Aset tidak lancar lainnya", "Aset tidak lancar"),
    "utang_bank": ("Utang bank jangka pendek", "Liabilitas jangka pendek"),
    "utang_usaha": ("Utang usaha", "Liabilitas jangka pendek"),
    "utang_lain": ("Utang lain-lain", "Liabilitas jangka pendek"),
    "utang_pajak": ("Utang pajak", "Liabilitas jangka pendek"),
    "beban_akrual": ("Beban akrual", "Liabilitas jangka pendek"),
    "diterima_dimuka": ("Uang muka pelanggan dan pendapatan diterima di muka", "Liabilitas jangka pendek"),
    "pinjaman_jangka_panjang": ("Pinjaman jangka panjang", "Liabilitas jangka panjang"),
    "imbalan_kerja": ("Liabilitas imbalan kerja", "Liabilitas jangka panjang"),
    "liabilitas_pajak_tangguhan": ("Liabilitas pajak tangguhan", "Liabilitas jangka panjang"),
    "modal_saham": ("Modal saham", "Ekuitas"),
    "tambahan_modal": ("Tambahan modal disetor", "Ekuitas"),
    "saldo_laba": ("Saldo laba", "Ekuitas"),
    "pendapatan": ("Pendapatan", "Laba rugi"),
    "beban_pokok": ("Beban pokok pendapatan", "Laba rugi"),
    "beban_penjualan": ("Beban penjualan", "Laba rugi"),
    "beban_umum": ("Beban umum dan administrasi", "Laba rugi"),
    "pendapatan_lain": ("Pendapatan lain-lain", "Laba rugi"),
    "beban_keuangan": ("Beban keuangan", "Laba rugi"),
    "beban_lain": ("Beban lain-lain", "Laba rugi"),
    "beban_pajak": ("Beban pajak penghasilan", "Laba rugi"),
}  # fmt: skip

DEFAULT_BY_CATEGORY = {
    "kas_bank": "kas_setara_kas", "piutang_usaha": "piutang_usaha",
    "piutang_lain": "piutang_lain", "persediaan": "persediaan",
    "dibayar_dimuka": "biaya_dibayar_dimuka", "aset_tetap": "aset_tetap",
    "akumulasi_penyusutan": "aset_tetap", "aset_lain": "aset_lain",
    "utang_usaha": "utang_usaha", "utang_pajak": "utang_pajak",
    "diterima_dimuka": "diterima_dimuka", "utang_lain": "utang_lain",
    "modal": "modal_saham", "laba_ditahan": "saldo_laba",
    "pendapatan_usaha": "pendapatan", "hpp": "beban_pokok", "beban_usaha": "beban_umum",
    "pendapatan_lain": "pendapatan_lain", "beban_lain": "beban_lain",
    "beban_pajak": "beban_pajak",
}  # fmt: skip
# Per category, first match wins: (line, words). Specific phrases before generic words.
REFINE: dict[str, list[tuple[str, list[str]]]] = {
    "dibayar_dimuka": [
        ("aset_pajak_tangguhan", ["pajak tangguhan", "deferred tax"]),
        ("pajak_dibayar_dimuka", ["ppn", "pph", "pajak", "vat", "tax"]),
    ],
    "aset_lain": [
        ("aset_pajak_tangguhan", ["pajak tangguhan", "deferred tax"]),
        ("aset_takberwujud", ["tak berwujud", "takberwujud", "goodwill", "perangkat lunak",
                              "software", "lisensi", "intangible"]),
        ("investasi", ["investasi", "penyertaan", "investment"]),
    ],
    "utang_lain": [
        ("liabilitas_pajak_tangguhan", ["pajak tangguhan", "deferred tax"]),
        ("imbalan_kerja", ["imbalan kerja", "imbalan pasca kerja", "pesangon",
                           "employee benefit"]),
        ("beban_akrual", ["masih harus dibayar", "akrual", "accrued", "accrual"]),
        ("pinjaman_jangka_panjang", ["jangka panjang", "long term", "sewa pembiayaan",
                                     "liabilitas sewa", "lease"]),
        ("utang_bank", ["bank", "kredit modal kerja", "pinjaman", "loan", "overdraft"]),
    ],
    "utang_pajak": [
        ("liabilitas_pajak_tangguhan", ["pajak tangguhan", "deferred tax"]),
    ],
    "modal": [
        ("tambahan_modal", ["agio", "tambahan modal", "additional paid"]),
    ],
    "beban_usaha": [
        ("beban_penjualan", ["penjualan", "pemasaran", "iklan", "promosi", "marketing",
                             "selling", "advertising", "pengiriman", "distribusi", "ekspedisi"]),
    ],
    "beban_lain": [
        ("beban_keuangan", ["bunga", "interest", "provisi", "beban keuangan", "biaya keuangan"]),
    ],
}  # fmt: skip


def suggest_fs_line(name: str | None, category: str | None) -> dict:
    """{fs_line, reason}; fs_line None without a category. A line is only as reliable as the
    category it derives from, so the caller carries the category's confidence over."""
    if category not in DEFAULT_BY_CATEGORY:
        return {"fs_line": None, "reason": "kategori akun belum ada"}
    text = normalize(name or "")
    for line, words in REFINE.get(category, []):
        if w := _has(text, words):
            return {"fs_line": line, "reason": f'kategori {category}, nama akun memuat "{w}"'}  # fmt: skip
    return {"fs_line": DEFAULT_BY_CATEGORY[category], "reason": f"pos baku untuk kategori {category}"}  # fmt: skip


def check_fs_map(fs_map: object) -> None:
    """Raise ValueError unless fs_map is {account: line of FS_LINE_SET}."""
    if not isinstance(fs_map, dict) or not all(
        isinstance(a, str) and a and v in FS_LINES for a, v in fs_map.items()
    ):
        raise ValueError(f"fs_map: account -> one of {list(FS_LINES)}")


assert set(DEFAULT_BY_CATEGORY) == set(ID_CATEGORIES)
assert set(DEFAULT_BY_CATEGORY.values()) | {
    line for rules in REFINE.values() for line, _ in rules
} <= set(FS_LINES)
