"""A4 evidence attachments: PDF/image/Excel linked to a working-paper ref (JE-4 journal, JE-5
topside, JE-6 finding, lead-sheet FS line). Stored write-once by SHA-256, never parsed into
raw_rows, re-hashed on every download (docs/API.md)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

import psycopg
from audit_engine.mapping.fs_lines import FS_LINES
from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile

from app import db, storage, workpaper
from app.auth import Conn, CurrentTenant
from app.routes.engagements import load_engagement
from app.routes.workpaper import EVIDENCE_COLS as COLS
from app.routes.workpaper import list_evidence, load_entries

router = APIRouter()

TargetKind = Literal["je_test", "topside", "finding", "fs_line"]
INLINE = {".pdf", ".png", ".jpg", ".jpeg"}


def _check_target(conn: psycopg.Connection, engagement_id, kind: str, ref: str) -> None:
    if kind == "fs_line":
        if ref not in FS_LINES:
            raise HTTPException(status_code=400, detail=f"baris LK {ref} tidak dikenal")
        return
    refs = {e["ref"] for e in workpaper.current(load_entries(conn, engagement_id))[kind]}
    if ref not in refs:
        raise HTTPException(status_code=400, detail=f"ref {kind} {ref} belum ada di KKP")


@router.get("/engagements/{engagement_id}/evidence")
def get_evidence(engagement_id: uuid.UUID, conn: Conn, tenant: CurrentTenant) -> dict:
    """Attachments + the refs evidence can be linked to (current KKP entries, FS lines)."""
    load_engagement(conn, tenant, engagement_id)
    cur = workpaper.current(load_entries(conn, engagement_id))
    return {
        "items": list_evidence(conn, engagement_id),
        "targets": {
            **{k: [{"ref": e["ref"], "label": _label(k, e["data"])} for e in cur[k]]
               for k in ("je_test", "topside", "finding")},
            "fs_line": [{"ref": k, "label": lb} for k, (lb, _) in FS_LINES.items()],
        },
    }  # fmt: skip


def _label(kind: str, data: dict) -> str:
    return str(data.get("description") or data.get("snapshot", {}).get("description") or "")


@router.post("/engagements/{engagement_id}/evidence", status_code=201)
def attach_evidence(
    engagement_id: uuid.UUID,
    response: Response,
    conn: Conn,
    tenant: CurrentTenant,
    file: Annotated[UploadFile, File()],
    target_kind: Annotated[TargetKind, Form()],
    target_ref: Annotated[str, Form(min_length=1)],
    description: Annotated[str, Form()] = "",
    author: Annotated[str | None, Form()] = None,  # ignored for logged-in users
) -> dict:
    """Store the file, link it to the ref; the same bytes on the same ref → existing row (200)."""
    uploaded_by = tenant.person(author)
    load_engagement(conn, tenant, engagement_id)
    target_ref = target_ref.strip()
    _check_target(conn, engagement_id, target_kind, target_ref)
    try:
        ext = storage.evidence_ext(file.filename)
        path, sha, size, created = storage.store_evidence(file.file, tenant.id, ext)
    except storage.StorageError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except storage.IntegrityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    try:
        with conn.transaction():
            row = conn.execute(
                "INSERT INTO evidence (id, tenant_id, engagement_id, target_kind, target_ref,"
                " filename, file_sha256, file_path, file_size, description, uploaded_by)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                " ON CONFLICT (engagement_id, target_kind, target_ref, file_sha256) DO NOTHING"
                f" RETURNING {COLS}",
                (uuid.uuid4(), tenant.id, engagement_id, target_kind, target_ref, file.filename,
                 sha, str(path), size, description.strip(), uploaded_by),
            ).fetchone()  # fmt: skip
            if row is None:  # already attached to this ref: nothing new to store or log
                response.status_code = 200
                return {
                    **conn.execute(
                        f"SELECT {COLS} FROM evidence WHERE engagement_id = %s AND target_kind = %s"
                        " AND target_ref = %s AND file_sha256 = %s",
                        (engagement_id, target_kind, target_ref, sha),
                    ).fetchone(),
                    "deduplicated": True,
                }
            db.log_action(
                conn,
                action="evidence.attach",
                actor=tenant.actor,
                tenant_id=tenant.id,
                params={"engagement_id": str(engagement_id), "target_kind": target_kind,
                        "target_ref": target_ref, "filename": file.filename,
                        "description": row["description"], "author": uploaded_by},
                result={"evidence_id": str(row["id"]), "file_sha256": sha, "size": size,
                        "file_reused": not created},
            )  # fmt: skip
    except BaseException:
        if created:
            storage.discard(path)
        raise
    return {**row, "deduplicated": False}


@router.get("/engagements/{engagement_id}/evidence/{evidence_id}/file")
def download_evidence(
    engagement_id: uuid.UUID, evidence_id: uuid.UUID, conn: Conn, tenant: CurrentTenant
) -> Response:
    """The original bytes, read-only, only if they still match the recorded SHA-256."""
    load_engagement(conn, tenant, engagement_id)
    ev = conn.execute(
        "SELECT filename, file_path, file_sha256 FROM evidence WHERE id = %s AND engagement_id = %s",
        (evidence_id, engagement_id),
    ).fetchone()
    if not ev:
        raise HTTPException(status_code=404, detail="evidence not found")
    path = Path(ev["file_path"])
    try:
        data = storage.read_verified(path, ev["file_sha256"])
    except storage.IntegrityError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    ext = path.suffix.lower()
    disposition = "inline" if ext in INLINE else "attachment"
    return Response(
        data,
        media_type=storage.EVIDENCE_TYPES[ext],
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(ev['filename'])}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "X-Evidence-SHA256": ev["file_sha256"],
        },
    )
