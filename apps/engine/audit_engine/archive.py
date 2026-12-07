"""C5 lock & archive: lock preconditions and the archive bundle (zip + manifest). Pure.

The caller gathers the documents (KKP workbooks, results, evidence, audit-log extract) as bytes;
`build_bundle` hashes each one into `manifest.json` and zips everything. `verify_bundle`
re-hashes a bundle against its manifest.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile

from audit_engine.checklists import CLOSED, ITEMS

MANIFEST = "manifest.json"
FORMAT = "audit-archive/1"
# Fixed zip entry timestamp: the bytes depend only on the content (the manifest holds the time).
_ZIP_TIME = (2000, 1, 1, 0, 0, 0)


def lock_blockers(
    stage: str,
    checklist: dict[str, str],
    signoffs: list[dict],
    runs_in_flight: int,
    locked: bool,
) -> list[str]:
    """Reasons the engagement may not be locked now (empty = may lock).

    checklist: item code -> status. signoffs: current KKP Uji Jurnal sign-off entries with
    ``stale`` set. runs_in_flight: runs still queued or running.
    """
    if locked:
        return ["perikatan sudah dikunci"]
    out = []
    if stage != "reporting":
        out.append(f"tahap harus reporting (sekarang {stage})")
    # every required item, the reporting stage included (the stage gate stops before it)
    open_items = [
        i["code"] for i in ITEMS if i["required"] and checklist.get(i["code"]) not in CLOSED
    ]
    if open_items:
        out.append(f"butir checklist wajib belum selesai: {', '.join(open_items)}")
    partner = next((e for e in signoffs if e["ref"] == "partner"), None)
    if not partner:
        out.append("KKP Uji Jurnal belum diparaf partner")
    elif partner.get("stale"):
        out.append("paraf partner KKP Uji Jurnal sudah kedaluwarsa (KKP berubah setelah diparaf)")
    if runs_in_flight:
        out.append(f"{runs_in_flight} run masih berjalan")
    return out


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_bundle(files: dict[str, bytes], manifest: dict) -> tuple[bytes, dict]:
    """(zip bytes, full manifest). `files`: archive path -> bytes; `manifest`: metadata
    (engagement, uploads, runs, entries ...) to which the file list with hashes is added."""
    if MANIFEST in files:
        raise ValueError(f"{MANIFEST} is reserved")
    full = {
        "format": FORMAT,
        **manifest,
        "files": [
            {"path": p, "sha256": _sha(b), "bytes": len(b)} for p, b in sorted(files.items())
        ],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in [*sorted(files.items()), (MANIFEST, _manifest_bytes(full))]:
            zf.writestr(zipfile.ZipInfo(path, date_time=_ZIP_TIME), data, zipfile.ZIP_DEFLATED)
    return buf.getvalue(), full


def _manifest_bytes(manifest: dict) -> bytes:
    return json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True, default=str).encode()


def verify_bundle(data: bytes) -> list[str]:
    """Problems found when re-hashing a bundle against its manifest (empty = intact)."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = set(zf.namelist())
        if MANIFEST not in names:
            return [f"{MANIFEST} missing"]
        manifest = json.loads(zf.read(MANIFEST))
        listed = {f["path"]: f for f in manifest.get("files", [])}
        problems = [f"{p}: missing" for p in sorted(set(listed) - names)]
        problems += [f"{p}: not in manifest" for p in sorted(names - set(listed) - {MANIFEST})]
        for p in sorted(set(listed) & names):
            if _sha(zf.read(p)) != listed[p]["sha256"]:
                problems.append(f"{p}: sha256 mismatch")
    return problems
