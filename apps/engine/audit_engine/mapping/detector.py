"""Suggest a mapping from raw client columns to canonical template fields.

SUGGESTS ONLY — never transforms. See docs/MAPPING.md.

Frozen contract (docs/API.md "Engine interfaces"):
    suggest(headers, sample_rows, fields) -> list[Suggestion]
A Suggestion converts 1:1 into a mapping rule
    {"source_column", "target_field", "transform"}
once a human confirms it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from rapidfuzz import fuzz

from audit_engine.mapping.transformer import ISO_DATE

# Extend per domain; keys are canonical field keys, values are known aliases.
SYNONYMS: dict[str, list[str]] = {
    "transaction_date": [
        "tanggal",
        "tgl",
        "date",
        "trx date",
        "posting date",
        "tgl transaksi",
        "tanggal transaksi",
        "transaction date",
        "tgl posting",
        "tanggal posting",
        "value date",
    ],
    "amount": ["nominal", "jumlah", "amount", "value", "nilai", "nominal transaksi"],
    "debit": ["debit", "debet", "dr", "db", "mutasi debit", "debit amount"],
    "credit": ["credit", "kredit", "cr", "kr", "mutasi kredit", "credit amount"],
    "description": [
        "keterangan",
        "uraian",
        "description",
        "memo",
        "narasi",
        "remark",
        "remarks",
        "berita",
        "deskripsi",
        "detail transaksi",
        "narrative",
    ],
    "doc_no": [
        "no bukti",
        "no faktur",
        "ref",
        "reference",
        "doc no",
        "no",
        "no ref",
        "no referensi",
        "nomor referensi",
        "nomor ref",
        "referensi",
        "ref no",
        "reference no",
        "no transaksi",
        "no trx",
        "trx id",
        "nomor bukti",
    ],
    "counterparty": [
        "pihak",
        "pihak lawan",
        "lawan",
        "counterparty",
        "beneficiary",
        "penerima",
        "nama pihak",
        "rekanan",
        "nama lawan transaksi",
        "party",
    ],
    "direction": [
        "jenis",
        "db/cr",
        "dc",
        "d/k",
        "dk",
        "tipe",
        "type",
        "jenis transaksi",
        "debit/credit",
        "debit/kredit",
        "db cr",
        "cr/db",
        "mutasi",
    ],
    "balance": ["saldo", "balance", "saldo akhir", "running balance", "saldo berjalan"],
    "journal_no": [
        "no jurnal",
        "nomor jurnal",
        "no journal",
        "journal no",
        "journal number",
        "no voucher",
        "nomor voucher",
        "voucher no",
        "no bukti",
        "nomor bukti",
        "document number",
    ],
    "posting_date": ["tgl posting", "tanggal posting", "posting date"],
    "account_no": [
        "no akun",
        "nomor akun",
        "kode akun",
        "no perkiraan",
        "kode perkiraan",
        "account no",
        "account number",
        "account code",
        "coa",
    ],
    "account_name": [
        "nama akun",
        "perkiraan",
        "nama perkiraan",
        "akun",
        "account name",
        "account description",
    ],
    "opening_balance": ["saldo awal", "opening balance", "beginning balance"],
    "closing_balance": ["saldo akhir", "closing balance", "ending balance"],
    "created_by": ["dibuat oleh", "created by", "pembuat", "user id"],
    "approved_by": ["disetujui oleh", "approved by", "penyetuju"],
}


@dataclass
class Suggestion:
    source_column: str | None  # None for derived targets (e.g. amount from Debit/Kredit)
    target_field: str | None  # None = no confident match for this source column
    confidence: float  # 0..1
    transform: dict | None = None  # suggested declarative transform (see transformer.py)


_NUMBER_TYPES = {"number", "currency"}
_DATE_TYPES = {"date"}
_THRESHOLD = 0.75
_DATE_FORMATS = [
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%Y/%m/%d",
    "%d %b %Y",
    "%d %B %Y",
    "%d-%b-%Y",
    "%m/%d/%Y",  # last: ambiguous with %d/%m/%Y, ID locale preferred
]
_DEBIT_WORDS = {"D", "DB", "DR", "DEBIT", "DEBET", "KELUAR"}
_CREDIT_WORDS = {"K", "KR", "C", "CR", "CREDIT", "KREDIT", "MASUK"}


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def field_score(header: str, field: dict, extra: list[str]) -> float:
    """Confidence 0..1 that `header` is `field`. Exact label (case-insens.) = 1.0."""
    label = field.get("label") or ""
    if label and header.strip().lower() == label.strip().lower():
        return 1.0
    h = _norm(header)
    if not h:
        return 0.0
    label_norm = _norm(label)
    if label_norm and h == label_norm:
        return 0.97
    cands = [c for c in (label_norm, _norm(field["key"]), *(_norm(s) for s in extra)) if c]
    if h in cands:
        return 0.95
    best = 0.0
    for c in cands:
        if len(c) <= 3 or len(h) <= 3:
            continue  # short tokens (no, dr, cr) only count as exact matches
        s = max(
            fuzz.ratio(h, c),
            fuzz.token_sort_ratio(h, c),
            # header with extra words ("Keterangan Transaksi"); not for a header that is
            # merely a fragment of a longer alias ("Debit" vs "debit/credit")
            0.85 * fuzz.token_set_ratio(h, c) if len(h) >= len(c) else 0.0,
        )
        best = max(best, s / 100)
    return round(min(best, 0.9), 2) if best >= _THRESHOLD else 0.0


def column_values(sample_rows: list[dict], header: str) -> list[str]:
    """Distinct non-blank values, in file order."""
    out: dict[str, None] = {}
    for row in sample_rows:
        v = row.get(header)
        if v is not None and str(v).strip():
            out[str(v).strip()] = None
    return list(out)


def infer_number_format(values: list[str]) -> tuple[str, str]:
    """Return (decimal, thousands); ID locale when undecidable."""
    id_votes = en_votes = 0
    for raw in values:
        s = re.sub(r"^(rp\.?|idr)\s*", "", raw.strip(), flags=re.IGNORECASE)
        s = s.strip("()+- ")
        if not s or not re.fullmatch(r"[\d.,]+", s):
            continue
        dot, comma = s.rfind("."), s.rfind(",")
        if dot >= 0 and comma >= 0:
            if comma > dot:
                id_votes += 1
            else:
                en_votes += 1
        elif comma >= 0:
            if s.count(",") > 1:
                en_votes += 1
            elif len(s) - comma - 1 != 3:
                id_votes += 1
        elif dot >= 0:
            if s.count(".") > 1:
                id_votes += 1
            elif len(s) - dot - 1 != 3:
                en_votes += 1
    return (".", ",") if en_votes > id_votes else (",", ".")


def _infer_date_format(values: list[str]) -> str:
    # ISO values (native Excel dates) are always accepted by the transformer, so in a mixed
    # column the format must describe the text dates only.
    values = [v for v in values if not ISO_DATE.match(v)]
    if not values:
        return "%Y-%m-%d"
    best, best_n = "%Y-%m-%d", 0
    for fmt in _DATE_FORMATS:
        n = 0
        for v in values:
            try:
                datetime.strptime(v, fmt)
                n += 1
            except ValueError:
                pass
        if n == len(values):
            return fmt
        if n > best_n:
            best, best_n = fmt, n
    return best


def _direction_values(field: dict) -> tuple[str, str] | None:
    allowed = (field.get("rules") or {}).get("in")
    if not allowed or len(allowed) < 2:
        return None
    allowed = [str(a) for a in allowed]
    debit = next((a for a in allowed if a.upper().startswith("D")), None)
    credit = next((a for a in allowed if a.upper().startswith(("K", "C"))), None)
    if debit is None or credit is None:
        return allowed[0], allowed[1]
    return debit, credit


def _infer_transform(field: dict, values: list[str]) -> dict:
    dtype = field.get("data_type")
    if dtype in _NUMBER_TYPES:
        decimal, thousands = infer_number_format(values)
        return {"kind": "number", "decimal": decimal, "thousands": thousands}
    if dtype in _DATE_TYPES:
        return {"kind": "date", "format": _infer_date_format(values)}
    dv = _direction_values(field)
    if dv and values:
        allowed = set((field.get("rules") or {}).get("in") or [])
        if all(v in allowed for v in values):
            return {"kind": "rename"}
        mapping: dict[str, str] = {}
        for v in dict.fromkeys(values):
            if v in allowed:
                mapping[v] = v
            elif v.upper() in _DEBIT_WORDS:
                mapping[v] = dv[0]
            elif v.upper() in _CREDIT_WORDS:
                mapping[v] = dv[1]
        if mapping:
            return {"kind": "map", "values": mapping}
    return {"kind": "rename"}


def _find_debit_credit(headers: list[str]) -> tuple[str, str] | None:
    def find(words: list[str]) -> str | None:
        wanted = {_norm(w) for w in words}
        return next((h for h in headers if _norm(h) in wanted), None)

    debit, credit = find(SYNONYMS["debit"]), find(SYNONYMS["credit"])
    return (debit, credit) if debit and credit else None


def suggest(headers: list[str], sample_rows: list[dict], fields: list[dict]) -> list[Suggestion]:
    """Return a suggested mapping.

    Args:
        headers: source column names, in file order.
        sample_rows: rows (best all: formats are inferred from them) as {header: str|None}.
        fields: template fields [{key, label, data_type, required, rules, ...}].

    Strategy (see docs/MAPPING.md):
      1. normalize header, fuzzy-match against field key + label + SYNONYMS (rapidfuzz).
      2. use sample_rows to infer type/format and propose a transform
         (e.g. {"kind":"number","decimal":",","thousands":"."}, {"kind":"date","format":...}).
      3. at most one suggestion per target_field; unmatched source columns get target None.
    Output is advisory; the client confirms before any transform. Deterministic.

    Derived case: when the template has `amount` + `direction` fields and the file has
    separate Debit and Kredit/Credit columns, those two columns get target None and two
    derived suggestions (source_column None) are appended after the per-column ones.
    """
    by_key = {f["key"]: f for f in fields}
    dc = _find_debit_credit(headers) if "amount" in by_key and "direction" in by_key else None
    dc_headers = set(dc) if dc else set()
    taken_fields = {"amount", "direction"} if dc else set()

    pairs = []
    for hi, h in enumerate(headers):
        if h in dc_headers:
            continue
        for fi, f in enumerate(fields):
            if f["key"] in taken_fields:
                continue
            s = field_score(h, f, SYNONYMS.get(f["key"], []))
            if s > 0:
                pairs.append((-s, hi, fi))
    pairs.sort()
    chosen: dict[int, tuple[int, float]] = {}  # header idx -> (field idx, score)
    used_fields: set[int] = set()
    for neg, hi, fi in pairs:
        if hi in chosen or fi in used_fields:
            continue
        chosen[hi] = (fi, -neg)
        used_fields.add(fi)

    result: list[Suggestion] = []
    for hi, h in enumerate(headers):
        if hi not in chosen:
            result.append(Suggestion(h, None, 0.0))
            continue
        fi, score = chosen[hi]
        field = fields[fi]
        transform = _infer_transform(field, column_values(sample_rows, h))
        result.append(Suggestion(h, field["key"], score, transform))

    # No separate column for a required date (e.g. GL without posting date): propose the
    # other date column, with low confidence so the human looks at it.
    dated = next(
        (s for s in result if s.target_field and by_key[s.target_field]["data_type"] == "date"),
        None,
    )
    for fi, f in enumerate(fields):
        if dated and f["data_type"] == "date" and f.get("required") and fi not in used_fields:
            result.append(Suggestion(dated.source_column, f["key"], 0.5, dated.transform))

    if dc:
        debit, credit = dc
        decimal, thousands = infer_number_format(
            column_values(sample_rows, debit) + column_values(sample_rows, credit)
        )
        base = {"debit": debit, "credit": credit, "decimal": decimal, "thousands": thousands}
        dv = _direction_values(by_key["direction"]) or ("D", "K")
        result.append(Suggestion(None, "amount", 0.9, {"kind": "debit_credit_amount", **base}))
        result.append(
            Suggestion(
                None,
                "direction",
                0.9,
                {
                    "kind": "debit_credit_direction",
                    **base,
                    "debit_value": dv[0],
                    "credit_value": dv[1],
                },
            )
        )
    return result
