"""C5 lock preconditions and archive bundle integrity."""

import io
import json
import zipfile

from audit_engine.archive import MANIFEST, build_bundle, lock_blockers, verify_bundle
from audit_engine.checklists import ITEMS

ALL_DONE = {i["code"]: "done" for i in ITEMS if i["required"]}
PARTNER = [{"ref": "partner", "stale": False}]


def test_ready_engagement_may_lock():
    assert lock_blockers("reporting", ALL_DONE, PARTNER, 0, False) == []


def test_each_precondition_blocks():
    assert lock_blockers("reporting", ALL_DONE, PARTNER, 0, True) == ["perikatan sudah dikunci"]
    assert lock_blockers("response", ALL_DONE, PARTNER, 0, False)[0].startswith("tahap harus")
    # reporting-stage items count too (the stage gate itself stops before them)
    msg = lock_blockers("reporting", {**ALL_DONE, "rpt-4": "open"}, PARTNER, 0, False)
    assert msg == ["butir checklist wajib belum selesai: rpt-4"]
    assert lock_blockers("reporting", {**ALL_DONE, "rpt-4": "na"}, PARTNER, 0, False) == []
    assert "belum diparaf partner" in lock_blockers("reporting", ALL_DONE, [], 0, False)[0]
    stale = [{"ref": "partner", "stale": True}]
    assert "kedaluwarsa" in lock_blockers("reporting", ALL_DONE, stale, 0, False)[0]
    assert lock_blockers("reporting", ALL_DONE, PARTNER, 2, False) == ["2 run masih berjalan"]
    assert len(lock_blockers("planning", {}, [], 1, False)) == 4


def test_bundle_manifest_hashes_verify_and_are_deterministic():
    files = {"kkp/a.xlsx": b"A" * 100, "evidence/x.pdf": b"%PDF"}
    data, manifest = build_bundle(files, {"engagement": {"id": "e1"}})
    assert [f["path"] for f in manifest["files"]] == ["evidence/x.pdf", "kkp/a.xlsx"]
    assert manifest["format"] == "audit-archive/1" and manifest["engagement"] == {"id": "e1"}
    assert verify_bundle(data) == []
    assert build_bundle(files, {"engagement": {"id": "e1"}})[0] == data
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        assert json.loads(zf.read(MANIFEST)) == manifest


def test_verify_detects_tampering():
    data, _ = build_bundle({"a.txt": b"one"}, {})
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        manifest = zf.read(MANIFEST)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.txt", b"two")
        zf.writestr("extra.txt", b"x")
        zf.writestr(MANIFEST, manifest)
    assert verify_bundle(buf.getvalue()) == ["extra.txt: not in manifest", "a.txt: sha256 mismatch"]
