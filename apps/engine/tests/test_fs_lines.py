"""Financial-statement lines (set sak-1): suggestion from category + account name."""

import pytest

from audit_engine.mapping.accounts import suggest_category
from audit_engine.mapping.fs_lines import (
    DEFAULT_BY_CATEGORY,
    FS_LINES,
    check_fs_map,
    suggest_fs_line,
)

NAMES = [
    ("1101", "Kas Kecil", "kas_setara_kas"),
    ("1110", "Deposito Berjangka", "kas_setara_kas"),
    ("1201", "Piutang Usaha", "piutang_usaha"),
    ("1210", "Piutang Karyawan", "piutang_lain"),
    ("1301", "Persediaan Barang Dagang", "persediaan"),
    ("1401", "Sewa Dibayar Dimuka", "biaya_dibayar_dimuka"),
    ("1403", "PPN Masukan", "pajak_dibayar_dimuka"),
    ("1404", "PPh Pasal 23 Dibayar Dimuka", "pajak_dibayar_dimuka"),
    ("1501", "Kendaraan", "aset_tetap"),
    ("1509", "Akumulasi Penyusutan Kendaraan", "aset_tetap"),
    ("1601", "Aset Pajak Tangguhan", "aset_pajak_tangguhan"),
    ("1602", "Goodwill", "aset_takberwujud"),
    ("1603", "Investasi pada Entitas Asosiasi", "investasi"),
    ("1604", "Uang Jaminan Sewa", "aset_lain"),
    ("2101", "Utang Usaha", "utang_usaha"),
    ("2102", "Utang Bank BCA", "utang_bank"),
    ("2103", "Biaya Masih Harus Dibayar", "beban_akrual"),
    ("2104", "Utang PPh 21", "utang_pajak"),
    ("2105", "Uang Muka Pelanggan", "diterima_dimuka"),
    ("2106", "Utang Gaji", "utang_lain"),
    ("2201", "Utang Bank Jangka Panjang", "pinjaman_jangka_panjang"),
    ("2202", "Liabilitas Imbalan Kerja", "imbalan_kerja"),
    ("2203", "Liabilitas Pajak Tangguhan", "liabilitas_pajak_tangguhan"),
    ("3101", "Modal Saham", "modal_saham"),
    ("3102", "Agio Saham", "tambahan_modal"),
    ("3201", "Saldo Laba", "saldo_laba"),
    ("4101", "Penjualan", "pendapatan"),
    ("5101", "Harga Pokok Penjualan", "beban_pokok"),
    ("6101", "Beban Gaji Kantor", "beban_umum"),
    ("6201", "Beban Iklan dan Promosi", "beban_penjualan"),
    ("6202", "Beban Pengiriman", "beban_penjualan"),
    ("7101", "Pendapatan Jasa Giro", "pendapatan_lain"),
    ("8101", "Beban Bunga Pinjaman", "beban_keuangan"),
    ("8102", "Rugi Selisih Kurs", "beban_lain"),
    ("9101", "Beban Pajak Penghasilan", "beban_pajak"),
]


@pytest.mark.parametrize(("account", "name", "line"), NAMES)
def test_suggests_line_from_category_and_name(account, name, line):
    cat = suggest_category(account, name)["category"]
    s = suggest_fs_line(name, cat)
    assert s["fs_line"] == line, (cat, s)
    assert s["reason"]


def test_every_category_has_a_default_line():
    for cat, line in DEFAULT_BY_CATEGORY.items():
        assert suggest_fs_line(None, cat) == {
            "fs_line": line,
            "reason": f"pos baku untuk kategori {cat}",
        }


def test_no_category_no_line():
    assert suggest_fs_line("Kas", None)["fs_line"] is None
    assert suggest_fs_line("Kas", "unknown")["fs_line"] is None


def test_refinement_stays_within_category():
    # "penjualan" refines beban_usaha only; under pendapatan_usaha it stays revenue
    assert suggest_fs_line("Penjualan Ekspor", "pendapatan_usaha")["fs_line"] == "pendapatan"
    assert suggest_fs_line("Beban Bank", "beban_lain")["fs_line"] == "beban_lain"


def test_check_fs_map():
    check_fs_map({"1101": "kas_setara_kas"})
    check_fs_map({})
    for bad in ({"1101": "kas"}, {"": "kas_setara_kas"}, ["1101"], {"1101": None}):
        with pytest.raises(ValueError, match="fs_map"):
            check_fs_map(bad)


def test_line_sections():
    sections = {s for _, s in FS_LINES.values()}
    assert sections == {
        "Aset lancar",
        "Aset tidak lancar",
        "Liabilitas jangka pendek",
        "Liabilitas jangka panjang",
        "Ekuitas",
        "Laba rugi",
    }
