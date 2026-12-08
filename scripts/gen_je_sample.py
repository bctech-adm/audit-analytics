"""Generate journal-entry testing fixtures (GL + TB). Deterministic: same bytes every run.

Usage: uv run --no-project --python 3.12 scripts/gen_je_sample.py [out_dir]

Outputs (default scripts/fixtures/je/):
  gl_maju_bersama.csv   GL of the fictitious PT Maju Bersama, identical to the Data_GL sheet of
                        docs/sample data/Contoh Isian KKP Uji Jurnal (13 journals, 26 lines)
  tb_maju_bersama.csv   matching trial balance (opening + closing per account, Dr +, Cr -)
  gl_large.csv          ~50k-line generated GL (balanced journals) for performance checks
  tb_large.csv          its trial balance (closing = opening + GL movements)
Expected KKP numbers for the Maju Bersama set (screening with the sample engagement params):
  13 journals, Dr = Cr = 5,998,042,000, 7 journals hit >=1 criterion, 6 hit >=2.
"""

import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

GL_HEADER = [
    "No Jurnal",
    "Tgl Transaksi",
    "Tgl Posting",
    "No Akun",
    "Nama Akun",
    "Debit",
    "Kredit",
    "Keterangan",
    "User Pembuat",
    "User Penyetuju",
    "Sumber (Manual/Otomatis)",
]
TB_HEADER = ["No Akun", "Nama Akun", "Saldo Awal", "Saldo Akhir"]

ACCOUNTS = {
    "1101": "Kas dan Setara Kas",
    "1201": "Piutang Usaha",
    "1209": "Cadangan Kerugian Penurunan Nilai Piutang",
    "1301": "Persediaan",
    "1509": "Akumulasi Penyusutan",
    "2101": "Utang Usaha",
    "2201": "Utang Gaji",
    "2301": "Provisi Klaim Pelanggan",
    "2401": "Uang Muka Pelanggan",
    "3101": "Ekuitas",
    "4101": "Penjualan",
    "6105": "Beban Jasa Konsultan",
    "6201": "Beban Gaji",
    "6301": "Beban Penyusutan",
    "6401": "Beban CKPN",
    "6501": "Beban Lain-lain",
}

# (journal, trx date, posting date, [(account, debit, credit)], description, maker, approver, src)
MAJU_JOURNALS = [
    ("JV-0001", "2026-01-15", "2026-01-15", [("1101", 250000000, 0), ("1201", 0, 250000000)],
     "Pelunasan piutang PT Abadi", "ar01", "fin01", "Otomatis"),
    ("SJ-0102", "2026-03-10", "2026-03-10", [("1201", 385450000, 0), ("4101", 0, 385450000)],
     "Penjualan INV-0310 PT Karya Teknik", "sales01", "sales02", "Otomatis"),
    ("PJ-0215", "2026-05-20", "2026-05-20", [("1301", 412780000, 0), ("2101", 0, 412780000)],
     "Pembelian bahan baku PO-0520", "pur01", "pur02", "Otomatis"),
    ("GJ-0301", "2026-06-13", "2026-06-13", [("6105", 45000000, 0), ("1101", 0, 45000000)],
     "", "acc02", "acc03", "Manual"),
    ("GJ-0388", "2026-08-31", "2026-08-31", [("6201", 1234567000, 0), ("2201", 0, 1234567000)],
     "Akrual gaji Agustus 2026", "payroll", "hr01", "Otomatis"),
    ("GJ-0455", "2026-09-30", "2026-09-30", [("6301", 87345000, 0), ("1509", 0, 87345000)],
     "Penyusutan aset tetap September", "system", "", "Otomatis"),
    ("GJ-0512", "2026-11-28", "2026-11-28", [("6401", 300000000, 0), ("1209", 0, 300000000)],
     "Penambahan CKPN piutang", "acc01", "acc01", "Manual"),
    ("SJ-0975", "2026-12-20", "2026-12-21", [("1201", 512300000, 0), ("4101", 0, 512300000)],
     "Penjualan INV-1220 PT Baja Prima", "sales01", "sales02", "Otomatis"),
    ("SJ-0988", "2026-12-29", "2026-12-29", [("1201", 1750000000, 0), ("4101", 0, 1750000000)],
     "Penjualan proyek PT Sentosa", "dir01", "dir01", "Manual"),
    ("GJ-0990", "2026-12-31", "2026-12-31", [("2401", 600000000, 0), ("4101", 0, 600000000)],
     "Reklas uang muka ke pendapatan — proyek PT Cakra", "acc01", "fc01", "Manual"),
    ("GJ-0991", "2026-12-31", "2026-12-31", [("2101", 95600000, 0), ("1101", 0, 95600000)],
     "Pembayaran supplier PT Logam Jaya", "fin01", "fin02", "Manual"),
    ("GJ-1002", "2026-12-31", "2027-01-05", [("6501", 125000000, 0), ("2301", 0, 125000000)],
     "Provisi klaim pelanggan PT Karya Teknik", "acc01", "fc01", "Manual"),
    ("GJ-1010", "2026-12-31", "2027-01-09", [("1201", 200000000, 0), ("6105", 0, 200000000)],
     "Koreksi", "itadmin", "itadmin", "Manual"),
]

