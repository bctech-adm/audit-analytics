"""End-to-end API tests against a real Postgres (skipped unless TEST_DATABASE_URL is set).

Data accumulates across runs (raw_rows/audit_log are append-only), so every test
works on fresh uploads / unique codes and never assumes an empty DB.
"""

from __future__ import annotations

import io
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db, queue

TEST_DB = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")

KEY = "it-api-key"
H = {"X-API-Key": KEY}

RAW_CSV = (
    "Tanggal;No. Ref;Keterangan;Pihak;Debit;Kredit;Saldo\n"
    "02/01/2026;TRX-001;SETORAN TUNAI;PT MAJU;;1.000.000,00;11.000.000,00\n"
    "03/01/2026;TRX-002;TRSF E-BANKING DB;CV JAYA;250.000,50;;10.749.999,50\n"
    "05/01/2026;TRX-003;TRSF MASUK;PT SENTOSA;;500.000,00;11.249.999,50\n"
)
ID_NUM = {"decimal": ",", "thousands": "."}
RULES = [
    {
        "source_column": "Tanggal",
        "target_field": "transaction_date",
        "transform": {"kind": "date", "format": "%d/%m/%Y"},
    },
    {"source_column": "No. Ref", "target_field": "doc_no", "transform": {"kind": "rename"}},
    {"source_column": "Keterangan", "target_field": "description", "transform": {"kind": "rename"}},
    {"source_column": "Pihak", "target_field": "counterparty", "transform": {"kind": "rename"}},
    {
        "source_column": None,
        "target_field": "amount",
        "transform": {
            "kind": "debit_credit_amount",
            "debit": "Debit",
            "credit": "Kredit",
            **ID_NUM,
        },
    },
    {
        "source_column": None,
        "target_field": "direction",
        "transform": {
            "kind": "debit_credit_direction",
            "debit": "Debit",
            "credit": "Kredit",
            "debit_value": "D",
            "credit_value": "K",
            **ID_NUM,
        },
    },
    {
        "source_column": "Saldo",
        "target_field": "balance",
        "transform": {"kind": "number", **ID_NUM},
    },
]


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setenv("DATABASE_URL", TEST_DB)
    mp.setenv("SEED_API_KEY", KEY)
    mp.setenv("UPLOAD_DIR", str(tmp_path_factory.mktemp("uploads")))
    enqueued: list[str] = []
    mp.setattr(queue, "enqueue_audit", enqueued.append)
    from app.main import app

    with TestClient(app) as c:
        c.enqueued = enqueued
        yield c
    mp.undo()


def sql(query, args=()):
    with psycopg.connect(TEST_DB, row_factory=psycopg.rows.dict_row) as conn:
        return conn.execute(query, args).fetchall()


@pytest.fixture(scope="module")
def bank_template(client):
    tpls = client.get("/templates", headers=H).json()
    return next(t for t in tpls if t["code"] == "bank-statement")


def upload_csv(client, template_id, content=RAW_CSV, name="mutasi.csv"):
    return client.post(
        "/uploads",
        headers=H,
        files={"file": (name, io.BytesIO(content.encode("utf-8")), "text/csv")},
        data={"template_id": template_id},
    )


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_auth_401(client):
    assert client.get("/templates").status_code == 401
    r = client.get("/uploads", headers={"X-API-Key": "nope"})
    assert r.status_code == 401 and r.json() == {"detail": "invalid api key"}


def test_tests_catalogue(client):
    codes = {t["code"]: t["required_roles"] for t in client.get("/tests", headers=H).json()}
    assert {"benford", "duplicates", "gaps"} <= set(codes)


def test_list_and_get_templates(client, bank_template):
    assert bank_template["version"] == 1 and bank_template["field_count"] == 7
    t = client.get(f"/templates/{bank_template['id']}", headers=H).json()
    assert t["roles"]["amount"] == "amount"
    assert next(f["key"] for f in t["fields"]) == "transaction_date"
    assert t["fields"][0]["unique"] is False
    assert client.get(f"/templates/{uuid.uuid4()}", headers=H).status_code == 404


def test_create_template_and_conflict(client):
    code = f"it-{uuid.uuid4().hex[:8]}"
    body = {
        "code": code,
        "name": "IT",
        "roles": {"amount": "amt"},
        "default_tests": ["benford"],
        "fields": [{"key": "amt", "label": "Amount", "data_type": "number"}],
    }
    r = client.post("/templates", headers=H, json=body)
    assert r.status_code == 201, r.text
    assert r.json()["version"] == 1 and r.json()["fields"][0]["key"] == "amt"
    assert client.post("/templates", headers=H, json=body).status_code == 409
    bad = {**body, "code": code + "-b", "default_tests": ["nope"]}
    assert client.post("/templates", headers=H, json=bad).status_code == 400


