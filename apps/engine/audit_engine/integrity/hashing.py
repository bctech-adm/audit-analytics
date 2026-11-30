"""Integrity helpers: hash original files and ingested datasets.

Both hashes are stored on the upload so a run can be proven to be over
exactly the data that was ingested. See CLAUDE.md audit-grade rule #2.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import polars as pl

_CHUNK = 1024 * 1024


def hash_file(path: str | Path) -> str:
    """SHA-256 of the original uploaded file (streamed)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def hash_dataset(df: pl.DataFrame) -> str:
    """Deterministic SHA-256 of an ingested dataset.

    Uses a canonical, order-stable serialization so the same logical data
    always yields the same hash.
    """
    canonical = df.sort(by=df.columns)
    return hashlib.sha256(canonical.write_csv().encode("utf-8")).hexdigest()
