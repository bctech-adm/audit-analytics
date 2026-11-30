"""Suggest a mapping from raw client columns to canonical template fields.

SUGGESTS ONLY — never transforms. See docs/MAPPING.md.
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
    source_column: str
    target_field: str | None
    confidence: float  # 0..1


def suggest(headers: list[str], sample_rows: list[dict], fields: list[str]) -> list[Suggestion]:
    """Return a suggested mapping for each source column.

    Strategy (see docs/MAPPING.md):
      1. normalize header, fuzzy-match against field keys + SYNONYMS (rapidfuzz).
      2. use sample_rows to infer type and break ties (dates, ID-format numbers).
    Output is advisory; the client confirms before any transform.

    TODO: implement fuzzy + type inference. Keep it deterministic.
    """
    raise NotImplementedError("mapping suggestion — see docs/MAPPING.md")
