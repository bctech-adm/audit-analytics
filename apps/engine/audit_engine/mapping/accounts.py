"""Suggest a category of the Indonesian chart of accounts (rule set "id-1") per GL account.

SUGGESTS ONLY: the auditor confirms every category before it is used (docs/MAPPING.md).
Deterministic keyword dictionary on the account name, the leading digit of the account number
as a fallback. No LLM.
"""

from __future__ import annotations

import re

from audit_engine.tests._contra import ID_CATEGORIES

# First match wins: specific phrases before the generic words that they contain
# ("akumulasi penyusutan" before "penyusutan", "biaya dibayar dimuka" before "biaya").
KEYWORDS: list[tuple[str, list[str]]] = [
    (
        "akumulasi_penyusutan",
        [
            "akumulasi penyusutan",
            "akum penyusutan",
            "akm penyusutan",
            "akumulasi amortisasi",
            "accumulated depreciation",
            "accumulated amortization",
        ],
    ),
    (
        "beban_pajak",
        [
            "beban pajak penghasilan",
            "pajak penghasilan badan",
            "beban pajak kini",
            "beban pajak tangguhan",
            "manfaat pajak",
            "income tax expense",
        ],
    ),
    (
        "dibayar_dimuka",
        [
            "dibayar dimuka",
            "bayar dimuka",
            "uang muka pembelian",
            "uang muka pemasok",
            "uang muka supplier",
            "uang muka karyawan",
            "uang muka dinas",
            "uang muka proyek",
            "ppn masukan",
            "kelebihan pembayaran pajak",
            "prepaid",
            "prepayment",
            "advance to supplier",
            "vat in",
        ],
    ),
    (
        "diterima_dimuka",
        [
            "diterima dimuka",
            "uang muka pelanggan",
            "uang muka penjualan",
            "uang muka customer",
            "uang muka konsumen",
            "customer deposit",
            "unearned revenue",
            "deferred revenue",
            "advance from customer",
        ],
    ),
    (
        "utang_pajak",
        [
            "utang pajak",
            "hutang pajak",
            "ppn keluaran",
            "pph terutang",
            "pajak terutang",
            "taxes payable",
            "tax payable",
            "vat out",
        ],
    ),
    ("utang_lain", ["masih harus dibayar", "akrual", "accrued", "accrual"]),
    ("hpp", ["harga pokok", "hpp", "beban pokok", "cost of goods", "cost of sales", "cogs"]),
    (
        "beban_lain",
        [
            "beban lain",
            "biaya lain",
            "beban bunga",
            "biaya bunga",
            "rugi selisih kurs",
            "kerugian selisih kurs",
            "selisih kurs rugi",
            "administrasi bank",
            "biaya bank",
            "beban bank",
            "provisi bank",
            "kerugian penjualan aset",
            "rugi penjualan aset",
            "beban diluar usaha",
            "beban non operasional",
            "other expense",
            "interest expense",
        ],
    ),
    (
        "pendapatan_lain",
        [
            "pendapatan lain",
            "pendapatan bunga",
            "jasa giro",
            "laba selisih kurs",
            "keuntungan selisih kurs",
            "selisih kurs laba",
            "laba penjualan aset",
            "keuntungan penjualan aset",
            "pendapatan diluar usaha",
            "pendapatan non operasional",
            "other income",
            "interest income",
        ],
    ),
    (
        "beban_usaha",
        [
            "beban",
            "biaya",
            "expense",
            "gaji",
            "upah",
            "honorarium",
            "penyusutan",
            "amortisasi",
            "depreciation",
        ],
    ),
    (
        "piutang_usaha",
        [
            "piutang usaha",
            "piutang dagang",
            "piutang pelanggan",
            "cadangan kerugian",
            "penyisihan piutang",
            "ckpn",
            "accounts receivable",
            "trade receivable",
            "allowance for",
        ],
    ),
    ("pendapatan_usaha", ["penjualan", "pendapatan", "revenue", "sales"]),
    (
        "laba_ditahan",
        [
            "laba ditahan",
            "saldo laba",
            "laba tahun berjalan",
            "laba rugi tahun berjalan",
            "ikhtisar laba rugi",
            "dividen",
            "deviden",
            "retained earnings",
        ],
    ),
    ("modal", ["modal", "ekuitas", "saham", "agio", "prive", "share capital", "equity"]),
    (
        "utang_usaha",
        [
            "utang usaha",
            "hutang usaha",
            "utang dagang",
            "hutang dagang",
            "utang supplier",
            "utang pemasok",
            "accounts payable",
            "trade payable",
        ],
    ),
]
# Words whose side of the balance sheet only the account number tells: {first digit: category}
BY_DIGIT: list[tuple[list[str], dict[str, str]]] = [
    (["uang muka", "advance"], {"1": "dibayar_dimuka", "2": "diterima_dimuka"}),
    (["pph", "ppn", "pajak", "tax"], {"1": "dibayar_dimuka", "2": "utang_pajak"}),
    (["pinjaman", "loan"], {"1": "piutang_lain", "2": "utang_lain"}),
]
GENERIC: list[tuple[str, list[str]]] = [
    ("utang_lain", ["utang", "hutang", "payable", "liabilitas", "kewajiban"]),
    ("piutang_lain", ["piutang", "receivable"]),
    ("kas_bank", ["kas", "bank", "cash", "giro", "deposito", "petty"]),
    (
        "persediaan",
        [
            "persediaan",
            "inventory",
            "inventories",
            "barang dagang",
            "bahan baku",
            "barang jadi",
            "barang dalam proses",
            "stock",
        ],
    ),
    (
        "aset_tetap",
        [
            "aset tetap",
            "aktiva tetap",
            "tanah",
            "bangunan",
            "gedung",
            "kendaraan",
            "mesin",
            "peralatan",
            "inventaris",
            "komputer",
            "furniture",
            "konstruksi dalam pengerjaan",
            "aset dalam penyelesaian",
            "fixed asset",
            "property plant",
            "equipment",
        ],
    ),
    (
        "aset_lain",
        [
            "aset lain",
            "aktiva lain",
            "deposit",
            "jaminan",
            "goodwill",
            "tak berwujud",
            "investasi",
            "pajak tangguhan",
            "intangible",
        ],
    ),
]
# Leading digit of a common Indonesian chart: fallback when the name says nothing
FALLBACK = {"1": "aset_lain", "2": "utang_lain", "3": "modal", "4": "pendapatan_usaha",
            "5": "hpp", "6": "beban_usaha", "7": "pendapatan_lain", "8": "beban_lain"}  # fmt: skip