def test_excel_download(client, bank_template):
    r = client.get(f"/templates/{bank_template['id']}/excel", headers=H)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="bank-statement-v1.xlsx"' in r.headers["content-disposition"]
    assert r.content[:2] == b"PK"


def test_upload_rejects_bad_extension(client, bank_template):
    r = upload_csv(client, bank_template["id"], name="mutasi.txt")
    assert r.status_code == 400


def test_full_flow_raw_csv(client, bank_template):
    # upload
    r = upload_csv(client, bank_template["id"])
    assert r.status_code == 201, r.text
    up = r.json()
    uid = up["id"]
    assert up["status"] == "uploaded" and up["source_kind"] == "raw"
    assert up["headers"] == [
        "Tanggal",
        "No. Ref",
        "Keterangan",
        "Pihak",
        "Debit",
        "Kredit",
        "Saldo",
    ]
    assert len(up["sample_rows"]) == 3 and up["sample_rows"][0]["Tanggal"] == "02/01/2026"
    assert len(up["file_sha256"]) == 64 and up["mapping"] is None and up["validation"] is None
    assert isinstance(up["suggestions"], list)

    # confirm mapping -> validate -> ingest
    r = client.post(
        f"/uploads/{uid}/mapping", headers=H, json={"rules": RULES, "confirmed_by": "it@x"}
    )
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["status"] == "ingested", res
    assert res["row_count"] == 3 and len(res["dataset_sha256"]) == 64
    assert res["validation"]["errors"] == 0

    up = client.get(f"/uploads/{uid}", headers=H).json()
    assert up["status"] == "ingested" and up["dataset_sha256"] == res["dataset_sha256"]
    assert up["mapping"]["id"] == res["mapping_profile_id"]
    assert up["profile"] is not None and len(up["mapping"]["rules"]) == len(RULES)
    assert sql("SELECT count(*) AS n FROM raw_rows WHERE upload_id = %s", (uid,))[0]["n"] == 3

    rows = client.get(f"/uploads/{uid}/rows", headers=H).json()
    assert rows["total"] == 3
    assert rows["rows"][1]["data"] == {
        "transaction_date": "2026-01-03",
        "doc_no": "TRX-002",
        "description": "TRSF E-BANKING DB",
        "counterparty": "CV JAYA",
        "amount": 250000.5,
        "direction": "D",
        "balance": 10749999.5,
    }
    picked = client.get(f"/uploads/{uid}/rows?row_index=2,0", headers=H).json()
    assert [r["row_index"] for r in picked["rows"]] == [0, 2]
    assert client.get(f"/uploads/{uid}/validation", headers=H).json()["attempt"] == 1

    # mapping again after ingest -> 409
    r = client.post(
        f"/uploads/{uid}/mapping", headers=H, json={"rules": RULES, "confirmed_by": "it@x"}
    )
    assert r.status_code == 409

    # enqueue audit
    r = client.post(f"/uploads/{uid}/audit", headers=H, json={})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    assert r.json()["status"] == "queued" and run_id in client.enqueued
    run = client.get(f"/runs/{run_id}", headers=H).json()
    assert run["status"] == "queued" and run["test_codes"] == ["duplicates", "benford", "gaps"]
    assert run["roles"]["amount"] == "amount" and run["summary"] == []
    assert client.get(f"/uploads/{uid}", headers=H).json()["status"] == "processing"
    assert client.post(f"/uploads/{uid}/audit", headers=H).status_code == 409
    runs = client.get(f"/runs?upload_id={uid}", headers=H).json()
    assert [x["id"] for x in runs] == [run_id] and runs[0]["finding_count"] == 0

    # findings + CSV export (finding inserted as the worker would)
    sql(
        "INSERT INTO audit_findings (run_id, test_code, severity, summary, row_refs, data)"
        " VALUES (%s, 'duplicates', 'warning', 'dup', '[0, 2]', '{\"k\": 1}') RETURNING id",
        (run_id,),
    )
    f = client.get(f"/runs/{run_id}/findings", headers=H).json()
    assert f[0]["row_refs"] == [0, 2]
    csv_r = client.get(f"/runs/{run_id}/findings.csv", headers=H)
    assert csv_r.headers["content-type"].startswith("text/csv")
    assert csv_r.text.splitlines()[0] == "id,test_code,severity,summary,row_refs,data"
    assert ",duplicates,warning,dup,0;2," in csv_r.text.splitlines()[1]
    run = client.get(f"/runs/{run_id}", headers=H).json()
    assert run["summary"] == [
        {"test_code": "duplicates", "count": 1, "by_severity": {"warning": 1}}
    ]

    # audit trail
    log = client.get(f"/audit-log?upload_id={uid}", headers=H).json()
    actions = [e["action"] for e in log]
    assert actions == [
        "upload.create",
        "mapping.confirm",
        "validation.run",
        "ingest",
        "audit.enqueue",
    ]
    ingest_entry = log[3]
    assert ingest_entry["result"]["dataset_sha256"] == res["dataset_sha256"]
    assert ingest_entry["result"]["file_sha256"] == up["file_sha256"]


