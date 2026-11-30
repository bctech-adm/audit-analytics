"""Generate deterministic sample bank-statement data with planted anomalies.

Usage: uv run --no-project --python 3.12 scripts/gen_sample_data.py [out_dir]

Outputs (default scripts/fixtures/sample/):
  mutasi_rekening_2026.csv      clean-ish year of transactions + planted anomalies (ingests OK)
  mutasi_rekening_invalid.csv   small file with validation errors (should be rejected/flagged)
  kunci_jawaban.csv             answer key: which rows were planted for which test
Same seed -> same bytes, so file SHA-256 is stable across runs.
"""

import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

SEED = 2026
OPENING_BALANCE = 25_000_000_000.00
PARTIES = [
    ("PT MAJU JAYA", "DB"),
    ("PT LANCAR ABADI", "DB"),
    ("CV SUMBER REJEKI", "DB"),
    ("TOKO BERKAH", "DB"),
    ("PLN", "DB"),
    ("PDAM", "DB"),
    ("TELKOM INDONESIA", "DB"),
    ("PT SINAR MAS RETAIL", "CR"),
    ("PT GLOBAL NUSANTARA", "CR"),
    ("CV KARYA MANDIRI", "CR"),
    ("PT CAHAYA TIMUR", "CR"),
    ("KOPERASI SEJAHTERA", "CR"),
]
# Fuzzy-duplicate vendor names (same vendor, typed differently)
FUZZY_NAMES = ["PT. MAJU JAYA", "PT MAJU JAYAA", "PT MAJU JAIA"]
GAP_START, GAP_END = date(2026, 8, 3), date(2026, 8, 14)  # no activity -> gaps_dates


def fmt_id(x: float) -> str:
    """1234567.8 -> '1.234.567,80' (Indonesian format, like the existing fixture)."""
    s = f"{x:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "scripts/fixtures/sample")
    out.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(SEED)

    txs: list[dict] = []  # before balance calc
    key: list[tuple[str, str, str]] = []  # (doc_no, test, note)
    d = date(2026, 1, 2)
    while d <= date(2026, 12, 31):
        if not (GAP_START <= d <= GAP_END):  # e-banking runs on weekends too
            for _ in range(rnd.randint(3, 8) if d.weekday() < 5 else rnd.randint(1, 2)):
                party, kind = rnd.choice(PARTIES)
                if kind == "CR":
                    amt = round(rnd.lognormvariate(15.5, 1.2), 2)  # Benford-like spread
                    direction = "K"
                else:
                    amt = round(rnd.lognormvariate(14.5, 1.4), 2)
                    direction = "D"
                txs.append({"date": d, "party": party, "dir": direction, "amt": amt})
        d += timedelta(days=1)

    # --- planted anomalies (by position, before numbering) ---
    n = len(txs)
    # outliers: a few huge debits
    for i, amt in [
        (n // 5, 4_850_000_000.0),
        (n // 2, 3_975_250_000.0),
        (4 * n // 5, 5_120_000_000.0),
    ]:
        txs[i].update(
            dir="D", amt=amt, party="PT LANCAR ABADI", tag=("outliers", "nominal sangat besar")
        )
    # fuzzy vendor names
    for j, name in enumerate(FUZZY_NAMES):
        i = n // 4 + j * 97
        txs[i].update(party=name, dir="D", tag=("fuzzy_duplicates", f"varian nama '{name}'"))
    # round-amount debits just under a 60M approval limit (Benford spike on digit 5)
    for j in range(150):
        i = 10 + j * (n // 155)
        amt = rnd.choice([50_000_000.0, 52_500_000.0, 55_000_000.0, 57_500_000.0, 59_000_000.0])
        txs[i].update(
            dir="D",
            amt=amt,
            party="CV SUMBER REJEKI",
            tag=("benford", "nominal bulat 5x juta (di bawah limit 60 jt)"),
        )

    # --- numbering, gaps, duplicates ---
    rows: list[dict] = []
    ref = 1000
    skip_after = {n // 3: 1, 2 * n // 3: 3}  # gaps in doc_no
    dup_at = {n // 6, n // 2 + 7, 5 * n // 6}  # exact duplicate rows
    for i, t in enumerate(txs):
        ref += 1
        row = {**t, "ref": f"TRX-{ref:06d}"}
        rows.append(row)
        if "tag" in t:
            key.append((row["ref"], *t["tag"]))
        if i in dup_at:
            rows.append({**row, "tag": None})
            key.append((row["ref"], "duplicates", "baris dobel (ref & nominal sama)"))
        if i in skip_after:
            first_missing = ref + 1
            ref += skip_after[i]
            key.append(
                (f"TRX-{first_missing:06d}..TRX-{ref:06d}", "gaps", "nomor referensi hilang")
            )
    key.append((f"{GAP_START}..{GAP_END}", "gaps_dates", "tidak ada transaksi 12 hari"))

    # --- balances + one continuity break ---
    bal = OPENING_BALANCE
    break_at = len(rows) // 2 + 50
    for i, r in enumerate(rows):
        bal += r["amt"] if r["dir"] == "K" else -r["amt"]
        if bal < 0:  # keep the account positive with an incoming top-up
            r.update(dir="K")
            bal += 2 * r["amt"]
        r["bal"] = bal + (1_000_000.0 if i == break_at else 0.0)
        if i == break_at:
            key.append((r["ref"], "balance_continuity", "saldo selisih +1.000.000 (validasi)"))

    header = ["Tanggal", "No. Ref", "Keterangan", "Pihak", "Debit", "Kredit", "Saldo"]
    with open(out / "mutasi_rekening_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        for r in rows:
            db = r["dir"] == "D"
            w.writerow(
                [
                    r["date"].strftime("%d/%m/%Y"),
                    r["ref"],
                    f"TRSF E-BANKING {'DB' if db else 'CR'} {r['party']}",
                    r["party"],
                    fmt_id(r["amt"]) if db else "",
                    "" if db else fmt_id(r["amt"]),
                    fmt_id(r["bal"]),
                ]
            )

    invalid = [
        [
            "02/01/2026",
            "TRX-900001",
            "TRSF E-BANKING DB PLN",
            "PLN",
            "1.250.000,00",
            "",
            "98.750.000,00",
        ],
        [
            "31/02/2026",
            "TRX-900002",
            "TANGGAL TIDAK VALID",
            "PLN",
            "500.000,00",
            "",
            "98.250.000,00",
        ],
        ["03/01/2026", "", "NO REF KOSONG", "PDAM", "250.000,00", "", "98.000.000,00"],
        ["03/01/2026", "TRX-900004", "NOMINAL BUKAN ANGKA", "PDAM", "abc", "", "98.000.000,00"],
        [
            "04/01/2026",
            "TRX-900005",
            "NOMINAL NEGATIF",
            "TOKO BERKAH",
            "-75.000,00",
            "",
            "98.075.000,00",
        ],
        ["04/01/2026", "TRX-900006", "", "TOKO BERKAH", "", "1.000.000,00", "99.075.000,00"],
    ]
    with open(out / "mutasi_rekening_invalid.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        w.writerows(invalid)

    with open(out / "kunci_jawaban.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref_or_range", "expected_test", "note"])
        w.writerows(key)

    print(f"{len(rows)} rows -> {out}/mutasi_rekening_2026.csv; {len(key)} planted anomalies")


if __name__ == "__main__":
    main()
