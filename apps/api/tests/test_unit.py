"""Pure unit tests: no DB, no Redis."""

from __future__ import annotations

import io
import math
import os
import stat
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import db, ingest, storage
from app import workpaper as wp
from app.auth import get_conn
from app.main import app
from app.routes.runs import findings_csv
from app.routes.templates import FieldIn, TemplateIn, check_template

FIELDS = [
    {"key": "transaction_date", "data_type": "date"},
    {"key": "amount", "data_type": "currency"},
    {"key": "qty", "data_type": "number"},
    {"key": "description", "data_type": "text"},
    {"key": "flag", "data_type": "bool"},
]
HEADERS = ["Tanggal", "Keterangan", "Debit", "Kredit"]
KEYS = ["transaction_date", "description", "amount", "direction"]


def test_hash_api_key_is_sha256_hex():
    h = db.hash_api_key("dev-api-key")
    assert len(h) == 64 and h == db.hash_api_key("dev-api-key")
    assert h != db.hash_api_key("other")


def test_to_record_stored_row_format():
    row = {
        "transaction_date": date(2026, 1, 2),
        "amount": 1500000,
        "qty": float("nan"),
        "description": "TRSF",
        "flag": True,
    }
    assert ingest.to_record(row, FIELDS) == {
        "transaction_date": "2026-01-02",
        "amount": 1500000.0,
        "qty": None,
        "description": "TRSF",
        "flag": True,
    }


def test_to_record_nulls_and_missing_keys():
    rec = ingest.to_record({"amount": None}, FIELDS)
    assert rec == {k["key"]: None for k in FIELDS}
    assert isinstance(ingest.to_record({"amount": 5}, FIELDS)["amount"], float)
    assert ingest.to_record({"amount": math.inf}, FIELDS)["amount"] is None


def _rule(src, target, **transform):
    return {"source_column": src, "target_field": target, "transform": transform}


def test_check_rules_accepts_valid_rules():
    ingest.check_rules(
        [
            _rule("Tanggal", "transaction_date", kind="date", format="%d/%m/%Y"),
            _rule("Keterangan", "description", kind="rename"),
            _rule(None, "amount", kind="debit_credit_amount", debit="Debit", credit="Kredit"),
            _rule(None, "direction", kind="debit_credit_direction", debit="Debit", credit="Kredit"),
        ],
        HEADERS,
        KEYS,
    )


@pytest.mark.parametrize(
    "rules,msg",
    [
        ([], "empty"),
        ([_rule("Tanggal", "transaction_date", kind="explode")], "unknown transform kind"),
        ([_rule("Tanggal", "nope", kind="rename")], "unknown target"),
        ([_rule("Nope", "description", kind="rename")], "source column not found"),
        ([_rule(None, "description", kind="rename")], "source column not found"),
        (
            [_rule(None, "amount", kind="debit_credit_amount", debit="Debit", credit="X")],
            "source column not found",
        ),
        ([_rule("Tanggal", "transaction_date", kind="date")], "needs a format"),
        ([_rule("Keterangan", "description", kind="map")], "needs values"),
        (
            [
                _rule("Keterangan", "description", kind="rename"),
                _rule("Tanggal", "description", kind="rename"),
            ],
            "duplicate target",
        ),
    ],
)
def test_check_rules_rejects(rules, msg):
    with pytest.raises(ingest.BadRule, match=msg):
        ingest.check_rules(rules, HEADERS, KEYS)


def test_summarize_counts_and_caps():
    issues = [{"severity": "error"}, {"severity": "warning"}, {"severity": "warning"}]
    s = ingest.summarize(2, issues, cap=1)
    assert (s["attempt"], s["errors"], s["warnings"], s["infos"]) == (2, 1, 2, 0)
    assert len(s["issues"]) == 1


def _tpl(**kw):
    base = {
        "code": "x",
        "name": "X",
        "roles": {"amount": "amount"},
        "default_tests": ["benford"],
        "fields": [FieldIn(key="amount", data_type="currency")],
    }
    base.update(kw)
    return TemplateIn(**base)


def test_check_template_ok():
    check_template(_tpl())


