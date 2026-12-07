"""Mapping -> validation -> ingestion pipeline (docs/API.md POST /uploads/{id}/mapping).

Pure helpers (rule checks, row conversion) + the three logged DB steps.
raw_rows is INSERT-only (audit-grade rule #1); the whole call is one transaction.
"""

from __future__ import annotations

import math
import uuid
from collections import Counter
from datetime import date
from pathlib import Path

import polars as pl
import psycopg
from audit_engine.integrity.hashing import hash_file, hash_records
from audit_engine.mapping.layout import ReadResult, apply_layout
from audit_engine.mapping.reader import read_grid, read_table
from audit_engine.mapping.transformer import AUTO_PREFIX, transform
from audit_engine.validation.validator import FieldDef, coerce, validate
from psycopg.types.json import Jsonb

from app import db

TRANSFORM_KINDS = {
    "rename",
    "number",
    "date",
    "map",
    "debit_credit_amount",
    "debit_credit_direction",
    "journal_key",
}
DERIVED_KINDS = {"debit_credit_amount", "debit_credit_direction"}
ISSUES_CAP = 500


class BadRule(ValueError):
    """Invalid mapping rule -> 400."""


class StatusConflict(Exception):
    """Upload is not in a status that allows the action -> 409."""


def read_upload(path: Path, layout: dict | None) -> ReadResult:
    """The upload's data as its stored layout says (None = upload from before layouts)."""
    if layout is None:
        return ReadResult(read_table(path), [], [])
    return apply_layout(read_grid(path, layout["sheet"], layout["delimiter"]), layout)


def excluded_summary(excluded: list[dict]) -> dict:
    """Audit-trail record of the file rows left out of the dataset."""
    return {
        "count": len(excluded),
        "by_reason": dict(Counter(e["reason"] for e in excluded)),
        "rows": [e["row"] for e in excluded],
    }


def _pdf_totals(canon: pl.DataFrame, fields: list[dict]) -> dict:
    """Warning with the extracted totals: a PDF has no cells, so they must be agreed by hand."""
    totals = [
        f"{f['label']} {canon[f['key']].cast(pl.Float64, strict=False).sum():,.2f}"
        for f in fields
        if f["data_type"] == "currency" and f["key"] in canon.columns and f["key"] != "balance"
    ]
    return {
        "row_index": None,
        "field": "file",
        "severity": "warning",
        "message": f"Data diekstrak dari PDF: {canon.height} baris, total {'; '.join(totals)}. "
        "Cocokkan dengan jumlah baris dan total di dokumen asli.",
    }


def check_rules(rules: list[dict], headers: list[str], field_keys: list[str]) -> None:
    """Reject unknown kinds, unknown/duplicate targets and missing source columns."""
    if not rules:
        raise BadRule("rules must not be empty")
    seen: set[str] = set()
    for r in rules:
        target = r["target_field"]
        spec = r.get("transform") or {}
        kind = spec.get("kind")
        if kind not in TRANSFORM_KINDS:
            raise BadRule(f"unknown transform kind: {kind!r}")
        if target not in field_keys:
            raise BadRule(f"unknown target field: {target!r}")
        if target in seen:
            raise BadRule(f"duplicate target field: {target!r}")
        seen.add(target)
        if kind in DERIVED_KINDS:
            cols = [spec.get("debit"), spec.get("credit")]
            if r.get("source_column") is not None:
                cols.append(r["source_column"])
        elif kind == "journal_key":
            method = spec.get("method")
            grouped = method in ("group", "group_match")
            if grouped and isinstance(spec.get("columns"), list) and spec["columns"]:
                cols = [*spec["columns"]]
            elif method == "balance_run":
                cols = []
            else:
                raise BadRule(
                    f"journal_key for {target!r} needs method 'group' + columns or 'balance_run'"
                )
            if method != "group":
                cols += [spec.get("debit"), spec.get("credit")]
            cols.append(spec.get("date"))
            if r.get("source_column") is not None:
                cols.append(r["source_column"])
            if not spec.get("date_format"):
                raise BadRule(f"journal_key for {target!r} needs date_format")
        else:
            cols = [r.get("source_column")]
        for col in cols:
            if col not in headers:
                raise BadRule(f"source column not found: {col!r}")
        if kind == "date" and not spec.get("format"):
            raise BadRule(f"date transform for {target!r} needs a format")
        if kind == "map" and not isinstance(spec.get("values"), dict):
            raise BadRule(f"map transform for {target!r} needs values")


def field_defs(fields: list[dict]) -> list[FieldDef]:
    return [
        FieldDef(
            key=f["key"],
            data_type=f["data_type"],
            required=f["required"],
            unique=f["unique"],
            rules=f["rules"] or {},
        )
        for f in fields
    ]


