"""Suggest a mapping from raw client columns to canonical template fields.

SUGGESTS ONLY — never transforms. See docs/MAPPING.md.

Frozen contract (docs/API.md "Engine interfaces"):
    suggest(headers, sample_rows, fields) -> list[Suggestion]
A Suggestion converts 1:1 into a mapping rule
    {"source_column", "target_field", "transform"}
once a human confirms it.
"""

from __future__ import annotations

from dataclasses import dataclass

# Extend per domain; keys are canonical field keys, values are known aliases.
SYNONYMS: dict[str, list[str]] = {
    "transaction_date": ["tanggal", "tgl", "date", "trx date", "posting date"],
    "amount": ["nominal", "jumlah", "amount", "value"],
    "debit": ["debit", "debet", "dr"],
    "credit": ["credit", "kredit", "cr"],
    "description": ["keterangan", "uraian", "description", "memo", "narasi"],
    "doc_no": ["no bukti", "no faktur", "ref", "reference", "doc no", "no"],
}


@dataclass
class Suggestion:
    source_column: str | None  # None for derived targets (e.g. amount from Debit/Kredit)
    target_field: str | None  # None = no confident match for this source column
    confidence: float  # 0..1
    transform: dict | None = None  # suggested declarative transform (see transformer.py)


def suggest(headers: list[str], sample_rows: list[dict], fields: list[dict]) -> list[Suggestion]:
    """Return a suggested mapping.

    Args:
        headers: source column names, in file order.
        sample_rows: first N rows as {header: str|None}.
        fields: template fields [{key, label, data_type, required, rules, ...}].

    Strategy (see docs/MAPPING.md):
      1. normalize header, fuzzy-match against field key + label + SYNONYMS (rapidfuzz).
      2. use sample_rows to infer type/format and propose a transform
         (e.g. {"kind":"number","decimal":",","thousands":"."}, {"kind":"date","format":...}).
      3. at most one suggestion per target_field; unmatched source columns get target None.
    Output is advisory; the client confirms before any transform. Deterministic.
    """
    raise NotImplementedError("mapping suggestion — see docs/MAPPING.md")
