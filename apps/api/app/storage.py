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
