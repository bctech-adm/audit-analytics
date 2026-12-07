"""Write-once storage of original uploads: $UPLOAD_DIR/<upload_id>/<sha256>.<ext>."""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import BinaryIO

ALLOWED_EXTS = {".csv", ".xlsx", ".pdf"}
_CHUNK = 1024 * 1024


class StorageError(ValueError):
    """Bad upload (extension or size) → 400."""


def upload_dir() -> Path:
    return Path(os.environ.get("UPLOAD_DIR", "/data/uploads"))


def max_upload_bytes() -> int:
    return int(os.environ.get("MAX_UPLOAD_MB", "50")) * 1024 * 1024


def file_ext(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTS:
        raise StorageError("only .csv, .xlsx or .pdf files are accepted")
    return ext


def store_upload(src: BinaryIO, upload_id: uuid.UUID, ext: str) -> tuple[Path, str, int]:
    """Stream src to immutable storage. Returns (path, sha256 hex, size in bytes).

    Written to a temp name opened with "xb" (never overwrites), renamed to its
    content hash, then made read-only (0o444).
    """
    target_dir = upload_dir() / str(upload_id)
    target_dir.mkdir(parents=True, exist_ok=False)
    tmp = target_dir / f".incoming{ext}"
    limit = max_upload_bytes()
    h = hashlib.sha256()
    size = 0
    try:
        with open(tmp, "xb") as out:
            while chunk := src.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise StorageError(f"file exceeds MAX_UPLOAD_MB ({limit // (1024 * 1024)} MB)")
                h.update(chunk)
                out.write(chunk)
        if size == 0:
            raise StorageError("empty file")
        final = target_dir / f"{h.hexdigest()}{ext}"
        tmp.rename(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        _rmdir_quiet(target_dir)
        raise
    os.chmod(final, 0o444)
    return final, h.hexdigest(), size


EVIDENCE_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
}


class IntegrityError(RuntimeError):
    """A stored file no longer matches its recorded SHA-256 → 409."""


def evidence_ext(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in EVIDENCE_TYPES:
        raise StorageError("evidence must be " + ", ".join(sorted(EVIDENCE_TYPES)))
    return ext


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def store_evidence(src: BinaryIO, tenant_id: uuid.UUID, ext: str) -> tuple[Path, str, int, bool]:
    """Stream src to $UPLOAD_DIR/evidence/<tenant>/<sha256>.<ext> (write-once, 0o444).

    Returns (path, sha256, size, created). Same bytes already stored → the existing file is
    reused (created False) after checking it still matches its name.
    """
    target_dir = upload_dir() / "evidence" / str(tenant_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    tmp = target_dir / f".incoming-{uuid.uuid4().hex}{ext}"
    limit = max_upload_bytes()
    h = hashlib.sha256()
    size = 0
    try:
        with open(tmp, "xb") as out:
            while chunk := src.read(_CHUNK):
                size += len(chunk)
                if size > limit:
                    raise StorageError(f"file exceeds MAX_UPLOAD_MB ({limit // (1024 * 1024)} MB)")
                h.update(chunk)
                out.write(chunk)
        if size == 0:
            raise StorageError("empty file")
        final = target_dir / f"{h.hexdigest()}{ext}"
        if final.exists():
            tmp.unlink()
            if _sha256_file(final) != h.hexdigest():
                raise IntegrityError(f"integrity check failed: stored evidence {final.name}")
            return final, h.hexdigest(), size, False
        tmp.rename(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.chmod(final, 0o444)
    return final, h.hexdigest(), size, True


def read_verified(path: Path, sha256: str) -> bytes:
    """The stored bytes, only if they still hash to the recorded SHA-256."""
    try:
        data = path.read_bytes()
    except FileNotFoundError as e:
        raise IntegrityError("integrity check failed: stored file missing") from e
    if hashlib.sha256(data).hexdigest() != sha256:
        raise IntegrityError("integrity check failed: stored file changed")
    return data


def discard(path: Path) -> None:
    """Remove a stored file that never got recorded in the DB (failed upload)."""
    os.chmod(path, 0o644)
    path.unlink(missing_ok=True)
    _rmdir_quiet(path.parent)


def _rmdir_quiet(d: Path) -> None:
    try:
        d.rmdir()
    except OSError:
        pass


def store_archive(data: bytes, tenant_id: uuid.UUID, engagement_id: uuid.UUID) -> tuple[Path, str]:
    """C5 bundle -> $UPLOAD_DIR/archives/<tenant>/<engagement>/<sha256>.zip (write-once, 0o444).

    Returns (path, sha256). Never overwrites: an existing file must already hold these bytes."""
    sha = hashlib.sha256(data).hexdigest()
    target_dir = upload_dir() / "archives" / str(tenant_id) / str(engagement_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    final = target_dir / f"{sha}.zip"
    if final.exists():
        read_verified(final, sha)
        return final, sha
    tmp = target_dir / f".incoming-{uuid.uuid4().hex}.zip"
    try:
        with open(tmp, "xb") as out:
            out.write(data)
        tmp.rename(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.chmod(final, 0o444)
    return final, sha
