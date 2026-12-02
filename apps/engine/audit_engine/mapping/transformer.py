"""Apply a CONFIRMED mapping to raw data → canonical template columns.

Deterministic & replayable. Driven by declarative transform rules (stored as
mapping_rules.transform_json) so every run is auditable. See docs/MAPPING.md.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

import polars as pl

# Native Excel dates as produced by mapping.reader
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?$")
AUTO_PREFIX = "AUTO-"  # journal numbers derived by the journal_key transform
MERGED_PREFIX = AUTO_PREFIX + "M"  # ... merged by method group_match
_CENT = Decimal("0.01")
_CURRENCY_PREFIX = re.compile(r"^(rp\.?|idr)\s*", re.IGNORECASE)


def _clean(value: str | None) -> str | None:
    """Trim; blank -> None."""
    if value is None:
        return None
    s = value.strip()
    return s or None


def _parse_number(raw: str, decimal: str, thousands: str) -> Decimal | None:
    """Parse a locale-formatted number strictly; None if it does not fit the format.

    Accepts optional sign (leading/trailing '-', leading '+', parentheses = negative)
    and an "Rp"/"IDR" prefix. Thousands grouping, when present, must be 3-digit groups
    so e.g. "1.5" with thousands "." is NOT silently read as 15.
    """
    s = _CURRENCY_PREFIX.sub("", raw.strip())
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    if s[:1] in ("-", "+"):
        neg, s = neg or s[0] == "-", s[1:].strip()
    if s.endswith("-"):
        neg, s = True, s[:-1].strip()
    d = re.escape(decimal)
    t = re.escape(thousands)
    grouped = rf"\d{{1,3}}(?:{t}\d{{3}})+(?:{d}\d+)?" if thousands else None
    plain = rf"\d+(?:{d}\d+)?"
    if not (re.fullmatch(plain, s) or (grouped and re.fullmatch(grouped, s))):
        return None
    digits = s.replace(thousands, "") if thousands else s
    return Decimal(("-" if neg else "") + digits.replace(decimal, "."))


def _fmt(d: Decimal) -> str:
    """Canonical dot-decimal string without exponent, e.g. 1500000.0 / 1000000.5."""
    if d == 0:
        return "0.0"
    text = format(d, "f")
    if "." in text:
        text = text.rstrip("0")
        return text + "0" if text.endswith(".") else text
    return text + ".0"


def _separators(spec: dict) -> tuple[str, str]:
    decimal = spec.get("decimal", ",")
    thousands = spec.get("thousands", ".")
    if len(decimal) != 1 or len(thousands) > 1 or decimal == thousands:
        raise ValueError(f"invalid number separators: decimal={decimal!r} thousands={thousands!r}")
    return decimal, thousands


def _number_fn(spec: dict) -> Callable[[str | None], str | None]:
    decimal, thousands = _separators(spec)

    def fn(value: str | None) -> str | None:
        v = _clean(value)
        if v is None:
            return None
        n = _parse_number(v, decimal, thousands)
        return v if n is None else _fmt(n)

    return fn


def _date_fn(spec: dict) -> Callable[[str | None], str | None]:
    fmt = spec.get("format")
    if not isinstance(fmt, str) or not fmt:
        raise ValueError("date transform requires 'format'")

    def fn(value: str | None) -> str | None:
        v = _clean(value)
        if v is None:
            return None
        try:
            return datetime.strptime(v, fmt).date().isoformat()
        except ValueError:
            # column mixing text dates with native Excel dates (already ISO)
            return v[:10] if ISO_DATE.match(v) else v

    return fn


def _map_fn(spec: dict) -> Callable[[str | None], str | None]:
    values = spec.get("values")
    if not isinstance(values, dict):
        raise ValueError("map transform requires 'values' object")  # noqa: TRY004
    exact = {str(k).strip(): v for k, v in values.items()}
    folded = {k.casefold(): v for k, v in exact.items()}

    def fn(value: str | None) -> str | None:
        v = _clean(value)
        if v is None:
            return None
        if v in exact:
            return exact[v]
        return folded.get(v.casefold(), v)

    return fn


def _dc_sides(df: pl.DataFrame, spec: dict) -> list[tuple[str | None, str | None]]:
    """Per row: (debit_raw, credit_raw), trimmed."""
    cols = []
    for side in ("debit", "credit"):
        name = spec.get(side)
        if not name or name not in df.columns:
            raise ValueError(f"{spec['kind']}: column {name!r} for {side} not found in data")
        cols.append([_clean(v) for v in df[name].to_list()])
    return list(zip(cols[0], cols[1], strict=True))


def _dc_resolve(
    debit: str | None, credit: str | None, decimal: str, thousands: str
) -> tuple[str, Decimal | None, str | None]:
    """Return (side, amount, passthrough). side in {"D","K","none","bad"}.

    If both sides are non-zero (data anomaly) the debit side wins.
    """
    pd = _parse_number(debit, decimal, thousands) if debit is not None else None
    pc = _parse_number(credit, decimal, thousands) if credit is not None else None
    if debit is not None and pd is None:
        return "bad", None, debit
    if credit is not None and pc is None:
        return "bad", None, credit
    if pd:
        return "D", abs(pd), None
    if pc:
        return "K", abs(pc), None
    if pd is not None or pc is not None:
        return "none", Decimal(0), None  # explicit zero amounts
    return "none", None, None  # both empty


def _dc_column(df: pl.DataFrame, spec: dict, want: str) -> list[str | None]:
    decimal, thousands = _separators(spec)
    debit_value = spec.get("debit_value", "D")
    credit_value = spec.get("credit_value", "K")
    out: list[str | None] = []
    for debit, credit in _dc_sides(df, spec):
        side, amount, passthrough = _dc_resolve(debit, credit, decimal, thousands)
        if side == "bad":
            out.append(passthrough)
        elif want == "amount":
            out.append(None if amount is None else _fmt(amount))
        else:
            out.append({"D": debit_value, "K": credit_value}.get(side))
    return out


def _net(debit: str | None, credit: str | None, sep: tuple[str, str]) -> Decimal:
    """debit - credit; blank or unparseable (reported by the validator) counts as 0."""
    dr = _parse_number(debit, *sep) if debit else None
    cr = _parse_number(credit, *sep) if credit else None
    return (dr or Decimal(0)) - (cr or Decimal(0))


def _match_groups(nets: dict[tuple, Decimal]) -> dict[tuple, tuple]:
    """Merge unbalanced groups of one date whose debit and credit sides were worded differently.

    nets: {(date, ...): debit - credit}. Returns {group key: ("M", date, amount | None)}.
    Per date:
    1. two groups with exactly opposite nets, when no other group has that amount;
    2. all remaining groups together, if they sum to zero (compound entry, e.g. payroll),
       or if they do once the single group causing the difference is left out.
    Groups that fit neither stay as they are (reported as unbalanced).
    """
    by_date: dict = {}
    for key, net in nets.items():
        if key[0] is not None and round(net, 2):
            by_date.setdefault(key[0], []).append((key, round(net, 2)))
    merged: dict[tuple, tuple] = {}
    for day, items in by_date.items():
        amounts = [n for _, n in items]
        single = {n: k for k, n in items if amounts.count(n) == 1}
        merged.update({k: ("M", day, abs(n)) for n, k in single.items() if -n in single})
        rest = [(k, n) for k, n in items if k not in merged]
        total = sum(n for _, n in rest)
        if abs(total) > _CENT:
            culprit = [k for k, n in rest if abs(n - total) <= _CENT]
            if len(culprit) != 1:
                continue
            rest = [(k, n) for k, n in rest if k != culprit[0]]
        if len(rest) > 1:
            merged.update({k: ("M", day, None) for k, _ in rest})
    return merged


def _journal_key(df: pl.DataFrame, source_column: str | None, spec: dict) -> list[str]:
    """Journal numbers for lines without one: "AUTO-00001", ... by first appearance
    ("AUTO-M00001" for journals merged by method group_match).

    Lines with a value in source_column (if given) keep it.
    """

    def column(name: str | None) -> list[str | None]:
        if not name or name not in df.columns:
            raise ValueError(f"journal_key: column {name!r} not found in data")
        return [_clean(v) for v in df[name].to_list()]

    source = column(source_column) if source_column else [None] * df.height
    to_iso = _date_fn({"format": spec.get("date_format")})
    dates = [to_iso(v) for v in column(spec.get("date"))]
    method = spec.get("method")
    keys: list = []
    if method in ("group", "group_match"):
        names = spec.get("columns")
        if not isinstance(names, list) or not names:
            raise ValueError("journal_key: method 'group' needs columns")
        values = [[" ".join(v.split()).casefold() if v else "" for v in column(c)] for c in names]
        keys = list(zip(dates, *values, strict=True))
        if method == "group_match":
            sep = _separators(spec)
            nets: dict[tuple, Decimal] = {}
            amounts = zip(column(spec.get("debit")), column(spec.get("credit")), strict=True)
            for src, key, (dr, cr) in zip(source, keys, amounts, strict=True):
                if src is None:
                    nets[key] = nets.get(key, Decimal(0)) + _net(dr, cr, sep)
            merged = _match_groups(nets)
            keys = [merged.get(k, k) for k in keys]
    elif method == "balance_run":
        sep = _separators(spec)
        run, net, last = 0, Decimal(0), None
        amounts = zip(column(spec.get("debit")), column(spec.get("credit")), strict=True)
        for src, day, (dr, cr) in zip(source, dates, amounts, strict=True):
            # a journal never spans two dates nor an already numbered line
            if src is not None or day != last:
                run, net = run + 1, Decimal(0)
            last = day
            keys.append(run)
            if src is not None:
                run += 1
                continue
            net += _net(dr, cr, sep)
            if abs(net) < Decimal("0.005"):
                run, net = run + 1, Decimal(0)
    else:
        raise ValueError(f"journal_key: unknown method {method!r}")
    ids: dict = {}
    out: list[str] = []
    for src, k in zip(source, keys, strict=True):
        if src is None:
            prefix = MERGED_PREFIX if isinstance(k, tuple) and k[0] == "M" else AUTO_PREFIX
            src = f"{prefix}{ids.setdefault(k, len(ids) + 1):05d}"
        out.append(src)
    return out


_SIMPLE_KINDS = {"rename", "number", "date", "map"}
_DC_KINDS = {"debit_credit_amount": "amount", "debit_credit_direction": "direction"}


def transform(df: pl.DataFrame, rules: list[dict]) -> pl.DataFrame:
    """Transform raw df (all Utf8 columns) into the canonical template shape.

    rules: list of {source_column, target_field, transform} where transform is
    a declarative spec. Supported kinds (frozen, docs/API.md):
        {"kind": "rename"}                                   straight copy (trimmed string)
        {"kind": "number", "decimal": ",", "thousands": "."} ID/EN number -> "1000000.5"
        {"kind": "date", "format": "%d/%m/%Y"}               -> ISO "YYYY-MM-DD"
        {"kind": "map", "values": {"DB": "D", "CR": "K"}}    value mapping (unmapped kept)
        {"kind": "debit_credit_amount", "debit": "<col>", "credit": "<col>",
         "decimal": ",", "thousands": "."}                   -> abs amount of the non-zero side
        {"kind": "debit_credit_direction", "debit": "<col>", "credit": "<col>",
         "decimal": ",", "thousands": ".", "debit_value": "D", "credit_value": "K"}
        {"kind": "journal_key", "method": "group", "columns": ["Keterangan"],
         "date": "Tanggal", "date_format": "%d/%m/%Y"}
            no journal number in the file: same date + same columns -> one "AUTO-nnnnn"
        {"kind": "journal_key", "method": "group_match", "columns", "date", "date_format" as
         above, "debit": "<col>", "credit": "<col>", "decimal": ",", "thousands": "."}
            like group, then unbalanced groups of one date that offset each other are merged
            into "AUTO-Mnnnnn" (see _match_groups)
        {"kind": "journal_key", "method": "balance_run", "date": ..., "date_format": ...,
         "debit": "<col>", "credit": "<col>", "decimal": ",", "thousands": "."}
            consecutive lines of one date until debit = credit
    For debit_credit_* and journal_key kinds source_column may be None; journal_key keeps
    the non-blank values of source_column when given.
    Date transforms accept ISO values (native Excel dates) next to the declared format.

    Output: a NEW DataFrame with exactly one Utf8 column per rule (named
    target_field, in rules order). Values that cannot be parsed are passed
    through unchanged so the validator can report them precisely. Empty -> null.
    Unknown kinds, missing source columns, or duplicate targets raise ValueError.
    Never mutates the input.

    A rule whose transform is None/absent is treated as {"kind": "rename"}.
    """
    seen: set[str] = set()
    out: list[pl.Series] = []
    for rule in rules:
        target = rule.get("target_field")
        if not target:
            raise ValueError("rule without target_field")
        if target in seen:
            raise ValueError(f"duplicate target field: {target}")
        seen.add(target)

        spec = rule.get("transform") or {"kind": "rename"}
        kind = spec.get("kind")
        if kind in _DC_KINDS:
            values = _dc_column(df, spec, _DC_KINDS[kind])
        elif kind == "journal_key":
            values = _journal_key(df, rule.get("source_column"), spec)
        elif kind in _SIMPLE_KINDS:
            source = rule.get("source_column")
            if not source or source not in df.columns:
                raise ValueError(f"source column {source!r} not found for target {target!r}")
            builders = {"number": _number_fn, "date": _date_fn, "map": _map_fn}
            fn = builders[kind](spec) if kind in builders else _clean
            values = [fn(v) for v in df[source].to_list()]
        else:
            raise ValueError(f"unknown transform kind: {kind!r}")
        out.append(pl.Series(target, values, dtype=pl.Utf8))
    return pl.DataFrame(out) if out else pl.DataFrame()