@pytest.mark.parametrize(
    "kw,msg",
    [
        (
            {"fields": [FieldIn(key="a", data_type="text"), FieldIn(key="a", data_type="text")]},
            "unique",
        ),
        ({"fields": [FieldIn(key="amount", data_type="money")]}, "data_type"),
        ({"roles": {"amount": "nope"}}, "unknown field"),
        ({"default_tests": ["nope"]}, "unknown test"),
        ({"fields": [FieldIn(key="amount", data_type="currency", rules={"mni": 0})]}, "rule"),
        ({"cross_rules": [{"kind": "nope"}]}, "cross-rule"),
    ],
)
def test_check_template_rejects(kw, msg):
    with pytest.raises(ValueError, match=msg):
        check_template(_tpl(**kw))


def test_findings_csv():
    out = findings_csv(
        [
            {
                "id": 1,
                "test_code": "duplicates",
                "severity": "warning",
                "summary": "dup, x",
                "row_refs": [3, 7],
                "data": {"b": 1, "a": "z"},
            }
        ]
    )
    lines = out.splitlines()
    assert lines[0] == "id,test_code,severity,summary,row_refs,data"
    assert lines[1] == '1,duplicates,warning,"dup, x",3;7,"{""a"": ""z"", ""b"": 1}"'


