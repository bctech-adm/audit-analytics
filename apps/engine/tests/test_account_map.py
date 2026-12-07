"""Account categories (rule set id-1): keyword suggestions and the Indonesian rule matrix."""

import polars as pl
import pytest
from test_contra_accounts import CATS, RARE, ROLES, journals, k11, pairs, routine
from test_je_tests import GL_ROLES, KKP_PARAMS, gl

from audit_engine.mapping.accounts import suggest_category
from audit_engine.tests._contra import ID_CATEGORIES, ID_RULES, check_params
from audit_engine.tests.contra_accounts import contra_accounts
from audit_engine.tests.je_risk_screening import screen_lines

NAMES = [
    ("1101", "Kas Kecil", "kas_bank"),
    ("1102", "Bank BCA", "kas_bank"),
    ("1103", "Kas & Setara Kas", "kas_bank"),
    ("1110", "Deposito Berjangka", "kas_bank"),
    ("1201", "Piutang Usaha", "piutang_usaha"),
    ("1202", "Piutang Dagang - PT Abadi", "piutang_usaha"),
    ("1209", "Cadangan Kerugian Penurunan Nilai Piutang", "piutang_usaha"),
    ("1210", "Piutang Karyawan", "piutang_lain"),
    ("1211", "Piutang Lain-lain", "piutang_lain"),
    ("1301", "Persediaan Barang Dagang", "persediaan"),
    ("1302", "Persediaan Bahan Baku", "persediaan"),
    ("1401", "Biaya Dibayar Di Muka", "dibayar_dimuka"),
    ("1402", "Sewa Dibayar Dimuka", "dibayar_dimuka"),
    ("1403", "PPN Masukan", "dibayar_dimuka"),
    ("1404", "PPh Pasal 23 Dibayar Dimuka", "dibayar_dimuka"),
    ("1405", "Uang Muka Pembelian", "dibayar_dimuka"),
    ("1406", "Uang Muka", "dibayar_dimuka"),
    ("1407", "PPh 22", "dibayar_dimuka"),
    ("1501", "Tanah", "aset_tetap"),
    ("1502", "Bangunan Kantor", "aset_tetap"),
    ("1503", "Kendaraan", "aset_tetap"),
    ("1504", "Peralatan Kantor", "aset_tetap"),
    ("1509", "Akumulasi Penyusutan Kendaraan", "akumulasi_penyusutan"),
    ("1510", "Akum. Penyusutan Bangunan", "akumulasi_penyusutan"),
    ("1601", "Uang Jaminan Sewa", "aset_lain"),
    ("1602", "Aset Tak Berwujud", "aset_lain"),
    ("2101", "Utang Usaha", "utang_usaha"),
    ("2102", "Hutang Dagang", "utang_usaha"),
    ("2201", "Utang Gaji", "utang_lain"),
    ("2202", "Biaya Yang Masih Harus Dibayar", "utang_lain"),
    ("2203", "Beban Akrual", "utang_lain"),
    ("2301", "PPh Pasal 21", "utang_pajak"),
    ("2302", "PPN Keluaran", "utang_pajak"),
    ("2303", "Utang Pajak", "utang_pajak"),
    ("2304", "Hutang PPh 25", "utang_pajak"),
    ("2401", "Uang Muka Pelanggan", "diterima_dimuka"),
    ("2402", "Pendapatan Diterima Di Muka", "diterima_dimuka"),
    ("2403", "Uang Muka", "diterima_dimuka"),
    ("2501", "Utang Bank BRI", "utang_lain"),
    ("2502", "Pinjaman", "utang_lain"),
    ("3101", "Modal Disetor", "modal"),
    ("3102", "Tambahan Modal Disetor (Agio Saham)", "modal"),
    ("3201", "Laba Ditahan", "laba_ditahan"),
    ("3202", "Laba Tahun Berjalan", "laba_ditahan"),
    ("3301", "Dividen", "laba_ditahan"),
    ("4101", "Penjualan", "pendapatan_usaha"),
    ("4102", "Retur Penjualan", "pendapatan_usaha"),
    ("4103", "Pendapatan Jasa", "pendapatan_usaha"),
    ("5101", "Harga Pokok Penjualan", "hpp"),
    ("5102", "Beban Pokok Pendapatan", "hpp"),
    ("6101", "Beban Gaji", "beban_usaha"),
    ("6102", "Beban Sewa Gedung", "beban_usaha"),
    ("6103", "Biaya Listrik", "beban_usaha"),
    ("6104", "Beban Penyusutan", "beban_usaha"),
    ("6105", "Beban CKPN", "beban_usaha"),
    ("7101", "Pendapatan Bunga", "pendapatan_lain"),
    ("7102", "Pendapatan Jasa Giro", "pendapatan_lain"),
    ("7103", "Laba Selisih Kurs", "pendapatan_lain"),
    ("8101", "Beban Bunga", "beban_lain"),
    ("8102", "Biaya Administrasi Bank", "beban_lain"),
    ("8103", "Rugi Selisih Kurs", "beban_lain"),
    ("9101", "Beban Pajak Penghasilan", "beban_pajak"),
    ("1000", "Cash in Bank", "kas_bank"),
    ("1200", "Accounts Receivable", "piutang_usaha"),
    ("2000", "Accounts Payable", "utang_usaha"),
    ("4000", "Sales Revenue", "pendapatan_usaha"),
    ("6000", "Salary Expense", "beban_usaha"),
]