def to_record(row: dict, fields: list[dict]) -> dict:
    """One coerced row -> stored row format (docs/API.md "Stored row format")."""
    rec = {}
    for f in fields:
        v = row.get(f["key"])
        dt = f["data_type"]
        if v is None:
            rec[f["key"]] = None
        elif dt == "date":
            rec[f["key"]] = v.strftime("%Y-%m-%d") if isinstance(v, date) else str(v)[:10]
        elif dt in ("number", "currency"):
            x = float(v)
            rec[f["key"]] = x if math.isfinite(x) else None
        elif dt == "bool":
            rec[f["key"]] = bool(v)
        else:
            rec[f["key"]] = str(v)
    return rec


def summarize(attempt: int, issues: list[dict], cap: int | None = None) -> dict:
    counts = {"error": 0, "warning": 0, "info": 0}
    for i in issues:
        counts[i["severity"]] += 1
    return {
        "attempt": attempt,
        "errors": counts["error"],
        "warnings": counts["warning"],
        "infos": counts["info"],
        "issues": issues if cap is None else issues[:cap],
    }


def run_mapping(
    conn: psycopg.Connection,
    *,
    upload: dict,
    template: dict,
    rules: list[dict],
    confirmed_by: str,
    actor: str,
    journal: dict | None = None,
) -> dict:
    """Steps 1-3 of POST /uploads/{id}/mapping.

    Step 1 (confirmed mapping + mapping.confirm log) commits in its OWN transaction,
    so the human decision is durable before anything is transformed (rule #4).
    Steps 2-3 run in a second transaction; if they fail, the failure is logged as
    validation.run {status: failed} in a fresh transaction and the error re-raised.
    Caller has run check_rules. Raises StatusConflict (409), BadRule (400, the
    transformer rejects the rules) or RuntimeError (integrity failures).
    """
    tenant_id = upload["tenant_id"]
    upload_id = upload["id"]
    with conn.transaction():
        locked = conn.execute(
            "SELECT status, layout FROM uploads WHERE id = %s FOR UPDATE", (upload_id,)
        ).fetchone()
        if locked["status"] not in ("uploaded", "mapping"):
            raise StatusConflict(locked["status"])
        if locked["layout"] != upload["layout"]:
            raise StatusConflict("layout changed")

        # 1. persist the human-confirmed mapping decision
        profile_id = uuid.uuid4()
        conn.execute(
            "INSERT INTO mapping_profiles (id, tenant_id, template_id, source_signature,"
            " confirmed_by) VALUES (%s,%s,%s,%s,%s)",
            (
                profile_id,
                tenant_id,
                upload["template_id"],
                upload["source_signature"],
                confirmed_by,
            ),
        )
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO mapping_rules (id, profile_id, source_column, target_field,"
                " transform_json, ord) VALUES (%s,%s,%s,%s,%s,%s)",
                [
                    (
                        uuid.uuid4(),
                        profile_id,
                        r.get("source_column"),
                        r["target_field"],
                        Jsonb(r["transform"]),
                        i,
                    )
                    for i, r in enumerate(rules)
                ],
            )
        conn.execute(
            "UPDATE uploads SET mapping_profile_id = %s, status = 'mapping', updated_at = now()"
            " WHERE id = %s",
            (profile_id, upload_id),
        )
        db.log_action(
            conn,
            action="mapping.confirm",
            actor=actor,
            tenant_id=tenant_id,
            upload_id=upload_id,
            params={
                "rules": rules,
                "confirmed_by": confirmed_by,
                "layout": upload["layout"],
                "journal": journal,  # chosen journal_key option vs the suggested one
            },
            result={"profile_id": str(profile_id)},
        )

    try:
        return _validate_and_ingest(
            conn, upload=upload, template=template, rules=rules, profile_id=profile_id, actor=actor
        )
    except StatusConflict:
        raise  # a concurrent confirm won; leave its state untouched
    except Exception as e:
        with conn.transaction():
            conn.execute(
                "UPDATE uploads SET status = 'mapping', error = %s, updated_at = now() WHERE id = %s",
                (f"{type(e).__name__}: {e}", upload_id),
            )
            db.log_action(
                conn,
                action="validation.run",
                actor=actor,
                tenant_id=tenant_id,
                upload_id=upload_id,
                params={"profile_id": str(profile_id)},
                result={"status": "failed", "error": f"{type(e).__name__}: {e}"},
            )
        raise