# Leading digits usual for a category; a name match outside them is only "sedang"
USUAL_DIGITS = {
    **dict.fromkeys(["kas_bank", "piutang_usaha", "piutang_lain", "persediaan",
                     "dibayar_dimuka", "aset_tetap", "akumulasi_penyusutan", "aset_lain"], "1"),
    **dict.fromkeys(["utang_usaha", "utang_pajak", "diterima_dimuka", "utang_lain"], "2"),
    **dict.fromkeys(["modal", "laba_ditahan"], "3"),
    "pendapatan_usaha": "4", "hpp": "5", "beban_usaha": "56789", "pendapatan_lain": "4789",
    "beban_lain": "56789", "beban_pajak": "56789",
}  # fmt: skip


def normalize(name: str) -> str:
    s = re.sub(r"[^0-9a-z]+", " ", (name or "").lower())
    s = re.sub(r"\bdi muka\b", "dimuka", s)
    return f" {' '.join(s.split())} "


def _has(text: str, words: list[str]) -> str | None:
    return next((w for w in words if f" {w} " in text), None)


def suggest_category(account: str, name: str | None) -> dict:
    """{category, confidence ("tinggi"|"sedang"|"rendah"|None), reason}; category None when
    neither the name nor the number gives a hint."""
    text, digit = normalize(name or ""), (account or "")[:1]
    hit = None
    # "Utang Gaji", "Piutang Karyawan": the leading word names the account, not the rest
    lead = text.split()[0] if text.strip() else ""
    if lead in ("utang", "hutang", "piutang"):
        trade = _has(text, ["usaha", "dagang", "supplier", "pemasok", "pelanggan"])
        if lead == "piutang":
            hit = ("piutang_usaha" if trade else "piutang_lain", f'nama akun diawali "{lead}"')
        elif _has(text, ["pajak", "pph", "ppn"]):
            hit = ("utang_pajak", f'nama akun diawali "{lead}" dan memuat pajak')
        else:
            hit = ("utang_usaha" if trade else "utang_lain", f'nama akun diawali "{lead}"')
    for cat, words in [] if hit else KEYWORDS:
        if w := _has(text, words):
            hit = (cat, f'nama akun memuat "{w}"')
            break
    if not hit:
        for words, by in BY_DIGIT:
            if (w := _has(text, words)) and digit in by:
                hit = (by[digit], f'nama akun memuat "{w}", nomor akun diawali {digit}')
                break
    if not hit:
        for cat, words in GENERIC:
            if w := _has(text, words):
                hit = (cat, f'nama akun memuat "{w}"')
                break
    if hit:
        cat, reason = hit
        if digit.isdigit() and digit not in USUAL_DIGITS[cat]:
            return {
                "category": cat,
                "confidence": "sedang",
                "reason": f"{reason}; nomor akun diawali {digit}, tidak lazim untuk kategori ini",
            }
        return {"category": cat, "confidence": "tinggi", "reason": reason}
    if digit in FALLBACK:
        return {
            "category": FALLBACK[digit],
            "confidence": "rendah",
            "reason": f"hanya dari nomor akun diawali {digit}",
        }
    return {"category": None, "confidence": None, "reason": "nama dan nomor akun tidak dikenali"}


assert {c for c, _ in KEYWORDS + GENERIC} | set(FALLBACK.values()) <= set(ID_CATEGORIES)
assert set(USUAL_DIGITS) == set(ID_CATEGORIES)