def test_validation_errors_keep_status_mapping(client, bank_template):
    bad = RAW_CSV.replace("03/01/2026", "31/13/2026")
    uid = upload_csv(client, bank_template["id"], content=bad).json()["id"]
    r = client.post(
        f"/uploads/{uid}/mapping", headers=H, json={"rules": RULES, "confirmed_by": "it@x"}
    )
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["status"] == "mapping" and res["validation"]["errors"] >= 1
    assert res["dataset_sha256"] is None
    assert sql("SELECT count(*) AS n FROM raw_rows WHERE upload_id = %s", (uid,))[0]["n"] == 0
    assert client.post(f"/uploads/{uid}/audit", headers=H).status_code == 409
    # full issue list is kept for the client to fix the mapping
    v = client.get(f"/uploads/{uid}/validation", headers=H).json()
    assert v["attempt"] == 1 and any(i["field"] == "transaction_date" for i in v["issues"])


def test_bad_rule_400_logged_as_rejected(client, bank_template):
    uid = upload_csv(client, bank_template["id"]).json()["id"]
    rules = [{**RULES[0], "source_column": "Nope"}] + RULES[1:]
    r = client.post(
        f"/uploads/{uid}/mapping", headers=H, json={"rules": rules, "confirmed_by": "it@x"}
    )
    assert r.status_code == 400
    log = client.get(f"/audit-log?upload_id={uid}", headers=H).json()
    assert [e["action"] for e in log] == ["upload.create", "mapping.confirm"]
    assert log[1]["result"]["status"] == "rejected"
    assert (
        sql(
            "SELECT count(*) AS n FROM mapping_profiles p JOIN uploads u"
            " ON u.mapping_profile_id = p.id WHERE u.id = %s",
            (uid,),
        )[0]["n"]
        == 0
    )


def test_tampered_file_fails_but_confirmation_is_durable(client, bank_template):
    uid = upload_csv(client, bank_template["id"]).json()["id"]
    path = Path(sql("SELECT file_path FROM uploads WHERE id = %s", (uid,))[0]["file_path"])
    path.chmod(0o644)
    path.write_text(RAW_CSV.replace("1.000.000,00", "9.000.000,00"), encoding="utf-8")
    r = client.post(
        f"/uploads/{uid}/mapping", headers=H, json={"rules": RULES, "confirmed_by": "it@x"}
    )
    assert r.status_code == 500 and "integrity check failed" in r.json()["detail"]
    log = client.get(f"/audit-log?upload_id={uid}", headers=H).json()
    assert [e["action"] for e in log] == ["upload.create", "mapping.confirm", "validation.run"]
    assert log[2]["result"]["status"] == "failed"
    up = client.get(f"/uploads/{uid}", headers=H).json()
    assert up["status"] == "mapping" and up["mapping"] is not None  # decision persisted
    assert sql("SELECT count(*) AS n FROM raw_rows WHERE upload_id = %s", (uid,))[0]["n"] == 0


def test_tenant_isolation(client, bank_template):
    uid = upload_csv(client, bank_template["id"]).json()["id"]
    other_key = f"other-{uuid.uuid4().hex}"
    with psycopg.connect(TEST_DB) as conn:
        conn.execute(
            "INSERT INTO tenants (id, name, api_key_hash) VALUES (%s, 'other', %s)",
            (uuid.uuid4(), db.hash_api_key(other_key)),
        )
    oh = {"X-API-Key": other_key}
    assert client.get(f"/uploads/{uid}", headers=oh).status_code == 404
    assert client.get("/uploads", headers=oh).json() == []
    assert client.get(f"/audit-log?upload_id={uid}", headers=oh).json() == []
    # global templates are visible to every tenant
    assert any(t["code"] == "bank-statement" for t in client.get("/templates", headers=oh).json())