def _validate_and_ingest(
    conn: psycopg.Connection,
    *,
    upload: dict,
    template: dict,
    rules: list[dict],
    profile_id: uuid.UUID,
    actor: str,
) -> dict:
    """Steps 2-3 in one transaction (see run_mapping)."""
    tenant_id = upload["tenant_id"]
    upload_id = upload["id"]
    fields = template["fields"]
    with conn.transaction():
        locked = conn.execute(
            "SELECT status, mapping_profile_id, layout FROM uploads WHERE id = %s FOR UPDATE",
            (upload_id,),
        ).fetchone()
        if (
            locked["status"] != "mapping"
            or locked["mapping_profile_id"] != profile_id
            or locked["layout"] != upload["layout"]
        ):
            raise StatusConflict(locked["status"])

        # 2. verify the original file is unchanged, then transform + validate
        path = Path(upload["file_path"])
        if hash_file(path) != upload["file_sha256"]:
            raise RuntimeError("integrity check failed: stored file does not match file_sha256")
        conn.execute(
            "UPDATE uploads SET status = 'validating', updated_at = now() WHERE id = %s",
            (upload_id,),
        )
        read = read_upload(path, upload["layout"])
        try:
            canon = transform(read.df, rules)
        except ValueError as e:
            raise BadRule(str(e)) from e
        defs = field_defs(fields)
        issues = [
            {
                "row_index": i.row_index,
                "field": i.field,
                "severity": getattr(i.severity, "value", i.severity),
                "message": i.message
                + (
                    f" (baris file {read.source_rows[i.row_index]})"
                    if i.row_index is not None and read.source_rows
                    else ""
                ),
            }
            for i in validate(canon, defs, template["cross_rules"])
        ]
        for r in rules:
            if r["transform"]["kind"] == "journal_key":
                n = int(canon[r["target_field"]].str.starts_with(AUTO_PREFIX).sum())
                if n:
                    issues.append(
                        {
                            "row_index": None,
                            "field": r["target_field"],
                            "severity": "warning",
                            "message": f"{n} baris tanpa nomor jurnal dari klien; nomor"
                            f" {AUTO_PREFIX}… dibentuk sistem sesuai pemetaan",
                        }
                    )
        if path.suffix.lower() == ".pdf":
            issues.append(_pdf_totals(canon, fields))
        # Attempts are counted from the log: a clean attempt leaves no validation_results.
        attempt = conn.execute(
            "SELECT count(*) + 1 AS a FROM audit_log"
            " WHERE upload_id = %s AND action = 'validation.run'",
            (upload_id,),
        ).fetchone()["a"]
        if issues:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO validation_results (upload_id, attempt, row_index, field,"
                    " severity, message) VALUES (%s,%s,%s,%s,%s,%s)",
                    [
                        (
                            upload_id,
                            attempt,
                            i["row_index"],
                            i["field"],
                            i["severity"],
                            i["message"],
                        )
                        for i in issues
                    ],
                )
        counts = {k: v for k, v in summarize(attempt, issues).items() if k != "issues"}
        db.log_action(
            conn,
            action="validation.run",
            actor=actor,
            tenant_id=tenant_id,
            upload_id=upload_id,
            params={"profile_id": str(profile_id), "attempt": attempt},
            result={**counts, "excluded": excluded_summary(read.excluded)},
        )
        result = {
            "status": "mapping",
            "mapping_profile_id": profile_id,
            "dataset_sha256": None,
            "row_count": None,
            "validation": summarize(attempt, issues, ISSUES_CAP),
        }
        if counts["errors"]:
            conn.execute(
                "UPDATE uploads SET status = 'mapping', updated_at = now() WHERE id = %s",
                (upload_id,),
            )
            return result

        # 3. ingest (INSERT only, never UPDATE/DELETE raw_rows)
        typed = coerce(canon, defs)
        records = [to_record(row, fields) for row in typed.iter_rows(named=True)]
        dataset_sha256 = hash_records(records)
        with (
            conn.cursor() as cur,
            cur.copy("COPY raw_rows (upload_id, row_index, data) FROM STDIN") as cp,
        ):
            cp.set_types(["uuid", "int4", "jsonb"])
            for i, rec in enumerate(records):
                cp.write_row((upload_id, i, Jsonb(rec)))
        # The worker re-hashes the stored JSON; prove it round-trips before committing.
        stored = [
            r["data"]
            for r in conn.execute(
                "SELECT data FROM raw_rows WHERE upload_id = %s ORDER BY row_index", (upload_id,)
            )
        ]
        if hash_records(stored) != dataset_sha256:
            raise RuntimeError("stored rows do not match the ingested dataset hash")
        conn.execute(
            "UPDATE uploads SET status = 'ingested', dataset_sha256 = %s, row_count = %s,"
            " error = NULL, updated_at = now() WHERE id = %s",
            (dataset_sha256, len(records), upload_id),
        )
        db.log_action(
            conn,
            action="ingest",
            actor=actor,
            tenant_id=tenant_id,
            upload_id=upload_id,
            params={"profile_id": str(profile_id)},
            result={
                "row_count": len(records),
                "dataset_sha256": dataset_sha256,
                "file_sha256": upload["file_sha256"],
                "layout": upload["layout"],
                "excluded": excluded_summary(read.excluded),
            },
        )
        result.update(status="ingested", dataset_sha256=dataset_sha256, row_count=len(records))
        return result