MAJU_OPENING = {
    "1101": 1500000000, "1201": 2100000000, "1209": -150000000, "1301": 900000000,
    "1509": -1200000000, "2101": -650000000, "2201": 0, "2301": 0, "2401": -800000000,
    "3101": -1700000000, "4101": 0, "6105": 0, "6201": 0, "6301": 0, "6401": 0, "6501": 0,
}  # fmt: skip


def _gl_rows(journals) -> list[list]:
    rows = []
    for jno, trx, post, lines, desc, maker, approver, src in journals:
        for acct, dr, cr in lines:
            rows.append([jno, trx, post, acct, ACCOUNTS[acct], dr, cr, desc, maker, approver, src])
    return rows


def _tb_rows(gl_rows: list[list], opening: dict[str, int]) -> list[list]:
    move: dict[str, int] = dict.fromkeys(opening, 0)
    for r in gl_rows:
        move[r[3]] += r[5] - r[6]
    return [[a, ACCOUNTS[a], opening[a], opening[a] + move[a]] for a in sorted(opening)]


def _write(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _large(rng: random.Random, n_journals: int = 25000) -> list[tuple]:
    """Balanced 2-line journals over FY2026 with a few planted anomalies."""
    pairs = [
        ("1201", "4101", "SJ", "Penjualan", "sales01", "sales02", "Otomatis"),
        ("1101", "1201", "RV", "Pelunasan piutang", "ar01", "fin01", "Otomatis"),
        ("1301", "2101", "PJ", "Pembelian bahan baku", "pur01", "pur02", "Otomatis"),
        ("2101", "1101", "PV", "Pembayaran supplier", "fin01", "fin02", "Otomatis"),
        ("6201", "2201", "GJ", "Akrual gaji", "payroll", "hr01", "Otomatis"),
        ("6501", "1101", "GJ", "Biaya operasional", "acc02", "acc03", "Manual"),
    ]
    start = date(2026, 1, 1)
    journals = []
    for i in range(n_journals):
        dr, cr, prefix, desc, maker, approver, src = rng.choice(pairs)
        d = start + timedelta(days=rng.randrange(365))
        while d.weekday() >= 5:  # business days only, so weekend postings are anomalies
            d -= timedelta(days=1)
        amount = rng.randrange(1_000_000, 250_000_000, 1_000) + rng.randrange(1, 999) * 7
        iso = d.isoformat()
        journals.append(
            (f"{prefix}-{i + 1:06d}", iso, iso, [(dr, amount, 0), (cr, 0, amount)],
             f"{desc} {i + 1}", maker, approver, src)
        )  # fmt: skip
    # planted: self-approved manual revenue after year end, by an unusual user, round amount
    journals.append(
        ("GJ-900001", "2026-12-31", "2027-01-09", [("1201", 500000000, 0), ("4101", 0, 500000000)],
         "Koreksi", "itadmin", "itadmin", "Manual")
    )  # fmt: skip
    # planted: unbalanced journal
    journals.append(
        ("GJ-900002", "2026-12-30", "2026-12-30", [("6501", 10000000, 0), ("1101", 0, 9000000)],
         "Biaya lain", "acc01", "fc01", "Manual")
    )  # fmt: skip
    return journals


def main(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    gl = _gl_rows(MAJU_JOURNALS)
    _write(out_dir / "gl_maju_bersama.csv", GL_HEADER, gl)
    _write(out_dir / "tb_maju_bersama.csv", TB_HEADER, _tb_rows(gl, MAJU_OPENING))

    rng = random.Random(2026)
    big = _gl_rows(_large(rng))
    opening = {a: rng.randrange(-5, 5) * 1_000_000_000 for a in ACCOUNTS}
    opening["3101"] -= sum(opening.values())  # opening TB balances to zero
    _write(out_dir / "gl_large.csv", GL_HEADER, big)
    _write(out_dir / "tb_large.csv", TB_HEADER, _tb_rows(big, opening))
    print(f"wrote {len(gl)} + {len(big)} GL lines to {out_dir}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "fixtures" / "je")