def test_storage_write_once(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    import uuid

    uid = uuid.uuid4()
    path, sha, size = storage.store_upload(io.BytesIO(b"a;b\n1;2\n"), uid, ".csv")
    assert path.parent == tmp_path / str(uid)
    assert path.name == f"{sha}.csv" and size == 8
    assert not os.stat(path).st_mode & stat.S_IWUSR
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    with pytest.raises(FileExistsError):  # same upload id can never be written twice
        storage.store_upload(io.BytesIO(b"x"), uid, ".csv")


def test_storage_rejects_big_and_bad_ext(tmp_path, monkeypatch):
    import uuid

    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    uid = uuid.uuid4()
    with pytest.raises(storage.StorageError, match="MAX_UPLOAD_MB"):
        storage.store_upload(io.BytesIO(b"x" * (1024 * 1024 + 1)), uid, ".csv")
    assert not (tmp_path / str(uid)).exists()
    with pytest.raises(storage.StorageError):
        storage.file_ext("data.xls")
    assert storage.file_ext("DATA.XLSX") == ".xlsx"


class _FakeConn:
    def execute(self, *a, **k):
        return self

    def fetchone(self):
        return None


def test_health_and_auth_401_without_db():
    app.dependency_overrides[get_conn] = lambda: _FakeConn()
    try:
        client = TestClient(app)  # no lifespan: no DB needed
        assert client.get("/health").json() == {"status": "ok"}
        r = client.get("/templates")
        assert r.status_code == 401 and r.json() == {"detail": "invalid api key"}
        r = client.get("/templates", headers={"X-API-Key": "wrong"})
        assert r.status_code == 401
    finally:
        app.dependency_overrides.clear()


# --- working paper (pure) ---


def test_workpaper_validation_and_result():
    d = wp.validate_data("je_test", "SJ-0988", {"attributes": {"A": "✓", "B": "✗"}})
    assert d["attributes"]["B"] == "✗" and d["deleted"] is False
    assert wp.attribute_result(d["attributes"]) == "Pengecualian"
    assert wp.attribute_result({k: "✓" for k in "ABCDE"}) == "Memuaskan"
    assert wp.attribute_result({"A": "✓", "B": "N/A"}) == "Belum selesai"
    with pytest.raises(ValueError):
        wp.validate_data("je_test", "", {})
    with pytest.raises(ValueError):
        wp.validate_data("signoff", "boss", {})
    with pytest.raises(ValueError):  # name/date are server-set, not typed
        wp.validate_data("signoff", "manager", {"name": "x", "date": "2027-01-01"})
    with pytest.raises(ValueError):  # unknown field rejected (extra=forbid)
        wp.validate_data("finding", None, {"description": "x", "category": "Salah saji", "x": 1})
    with pytest.raises(ValueError):
        wp.validate_data("je_test", "J1", {"attributes": {"A": "yes"}})
    d = wp.validate_data("je1", "13", {"description": "Jurnal manual ke pendapatan",
                                       "evidence": "Kombinasi", "weakness": "Tidak"})  # fmt: skip
    assert d == {"description": "Jurnal manual ke pendapatan", "evidence": "Kombinasi",
                 "interviewee": "", "weakness": "Tidak", "wp_ref": ""}  # fmt: skip
    for ref, data in (("14", {}), (None, {}), ("1", {"evidence": "Telepon"}),
                      ("1", {"weakness": "Mungkin"})):  # fmt: skip
        with pytest.raises(ValueError):
            wp.validate_data("je1", ref, data)
    memo = wp.validate_data("memo", "je0", {"system": "SAP B1", "approach": "JE-2, JE-3, JE-4"})
    assert (memo["system"], memo["extraction"], memo["analytics_tool"]) == ("SAP B1", "", "")
    assert wp.validate_data("checklist", "acc-1", {"status": "done"}) == {
        "status": "done", "note": ""}  # fmt: skip
    with pytest.raises(ValueError):  # N/A needs a reason
        wp.validate_data("checklist", "acc-3", {"status": "na", "note": " "})


def _e(i, kind, ref, data):
    return {"id": i, "kind": kind, "ref": ref, "data": data}


def test_workpaper_current_summary_and_hash():
    f = {
        "description": "x",
        "category": "Indikasi kecurangan",
        "misstatement": 200.0,
        "status": "Terbuka",
    }
    entries = [
        _e(1, "je_test", "J1", {"attributes": {"A": "✓"}, "snapshot": {"value": 10}}),
        _e(2, "je_test", "J1", {"attributes": {"A": "✗"}, "snapshot": {"value": 10}}),
        _e(3, "je_test", "J2", {"attributes": {}, "deleted": True}),
        _e(4, "finding", "2", f),
        _e(5, "finding", "10", {**f, "category": "Salah saji", "status": "Selesai"}),
    ]
    cur = wp.current(entries)
    assert [e["id"] for e in cur["je_test"]] == [2]  # latest version, deleted dropped
    assert [e["ref"] for e in cur["finding"]] == ["2", "10"]  # numeric ref order
    s = wp.summary(cur)
    assert (s["je_tested"], s["je_exceptions"], s["findings_open"], s["fraud_indications"]) == (
        1,
        1,
        1,
        1,
    )
    assert s["misstatement_total"] == 400.0 and s["je_tested_value"] == 10
    assert wp.next_ref(entries, "finding") == "11"
    h = wp.state_hash(cur, "run-1")
    assert h == wp.state_hash(wp.current(entries + [_e(6, "signoff", "senior", {})]), "run-1")
    ck = _e(8, "checklist", "acc-1", {"status": "done", "note": ""})
    assert h == wp.state_hash(wp.current(entries + [ck]), "run-1")  # C1 does not stale sign-offs
    assert h != wp.state_hash(wp.current(entries + [_e(7, "finding", "2", f)]), "run-1")
    assert h != wp.state_hash(cur, "run-2")


def test_signoff_rules():
    def so(ref, user, stale=False):
        return {"ref": ref, "data": {"user_id": user}, "stale": stale}

    err = wp.signoff_error
    assert err("prepared", "staff", "u1", []) is None
    assert err("prepared", "admin", "u1", [])[0] == 403  # admins never sign
    assert err("senior", "staff", "u2", [so("prepared", "u1")])[0] == 403
    assert err("partner", "manager", "u3", [])[0] == 403
    # order: reviewed needs a fresh prepared, approved needs a fresh reviewed too
    assert err("manager", "manager", "u2", [])[0] == 409
    assert err("manager", "manager", "u2", [so("prepared", "u1", stale=True)])[0] == 409
    assert err("manager", "manager", "u2", [so("prepared", "u1")]) is None
    assert err("partner", "partner", "u3", [so("prepared", "u1")])[0] == 409
    done = [so("prepared", "u1"), so("senior", "u2")]
    assert err("partner", "partner", "u3", done) is None
    # the preparer cannot also review/approve; re-signing the own slot is fine
    assert err("partner", "partner", "u1", done)[0] == 409
    assert err("prepared", "staff", "u1", done) is None
    # a stale sign-off does not block its signer from another slot
    assert err("manager", "manager", "u1", [so("prepared", "u9"), so("senior", "u1", True)]) is None
    # approval is refused while review notes are open; lower levels are not
    assert err("partner", "partner", "u3", done, open_notes=1)[0] == 409
    assert err("senior", "senior", "u2", [so("prepared", "u1")], open_notes=1) is None


def test_review_note_rules():
    def note(status, opened_by="rev"):
        return {"data": {"status": status, "opened_by": opened_by}}

    err = wp.review_note_error
    assert err(None, "open", "staff", "u1") is None
    assert err(None, "closed", "partner", "u1")[0] == 400  # a new note starts open
    assert err(note("open"), "answered", "staff", "prep") is None  # anyone may answer
    # closing / reopening / writing on a closed note: opener or manager+ only
    assert err(note("answered"), "closed", "staff", "prep")[0] == 403
    assert err(note("answered"), "closed", "senior", "rev") is None
    assert err(note("answered"), "closed", "manager", "other") is None
    assert err(note("closed"), "open", "senior", "prep")[0] == 403
    assert err(note("closed"), "closed", "staff", "prep")[0] == 403
    assert err(note("closed"), "open", "partner", "x") is None
    cur = {"review_note": [{"data": {"status": s}} for s in ("open", "answered", "closed")]}
    assert wp.open_notes(cur) == 2
    data = {"target_ref": "je4", "text": "Lampirkan faktur", "status": "open"}
    assert wp.validate_data("review_note", None, data) == data
    with pytest.raises(ValueError):
        wp.validate_data("review_note", None, {**data, "target_ref": "xx"})
    with pytest.raises(ValueError):
        wp.validate_data("review_note", None, {**data, "text": ""})


def test_adjustment_validation_and_numbering():
    data = {"type": "AJE", "reason": "Akrual gaji Desember",
            "lines": [{"account": " 6101 ", "debit": 250}, {"account": "2103", "credit": 250}]}  # fmt: skip
    out = wp.validate_data("adjustment", None, data)
    assert out["lines"][0] == {"account": "6101", "debit": 250.0, "credit": 0.0}
    assert out["finding_ref"] == "" and out["deleted"] is False
    with pytest.raises(ValueError, match="tidak seimbang"):
        wp.validate_data("adjustment", None, {**data, "lines": data["lines"][:1] * 2})
    with pytest.raises(ValueError):
        wp.validate_data("adjustment", None, {**data, "type": "XJE"})
    # a deleted version need not balance (it only removes the entry)
    wp.validate_data("adjustment", "AJE-1", {**data, "lines": [], "deleted": True})

    def e(ref):
        return {"kind": "adjustment", "ref": ref}

    entries = [e("AJE-1"), e("AJE-2"), e("RJE-1"), {"kind": "finding", "ref": "7"}]
    assert wp.next_adjustment_ref(entries, "AJE") == "AJE-3"
    assert wp.next_adjustment_ref(entries, "PAJE") == "PAJE-1"
    assert sorted(["AJE-10", "AJE-2", "RJE-1"], key=wp._ref_key) == ["AJE-2", "AJE-10", "RJE-1"]


def test_tickmark_validation_and_state_hash():
    v = wp.validate_data
    out = v("tickmark", "je_test:GJ-1", {"symbols": [" ✓", "✓", "Σ", ""], "note": "cek"})
    assert out == {"symbols": ["✓", "Σ"], "note": "cek", "deleted": False}
    for ref in ("raw_row:5", "GJ-1", None):  # never on raw GL lines; target must be kind:ref
        with pytest.raises(ValueError):
            v("tickmark", ref, {"symbols": ["✓"]})
    with pytest.raises(ValueError, match="minimal satu"):
        v("tickmark", "finding:1", {"symbols": []})
    assert v("tickmark", "finding:1", {"deleted": True})["deleted"] is True
    assert v("tickmark_legend", "C", {"meaning": "Dikonfirmasi"})["meaning"] == "Dikonfirmasi"
    assert v("tickmark_legend", "Σ", {"deleted": True})["deleted"] is True
    with pytest.raises(ValueError):
        v("tickmark_legend", "C", {"meaning": " "})
    x = v("xref", None, {"from_ref": "je_test: GJ-1", "to_ref": "finding:1"})
    assert x == {"from_ref": "je_test:GJ-1", "to_ref": "finding:1", "deleted": False}
    with pytest.raises(ValueError, match="dirinya"):
        v("xref", None, {"from_ref": "finding:1", "to_ref": "finding:1"})

    # marks and xrefs are part of what a reviewer signs; legend wording is not
    base = {k: [] for k in wp.MODELS}
    h0 = wp.state_hash(base, None)
    assert wp.state_hash({**base, "tickmark": [{"ref": "finding:1", "id": 9}]}, None) != h0
    assert wp.state_hash({**base, "xref": [{"ref": "1", "id": 10}]}, None) != h0
    assert wp.state_hash({**base, "tickmark_legend": [{"ref": "C", "id": 11}]}, None) == h0
    # deleted legend versions stay visible to latest(), unlike current()
    entries = [{"id": 1, "kind": "tickmark_legend", "ref": "Σ", "data": {"deleted": True}}]
    assert wp.latest(entries, "tickmark_legend") == entries
    assert wp.current(entries)["tickmark_legend"] == []
