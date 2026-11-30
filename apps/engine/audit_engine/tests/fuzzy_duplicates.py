"""Near-duplicate party names. See docs/AUDIT-TESTS.md."""

from __future__ import annotations

import re

import polars as pl
from rapidfuzz import fuzz

from audit_engine._types import Finding, Severity
from audit_engine.tests._util import with_ref
from audit_engine.tests.registry import register

REQUIRED_ROLES = ["party"]


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())


@register("fuzzy_duplicates", roles=REQUIRED_ROLES)
def fuzzy_duplicates(df: pl.DataFrame, roles: dict, params: dict) -> list[Finding]:
    """Cluster distinct party names whose token-sort ratio >= threshold.

    Names that differ only by case/punctuation/spacing are also grouped.

    params:
        threshold: 0-100 similarity (default 90).
        max_names: cap on distinct normalized names compared, O(n^2) guard (default 2000).
    """
    col = roles["party"]
    threshold = float(params.get("threshold", 90))
    max_names = int(params.get("max_names", 2000))
    d = with_ref(df).filter(pl.col(col).is_not_null())
    d = d.with_columns(pl.col(col).cast(pl.Utf8).alias("__name"))

    by_norm: dict[str, dict] = {}
    for ref, name in zip(d["__ref"].to_list(), d["__name"].to_list(), strict=True):
        e = by_norm.setdefault(_norm(name), {"names": set(), "refs": []})
        e["names"].add(name)
        e["refs"].append(int(ref))
    keys = sorted(by_norm)[:max_names]

    parent = {k: k for k in keys}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    scores: dict[tuple[str, str], float] = {}
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            score = fuzz.token_sort_ratio(a, b)
            if score >= threshold:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
                scores[(a, b)] = score

    groups: dict[str, list[str]] = {}
    for k in keys:
        groups.setdefault(find(k), []).append(k)

    findings: list[Finding] = []
    for root in sorted(groups):
        members = groups[root]
        names = sorted({n for m in members for n in by_norm[m]["names"]})
        if len(names) < 2:
            continue
        refs = sorted(r for m in members for r in by_norm[m]["refs"])
        sc = [s for (a, b), s in scores.items() if a in members and b in members]
        findings.append(
            Finding(
                severity=Severity.WARNING,
                summary=f"{len(names)} similar names: {', '.join(names)}",
                row_refs=refs,
                data={
                    "names": names,
                    "min_score": round(min(sc), 2) if sc else 100.0,
                    "threshold": threshold,
                },
            )
        )
    return findings
