"""Contra-account pairs of journals, shared by je_risk_screening (K11) and contra_accounts.

A pair is (debit account, credit account) within one journal; direction matters. When both sides
have several accounts the real counterpart is unknown: every combination is kept and marked
``certain = False``. Pure and deterministic.
"""

from __future__ import annotations

import polars as pl

from audit_engine.tests._util import with_ref

# Rule set "v1": prefix categories (account_categories). Kept unchanged so that runs recorded
# with it re-export with the same flags.
CATEGORIES = [
    "kas",
    "piutang",
    "persediaan",
    "aset_tetap",
    "utang_usaha",
    "ekuitas",
    "pendapatan",
    "beban",
]

# (debit category, credit category) -> why it is unusual
RULES = {
    ("kas", "beban"): "Penerimaan dikreditkan ke beban",
    ("piutang", "beban"): "Beban dikurangi lewat piutang",
    ("aset_tetap", "beban"): "Kapitalisasi beban",
    ("pendapatan", "kas"): "Pengeluaran kas lewat pendapatan",
    ("utang_usaha", "pendapatan"): "Utang dihapus ke pendapatan",
    ("persediaan", "pendapatan"): "Pendapatan tanpa kas/piutang",
    ("aset_tetap", "pendapatan"): "Pendapatan tanpa kas/piutang",
    ("beban", "pendapatan"): "Gross-up pendapatan",
    ("beban", "ekuitas"): "Beban langsung ke ekuitas",
    ("ekuitas", "pendapatan"): "Setoran/ekuitas diakui pendapatan",
}

# Rule set "id-1": categories of a typical Indonesian chart of accounts, assigned per account
# (account_map, confirmed by the auditor) -> (label, group)
ID_CATEGORIES: dict[str, tuple[str, str]] = {
    "kas_bank": ("Kas & bank", "Aset"),
    "piutang_usaha": ("Piutang usaha", "Aset"),
    "piutang_lain": ("Piutang lain", "Aset"),
    "persediaan": ("Persediaan", "Aset"),
    "dibayar_dimuka": ("Uang muka & dibayar di muka", "Aset"),
    "aset_tetap": ("Aset tetap", "Aset"),
    "akumulasi_penyusutan": ("Akumulasi penyusutan", "Aset"),
    "aset_lain": ("Aset lain", "Aset"),
    "utang_usaha": ("Utang usaha", "Kewajiban"),
    "utang_pajak": ("Utang pajak", "Kewajiban"),
    "diterima_dimuka": ("Pendapatan diterima di muka / uang muka pelanggan", "Kewajiban"),
    "utang_lain": ("Utang lain (akrual, bank, pinjaman)", "Kewajiban"),
    "modal": ("Modal", "Ekuitas"),
    "laba_ditahan": ("Laba ditahan", "Ekuitas"),
    "pendapatan_usaha": ("Pendapatan usaha", "Laba rugi"),
    "hpp": ("Harga pokok penjualan", "Laba rugi"),
    "beban_usaha": ("Beban usaha", "Laba rugi"),
    "pendapatan_lain": ("Pendapatan lain", "Laba rugi"),
    "beban_lain": ("Beban lain", "Laba rugi"),
    "beban_pajak": ("Beban pajak penghasilan", "Laba rugi"),
}

# Frozen: runs pin only the set name. Any change to ID_CATEGORIES/ID_RULES is a new set (id-2),
# otherwise re-running a stored run would flag differently.
ID_RULES: dict[tuple[str, str], str] = {
    ("pendapatan_usaha", "beban_usaha"): "Pendapatan dan beban saling hapus",
    ("pendapatan_usaha", "hpp"): "Pendapatan dan beban saling hapus",
    ("beban_usaha", "pendapatan_usaha"): "Gross-up pendapatan",
    ("hpp", "pendapatan_usaha"): "Gross-up pendapatan",
    ("kas_bank", "beban_usaha"): "Penerimaan kas dikreditkan ke beban",
    ("kas_bank", "hpp"): "Penerimaan kas dikreditkan ke beban",
    ("pendapatan_usaha", "kas_bank"): "Pengeluaran kas lewat pendapatan",
    ("piutang_usaha", "beban_usaha"): "Piutang dicatat lawan beban",
    ("aset_tetap", "beban_usaha"): "Kapitalisasi beban",
    ("akumulasi_penyusutan", "beban_usaha"): "Pembalikan penyusutan",
    ("persediaan", "pendapatan_usaha"): "Pendapatan tanpa kas/piutang",
    ("aset_tetap", "pendapatan_usaha"): "Pendapatan tanpa kas/piutang",
    ("akumulasi_penyusutan", "pendapatan_usaha"): "Pendapatan tanpa kas/piutang",
    ("utang_usaha", "pendapatan_usaha"): "Utang dihapus ke pendapatan",
    ("utang_pajak", "pendapatan_usaha"): "Utang dihapus ke pendapatan",
    ("modal", "pendapatan_usaha"): "Setoran modal diakui pendapatan",
    ("beban_usaha", "modal"): "Beban langsung ke ekuitas",
    ("beban_usaha", "laba_ditahan"): "Beban langsung ke ekuitas",
    ("hpp", "modal"): "Beban langsung ke ekuitas",
    ("hpp", "laba_ditahan"): "Beban langsung ke ekuitas",
}
RULE_SETS = ("v1", "id-1")