@pytest.mark.parametrize(("account", "name", "category"), NAMES)
def test_keyword_suggestions(account, name, category):
    s = suggest_category(account, name)
    assert (s["category"], s["confidence"]) == (category, "tinggi"), s["reason"]


def test_fallbacks_are_labelled():
    assert suggest_category("1199", "Lain-lain") == {
        "category": "aset_lain",
        "confidence": "rendah",
        "reason": "hanya dari nomor akun diawali 1",
    }
    assert suggest_category("X1", "Rupa-rupa")["category"] is None
    assert suggest_category("", None)["category"] is None
    odd = suggest_category("4105", "Beban Gaji")  # name and number disagree
    assert (odd["category"], odd["confidence"]) == ("beban_usaha", "sedang")
    assert suggest_category("5102", "Uang Muka")["category"] == "hpp"  # side unknown: number


MAP = {
    "1101": "kas_bank", "1201": "piutang_usaha", "1209": "piutang_usaha",
    "1301": "persediaan", "1509": "akumulasi_penyusutan", "2101": "utang_usaha",
    "2201": "utang_lain", "2301": "utang_lain", "2401": "diterima_dimuka", "3101": "modal",
    "4101": "pendapatan_usaha", "6105": "beban_usaha", "6201": "beban_usaha",
    "6301": "beban_usaha", "6401": "beban_usaha", "6501": "beban_usaha",
}  # fmt: skip
ID = {"contra_rule_set": "id-1", "account_map": MAP}


@pytest.mark.parametrize(("dr", "cr"), list(ID_RULES))
def test_every_id_rule_flags_its_pair(dr, cr):
    amap = {"A": dr, "B": cr}
    df = journals(("J", [("A", 1, 0), ("B", 0, 1)]))
    p = {"contra_rule_set": "id-1", "account_map": amap}
    assert pairs(df, p)["A", "B"].data["reasons"] == [ID_RULES[dr, cr]]
    assert k11(df, p) == ["J"]


def test_revenue_against_expense_is_flagged_both_ways():
    p = {"contra_rule_set": "id-1", "account_map": {"4": "pendapatan_usaha", "6": "beban_usaha"}}
    there = journals(("J", [("4", 1, 0), ("6", 0, 1)]))
    back = journals(("J", [("6", 1, 0), ("4", 0, 1)]))
    assert k11(there, p) == k11(back, p) == ["J"]


def test_account_map_matches_exact_accounts_only():
    p = {"contra_rule_set": "id-1", "account_map": {"110": "kas_bank", "6": "beban_usaha"}}
    df = journals(("J", [("1101", 1, 0), ("6", 0, 1)]))
    assert k11(df, p) == []
    s = contra_accounts(df, ROLES, p)[0].data
    assert (s["unmapped_account_count"], s["account_count"]) == (1, 2)
    assert s["unmapped_value_share"] == 0.5


def test_disabled_rule_is_not_flagged():
    p = {**ID, "disabled_rules": [{"debit": "piutang_usaha", "credit": "beban_usaha",
                                    "reason": "Klien mencatat klaim asuransi begini"}]}  # fmt: skip
    assert k11(gl(), ID) == ["GJ-1010"]
    assert k11(gl(), p) == []
    s = contra_accounts(gl(), GL_ROLES, p)[0].data
    assert s["untestable"] is None and s["anomaly_count"] == 0 and s["rules_apply"]


def test_rule_set_v1_is_unchanged_and_default():
    v1 = screen_lines(gl(), GL_ROLES, {**KKP_PARAMS, **RARE, "account_categories": CATS})
    # an account map without the id-1 rule set does nothing
    same = screen_lines(
        gl(), GL_ROLES, {**KKP_PARAMS, **RARE, "account_categories": CATS, "account_map": MAP}
    )
    assert v1.equals(same)
    assert k11(gl(), {"account_categories": CATS}) == ["GJ-1010"]


def test_id_rules_without_map_are_untestable():
    s = contra_accounts(gl(), GL_ROLES, {"contra_rule_set": "id-1"})[0].data
    assert not s["rules_used"]
    s = contra_accounts(gl(), GL_ROLES, {**RARE, "contra_rule_set": "id-1"})[0].data
    assert (
        s["untestable"] == "riwayat jurnal per akun terlalu sedikit dan pemetaan akun belum diisi"
    )


def test_rare_check_still_works_with_id_rules():
    df = journals(*routine(100), ("X", [("1201", 10, 0), ("6105", 0, 10)]))
    assert k11(df, {**RARE, "contra_rule_set": "id-1"}) == ["X"]


@pytest.mark.parametrize(
    "bad",
    [
        {"contra_rule_set": "id-2"},
        {"account_map": {"1101": "kas"}},
        {"account_map": {"": "kas_bank"}},
        {"account_map": []},
        {"disabled_rules": [{"debit": "kas_bank", "credit": "modal", "reason": "x"}]},
        {"disabled_rules": [{"debit": "kas_bank", "credit": "beban_usaha", "reason": " "}]},
        {"disabled_rules": "kas_bank"},
    ],
)
def test_check_params_rejects_bad_id_params(bad):
    with pytest.raises(ValueError):
        check_params(bad)
    check_params({**ID, "disabled_rules": [{"debit": "kas_bank", "credit": "hpp", "reason": "x"}]})


def test_categories_have_labels_and_groups():
    assert all(len(v) == 2 and all(v) for v in ID_CATEGORIES.values())
    assert {c for pair in ID_RULES for c in pair} <= set(ID_CATEGORIES)
    assert pl.Series(list(ID_CATEGORIES)).n_unique() == len(ID_CATEGORIES)