DEFAULTS: dict = {
    "contra_max_journals": None,  # rare = at most this many journals; None/0 = rarity off
    "contra_max_share": 0.05,  # ... and at most this share of the journals of BOTH accounts
    "contra_rule_set": "v1",  # v1 for runs recorded before id-1 existed
    "account_categories": {},  # v1: {"kas": ["1101"], ...}; longest prefix wins; {} = rules off
    "account_map": {},  # id-1: {"1101": "kas_bank", ...}, exact account; {} = rules off
    "disabled_rules": [],  # id-1: [{"debit": cat, "credit": cat, "reason": "..."}]
}


def check_params(p: dict) -> None:
    """Raise ValueError on contra params of the wrong shape (missing keys are fine)."""
    cats = p.get("account_categories", {})
    if not isinstance(cats, dict) or set(cats) - set(CATEGORIES):
        raise ValueError(f"account_categories: keys must be among {CATEGORIES}")
    for cat, prefixes in cats.items():
        if not isinstance(prefixes, list) or not all(isinstance(x, str) and x for x in prefixes):
            raise ValueError(f"account_categories.{cat} must be a list of account prefixes")
    rule_set = p.get("contra_rule_set", "v1")
    if rule_set not in RULE_SETS:
        raise ValueError(f"contra_rule_set must be one of {list(RULE_SETS)}")
    amap = p.get("account_map", {})
    if not isinstance(amap, dict) or not all(
        isinstance(a, str) and a and c in ID_CATEGORIES for a, c in amap.items()
    ):
        raise ValueError(f"account_map: account -> one of {list(ID_CATEGORIES)}")
    off = p.get("disabled_rules", [])
    if not isinstance(off, list) or not all(
        isinstance(r, dict)
        and (r.get("debit"), r.get("credit")) in ID_RULES
        and isinstance(r.get("reason"), str)
        and r["reason"].strip()
        for r in off
    ):
        raise ValueError(
            "disabled_rules: [{debit, credit, reason}] of standard rules, reason required"
        )
    share = p.get("contra_max_share", DEFAULTS["contra_max_share"])
    if isinstance(share, bool) or not isinstance(share, int | float) or not 0 < share <= 1:
        raise ValueError("contra_max_share must be a number > 0 and <= 1")
    n = p.get("contra_max_journals")
    if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 0):
        raise ValueError("contra_max_journals must be a whole number >= 0 or null")


def rules_on(p: dict) -> bool:
    """The rule check has something to work with (categories assigned)."""
    if p["contra_rule_set"] == "id-1":
        return bool(p["account_map"])
    return bool(p["account_categories"])


def active_rules(p: dict) -> dict[tuple[str, str], str]:
    if p["contra_rule_set"] != "id-1":
        return RULES
    off = {(r["debit"], r["credit"]) for r in p["disabled_rules"]}
    return {k: v for k, v in ID_RULES.items() if k not in off}


def categorize(account: str, p: dict) -> str | None:
    if p["contra_rule_set"] == "id-1":
        return p["account_map"].get(account)
    return category_of(account, p["account_categories"])


def category_of(account: str, categories: dict[str, list[str]]) -> str | None:
    """Category with the longest matching prefix (ties: first in CATEGORIES)."""
    hits = [
        (len(str(prefix)), cat)
        for cat in CATEGORIES
        for prefix in categories.get(cat, [])
        if str(prefix) and account.startswith(str(prefix))
    ]
    return max(hits, key=lambda h: h[0])[1] if hits else None


def journal_pairs(df: pl.DataFrame, roles: dict) -> pl.DataFrame:
    """One row per journal x debit account x credit account: ``journal, dr_acct, cr_acct,
    amount, certain, dr_refs, refs`` (refs = rows of both accounts). ``amount`` is allocated
    proportionally: dr * cr / max(total dr, total cr)."""
    jid, acct = roles["id"], roles["account"]
    work = with_ref(df)

    def side(role: str, name: str) -> pl.DataFrame:
        return (
            work.filter(pl.col(roles[role]) > 0)
            .group_by(
                pl.col(jid).alias("journal"),
                pl.col(acct).cast(pl.Utf8).alias(f"{name}_acct"),
                maintain_order=True,
            )
            .agg(pl.col(roles[role]).sum().alias(name), pl.col("__ref").alias(f"{name}_refs"))
            .with_columns(
                pl.col(name).sum().over("journal").alias(f"{name}_total"),
                pl.len().over("journal").alias(f"{name}_n"),
            )
        )

    return (
        side("debit", "dr")
        .join(side("credit", "cr"), on="journal")
        .select(
            "journal",
            "dr_acct",
            "cr_acct",
            (pl.col("dr") * pl.col("cr") / pl.max_horizontal("dr_total", "cr_total")).alias(
                "amount"
            ),
            ((pl.col("dr_n") == 1) | (pl.col("cr_n") == 1)).alias("certain"),
            "dr_refs",
            pl.concat_list("dr_refs", "cr_refs").alias("refs"),
        )
    )


def pair_stats(pairs: pl.DataFrame, df: pl.DataFrame, roles: dict, p: dict) -> pl.DataFrame:
    """One row per (dr_acct, cr_acct): ``journals, uncertain, amount, dr_journals, cr_journals,
    judgeable, rare, rule, anomaly``. dr_/cr_journals = journals of that account, either side.

    An account with fewer than 1/contra_max_share journals has too little history: a single
    occurrence already exceeds the share, so its pairs are not ``judgeable``.
    """
    max_n = int(p["contra_max_journals"] or 0)
    totals = (
        df.filter((pl.col(roles["debit"]) > 0) | (pl.col(roles["credit"]) > 0))
        .group_by(pl.col(roles["account"]).cast(pl.Utf8).alias("a"))
        .agg(pl.col(roles["id"]).n_unique().alias("n"))
    )
    cats = {a: categorize(a, p) for a in totals["a"].drop_nulls()}
    rules = active_rules(p)
    # share * journals can land just below the exact product in floating point
    limit = pl.min_horizontal("dr_journals", "cr_journals") * float(p["contra_max_share"]) + 1e-9
    stats = (
        pairs.group_by("dr_acct", "cr_acct")
        .agg(
            pl.len().alias("journals"),
            (~pl.col("certain")).sum().alias("uncertain"),
            pl.col("amount").sort().sum().alias("amount"),  # sorted: same float sum every run
        )
        .join(totals.rename({"a": "dr_acct", "n": "dr_journals"}), on="dr_acct")
        .join(totals.rename({"a": "cr_acct", "n": "cr_journals"}), on="cr_acct")
        .with_columns((limit >= 1).alias("judgeable"))
        .with_columns(
            (
                pl.col("judgeable") & (pl.col("journals") <= max_n) & (pl.col("journals") <= limit)
            ).alias("rare")
        )
        .sort("dr_acct", "cr_acct")
    )
    rule = [
        rules.get((cats[d], cats[c])) for d, c in stats.select("dr_acct", "cr_acct").iter_rows()
    ]
    return stats.with_columns(pl.Series("rule", rule, dtype=pl.Utf8)).with_columns(
        (pl.col("rare") | pl.col("rule").is_not_null()).alias("anomaly")
    )


def untestable_reason(stats: pl.DataFrame, p: dict) -> str | None:
    """Set when checks are switched on but none of them can say anything about this GL."""
    rarity, cats = bool(p["contra_max_journals"]), rules_on(p)
    if not (rarity or cats) or (rarity and stats["judgeable"].any()) or rules_apply(stats, p):
        return None
    reasons = ["riwayat jurnal per akun terlalu sedikit"] if rarity else []
    if p["contra_rule_set"] == "id-1":
        reasons.append(
            "pemetaan akun tidak mencakup pasangan aturan mana pun"
            if cats
            else "pemetaan akun belum diisi"
        )
    else:
        reasons.append(
            "kategori akun tidak cocok dengan akun di GL" if cats else "kategori akun belum diisi"
        )
    return " dan ".join(reasons)


def rules_apply(stats: pl.DataFrame, p: dict) -> bool:
    """The GL has accounts in both categories of at least one rule."""
    accounts = {*stats["dr_acct"], *stats["cr_acct"]}
    found = {categorize(a, p) for a in accounts}
    return any(d in found and c in found for d, c in active_rules(p))


def k11_refs(pairs: pl.DataFrame, stats: pl.DataFrame) -> pl.Series:
    """Debit-side row refs of anomalous pairs. A rule counts only where the pair is
    certain: a combined sales entry (Dr AR, Dr COGS / Cr sales, Cr inventory) would otherwise
    always read as Dr COGS / Cr sales."""
    return (
        pairs.join(stats.select("dr_acct", "cr_acct", "rare", "rule"), on=["dr_acct", "cr_acct"])
        .filter(pl.col("rare") | (pl.col("rule").is_not_null() & pl.col("certain")))
        .get_column("dr_refs")
        .explode()
        .unique()
    )
