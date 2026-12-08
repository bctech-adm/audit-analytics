"""End-to-end API tests against a real Postgres (skipped unless TEST_DATABASE_URL is set).

Data accumulates across runs (raw_rows/audit_log are append-only), so every test
works on fresh uploads / unique codes and never assumes an empty DB.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import uuid
import zipfile
from datetime import date
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db, queue
from app.routes.engagements import screening_params

TEST_DB = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")

APP_DB_PASSWORD = "it-app-pass"
APP_DB = (
    psycopg.conninfo.make_conninfo(TEST_DB, user="audit_app", password=APP_DB_PASSWORD)
    if TEST_DB
    else None
)

KEY = "it-api-key"
H = {"X-API-Key": KEY}
ADMIN_EMAIL = "it-admin@demo.local"
ADMIN_PASSWORD = "it-admin-pass"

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
    # startup migrates as the owner, every request then runs as the non-owner role
    mp.setenv("MIGRATION_DATABASE_URL", TEST_DB)
    mp.setenv("APP_DB_PASSWORD", APP_DB_PASSWORD)
    mp.setenv("DATABASE_URL", APP_DB)
    mp.setenv("SEED_API_KEY", KEY)
    mp.setenv("SEED_ADMIN_EMAIL", ADMIN_EMAIL)
    mp.setenv("SEED_ADMIN_PASSWORD", ADMIN_PASSWORD)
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
    # a failed mapping is not offered to the next upload of the same shape
    profile = upload_csv(client, bank_template["id"]).json()["profile"]
    assert profile is None or profile["id"] != res["mapping_profile_id"]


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


JE_FIX = Path(__file__).resolve().parents[3] / "scripts" / "fixtures" / "je"


def _ingest_with_suggestions(client, template_id, path: Path, engagement_id) -> dict:
    r = client.post(
        "/uploads",
        headers=H,
        files={"file": (path.name, path.read_bytes(), "text/csv")},
        data={"template_id": template_id, "engagement_id": engagement_id},
    )
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["engagement_id"] == engagement_id
    rules = [
        {"source_column": s["source_column"], "target_field": s["target_field"],
         "transform": s["transform"]}
        for s in up["suggestions"] if s["target_field"]
    ]  # fmt: skip
    r = client.post(
        f"/uploads/{up['id']}/mapping", headers=H, json={"rules": rules, "confirmed_by": "it@x"}
    )
    assert r.status_code == 200 and r.json()["status"] == "ingested", r.text
    return {**r.json(), "upload_id": up["id"]}


def test_je_engagement_flow_and_kkp_export(client):
    from audit_engine import run_audit
    from audit_engine.frames import build_frame

    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post(
        "/engagements",
        headers=H,
        json={
            "client_name": "PT Maju Bersama (fiktif)",
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "overall_materiality": 2_000_000_000,
            "performance_materiality": 1_500_000_000,
            "screening_params": {
                "estimate_prefixes": ["1209", "2301"],
                "unusual_users": ["dir01", "itadmin"],
                "round_multiple": 100_000_000,
            },
        },
    )
    assert r.status_code == 201, r.text
    eng = r.json()
    eid = eng["id"]
    assert eng["balance_date"] == "2026-12-31"
    eff = eng["effective_screening_params"]
    assert (eff["window_start"], eff["window_end"]) == ("2026-12-28", "2027-01-15")
    assert client.post("/engagements", headers=H, json={"client_name": "x",
        "period_start": "2026-01-01", "period_end": "2026-12-31",
        "screening_params": {"bogus": 1}}).status_code == 400  # fmt: skip
    r = client.patch(f"/engagements/{eid}", headers=H,
                     json={"screening_params": {"account_categories": {"laba": ["3"]}}})  # fmt: skip
    assert r.status_code == 400

    tb = _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    gl = _ingest_with_suggestions(
        client, tpls["general-ledger"]["id"], JE_FIX / "gl_maju_bersama.csv", eid
    )
    assert gl["row_count"] == 26 and tb["row_count"] == 16

    bad = {"params": {"contra_accounts": {"account_categories": {"kas": "1101"}}}}
    r = client.post(f"/uploads/{gl['upload_id']}/audit", headers=H, json=bad)
    assert r.status_code == 400
    r = client.post(f"/uploads/{gl['upload_id']}/audit", headers=H, json={})
    assert r.status_code == 202, r.text
    run_id = r.json()["run_id"]
    run = sql("SELECT * FROM audit_runs WHERE id = %s", (run_id,))[0]
    assert run["test_codes"] == [
        "je_balance",
        "je_risk_screening",
        "gl_running_balance",
        "tb_rollforward",
        "contra_accounts",
    ]
    assert run["datasets"]["tb"]["upload_id"] == tb["upload_id"]
    assert run["datasets"]["tb"]["dataset_sha256"] == tb["dataset_sha256"]
    p = run["params"]["je_risk_screening"]
    contra = run["params"]["contra_accounts"]
    assert contra["contra_max_journals"] == p["contra_max_journals"] == 3
    assert p["performance_materiality"] == 1_500_000_000 and p["unusual_users"] == [
        "dir01",
        "itadmin",
    ]

    # PATCH is logged with before/after; the queued run keeps its pinned params
    r = client.patch(f"/engagements/{eid}", headers=H, json={"performance_materiality": 1e9})
    assert r.status_code == 200 and float(r.json()["performance_materiality"]) == 1e9
    log = sql("SELECT result FROM audit_log WHERE action = 'engagement.update'"
              " AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert float(log[-1]["result"]["before"]["performance_materiality"]) == 1.5e9

    # simulate the worker in-process, then export the KKP
    def frame(upload_id):
        tpl = sql("SELECT template_id FROM uploads WHERE id = %s", (upload_id,))[0]
        fields = sql("SELECT key, data_type FROM template_fields WHERE template_id = %s"
                     " ORDER BY ord", (tpl["template_id"],))  # fmt: skip
        rows = sql("SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
                   (upload_id,))  # fmt: skip
        return build_frame(rows, fields)

    res = run_audit(frame(gl["upload_id"]), run["roles"], run["test_codes"], run["params"],
                    {"tb": (frame(tb["upload_id"]), run["datasets"]["tb"]["roles"])})  # fmt: skip
    with psycopg.connect(TEST_DB) as conn:
        for tr in res.results:
            for f in tr.findings:
                conn.execute(
                    "INSERT INTO audit_findings (run_id, test_code, severity, summary, row_refs,"
                    " data) VALUES (%s,%s,%s,%s,%s,%s)",
                    (run_id, tr.test_code, f.severity.value, f.summary,
                     psycopg.types.json.Jsonb(f.row_refs), psycopg.types.json.Jsonb(f.data)),
                )  # fmt: skip
        conn.execute(
            "UPDATE audit_runs SET status = 'done', dataset_sha256 = %s WHERE id = %s",
            (gl["dataset_sha256"], run_id),
        )

    ov = client.get(f"/engagements/{eid}/overview", headers=H).json()
    assert ov["latest_run"]["id"] == run_id
    assert ov["summaries"]["je_risk_screening"]["data"]["flagged_journals"] == 7
    assert ov["summaries"]["tb_rollforward"]["data"]["exception_count"] == 0
    assert ov["summaries"]["contra_accounts"]["data"]["pair_count"] == 11
    assert {u["template_code"] for u in ov["uploads"]} == {"general-ledger", "trial-balance"}

    x = client.get(f"/runs/{run_id}/kkp.xlsx", headers=H)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(x.content))
    assert wb["JE-0"]["B4"].value == "PT Maju Bersama (fiktif)"
    assert wb["JE-0"]["B22"].value == gl["dataset_sha256"]
    assert sql("SELECT count(*) AS n FROM audit_log WHERE run_id = %s AND action = 'report.export'",
               (run_id,))[0]["n"] == 1  # fmt: skip

    # --- phase 2: working paper (JE-4/JE-6/sign-off), insert-only versions ---
    def add(kind, data, ref=None, status=201):
        r = client.post(
            f"/engagements/{eid}/workpaper",
            headers=H,
            json={"kind": kind, "ref": ref, "data": data, "author": "A. Santoso"},
        )
        assert r.status_code == status, r.text
        return r.json()

    ticks = {"A": "✓", "B": "✗", "C": "✗", "D": "✓", "E": "✓"}
    t = add("je_test", {"attributes": ticks, "reversal": "Tidak"}, "SJ-0988")
    assert (
        t["data"]["snapshot"]["value"] == 1_750_000_000
        and t["data"]["snapshot"]["run_id"] == run_id
    )
    add("je_test", {"attributes": {}}, "XX-404", status=400)
    add("je_test", {"attributes": {"A": "maybe"}}, "SJ-0988", status=400)
    f1 = add(
        "finding", {"description": "Pisah batas", "category": "Salah saji", "misstatement": 1.75e9}
    )
    f2 = add("finding", {"description": "Indikasi", "category": "Indikasi kecurangan"})
    assert (f1["ref"], f2["ref"]) == ("1", "2")
    add("memo", {"scope": "Seluruh jurnal FY2026", "conclusion": "Lihat JE-6"})

    # --- A1: multi-level sign-off (role-gated, ordered, one column per user) ---
    st_id, st = _user(client, "staff")
    se_id, se = _user(client, "senior")
    pa_id, pa = _user(client, "partner")
    r = client.put(
        f"/engagements/{eid}/members", headers=H, json={"user_ids": [st_id, se_id, pa_id]}
    )
    assert r.status_code == 200, r.text

    def sign(ref, who, status=201):
        r = client.post(f"/engagements/{eid}/workpaper", headers=who,
                        json={"kind": "signoff", "ref": ref, "data": {}})  # fmt: skip
        assert r.status_code == status, r.text
        return r.json()

    add("signoff", {}, "prepared", status=403)  # API key cannot sign
    sign("partner", pa, 409)  # nothing prepared / reviewed yet
    sign("prepared", st)
    sign("senior", st, 403)  # staff role too low
    sign("partner", pa, 409)  # not reviewed yet
    rev = sign("senior", se)
    assert rev["data"]["level"] == "reviewed" and rev["data"]["user_id"] == se_id
    assert rev["data"]["name"].startswith("senior ") and rev["author"] == rev["data"]["name"]

    # --- A2: review notes block approval until closed; replies form the thread ---
    def note(who, data, ref=None, status=201):
        r = client.post(f"/engagements/{eid}/workpaper", headers=who,
                        json={"kind": "review_note", "ref": ref, "data": data})  # fmt: skip
        assert r.status_code == status, r.text
        return r.json()

    add("review_note", {"target_ref": "je4", "text": "x"}, status=403)  # API key cannot
    n = note(se, {"target_ref": "je4", "text": "Lampirkan faktur SJ-0988"})
    assert n["ref"] == "1" and n["data"]["opened_by"] == se_id
    note(st, {"target_ref": "je4", "text": "x"}, ref="9", status=404)
    sign("partner", pa, 409)  # open note
    note(st, {"target_ref": "je0", "text": "Faktur dilampirkan", "status": "answered"}, ref="1")
    note(st, {"target_ref": "je4", "text": "Selesai", "status": "closed"}, ref="1", status=403)
    sign("partner", pa, 409)  # answered is not closed
    note(se, {"target_ref": "je4", "text": "OK", "status": "closed"}, ref="1")
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    (rn,) = w["entries"]["review_note"]
    assert rn["data"]["status"] == "closed" and rn["data"]["target_ref"] == "je4"
    assert [v["data"]["status"] for v in rn["thread"]] == ["open", "answered", "closed"]
    assert w["summary"]["notes_open"] == 0
    assert not any(e["stale"] for e in w["entries"]["signoff"])  # notes do not stale sign-offs
    sign("partner", pa)
    sign("eqr", pa, 409)  # same user, second column
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    assert w["summary"]["je_exceptions"] == 1 and w["summary"]["fraud_indications"] == 1
    assert w["entries"]["je_test"][0]["result"] == "Pengecualian"
    assert [(e["ref"], e["stale"]) for e in w["entries"]["signoff"]] == [
        ("partner", False), ("prepared", False), ("senior", False)
    ]  # fmt: skip

    add("je_test", {"attributes": {k: "✓" for k in "ABCDE"}}, "SJ-0988")  # new version
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    assert w["entries"]["je_test"][0]["result"] == "Memuaskan"
    assert all(e["stale"] for e in w["entries"]["signoff"])  # changed after sign-off
    sign("partner", pa, 409)  # approval needs fresh lower levels again
    hist = client.get(
        f"/engagements/{eid}/workpaper/history?kind=je_test&ref=SJ-0988", headers=H
    ).json()
    assert len(hist) == 2 and hist[1]["data"]["attributes"]["B"] == "✗"
    with pytest.raises(psycopg.errors.RaiseException):
        sql("UPDATE wp_entries SET author = 'x' WHERE engagement_id = %s", (eid,))
    assert sql("SELECT count(*) AS n FROM audit_log WHERE action = 'workpaper.je_test'"
               " AND params->>'engagement_id' = %s", (eid,))[0]["n"] == 2  # fmt: skip

    # JE-1: fixed aspects only, part of the signed paper
    add("je1", {"description": "Maker = checker tidak diblokir", "weakness": "Ya"}, "7")
    r = client.post(f"/engagements/{eid}/workpaper", headers=H,
                    json={"kind": "je1", "ref": "14", "data": {}})  # fmt: skip
    assert r.status_code == 400
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    assert len(w["je1_aspects"]) == 13 and w["entries"]["je1"][0]["ref"] == "7"

    wb = load_workbook(io.BytesIO(client.get(f"/runs/{run_id}/kkp.xlsx", headers=H).content))
    je4 = wb["JE-4"]
    r = next(r for r in range(10, 30) if je4.cell(r, 2).value == "SJ-0988")
    assert [je4.cell(r, k).value for k in range(10, 15)] == ["✓"] * 5
    assert (
        wb["JE-6"]["D10"].value == "Indikasi" and wb["JE-0"]["B13"].value == "Seluruh jurnal FY2026"
    )
    je0 = wb["JE-0"]
    assert je0["B42"].value.startswith("staff ") and "kedaluwarsa" in je0["B42"].value
    assert je0["B45"].value.startswith("partner ") and je0["C45"].value
    assert je0["B43"].value.startswith("senior ") and je0["B44"].value is None
    assert wb["JE-1"]["F11"].value == "Ya" and wb["JE-1"]["C5"].value is None


GL_NO_JOURNAL = (
    "BUKU BESAR;;;;;\nPT CONTOH;;;;;\n"
    "Tanggal;No Akun;Nama Akun;Keterangan;Debit;Kredit\n"
    ";1101;Kas;Saldo Awal;;\n"
    "03/01/2024;1101;Kas;Setor modal;1.000,50;0\n"
    "03/01/2024;3101;Modal;Setor modal;0;1.000,50\n"
)


def test_layout_and_derived_journal_numbers(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = upload_csv(client, tpls["general-ledger"]["id"], content=GL_NO_JOURNAL, name="gl.csv")
    assert r.status_code == 201, r.text
    up = r.json()
    uid = up["id"]
    assert up["layout"]["header_row"] == 3
    assert up["file_preview"]["kept_rows"] == 2
    assert up["file_preview"]["excluded"]["by_reason"] == {"blank": 1}

    # human correction: wrong header, then back; each change is logged
    def layout(**body):
        return client.post(f"/uploads/{uid}/layout", headers=H, json={"sheet": "", **body})

    assert layout(header_row=99).status_code == 400
    assert layout(skip=[{"kind": "zz"}]).status_code == 400
    assert layout(header_row=1).json()["headers"][0] == "BUKU BESAR"
    up = layout(header_row=3).json()
    assert up["file_preview"]["excluded"]["count"] == 1

    option = up["journal_options"][0]
    assert (option["journals"], option["unbalanced"]) == (1, 0)
    rules = [
        {k: s[k] for k in ("source_column", "target_field", "transform")}
        for s in up["suggestions"]
        if s["target_field"]
    ]
    bad = {**option["rule"], "transform": {**option["rule"]["transform"], "columns": ["zz"]}}
    url = f"/uploads/{uid}/mapping"
    body = {"rules": [*rules, bad], "confirmed_by": "it@x"}
    assert client.post(url, headers=H, json=body).status_code == 400
    body["rules"] = [*rules, option["rule"]]
    res = client.post(url, headers=H, json=body).json()
    assert res["status"] == "ingested" and res["row_count"] == 2
    assert [i["field"] for i in res["validation"]["issues"]] == ["journal_no"]
    rows = client.get(f"/uploads/{uid}/rows", headers=H).json()["rows"]
    assert {r["data"]["journal_no"] for r in rows} == {"AUTO-00001"}
    assert "balance" in rows[0]["data"]  # latest GL template (v2)

    log = client.get(f"/audit-log?upload_id={uid}", headers=H).json()
    assert [e["action"] for e in log].count("layout.update") == 2
    ingested = next(e for e in log if e["action"] == "ingest")["result"]
    assert ingested["excluded"] == {"count": 1, "by_reason": {"blank": 1}, "rows": [4]}
    assert ingested["layout"]["header_row"] == 3
    # frozen once ingested, in the API and in the DB
    assert layout(header_row=1).status_code == 409
    with pytest.raises(psycopg.errors.RaiseException):
        sql("UPDATE uploads SET layout = NULL WHERE id = %s RETURNING id", (uid,))


# ledger sorted per account: each journal's debit and credit lines are far apart
GL_PER_ACCOUNT = "Tanggal;No Akun;Nama Akun;Keterangan;Debit;Kredit\n" + "".join(
    f"{d:02d}/01/2024;{acc};{name};Setor {d};{dr};{cr}\n"
    for acc, name, dr, cr in (("1101", "Kas", "100", "0"), ("3101", "Modal", "0", "100"))
    for d in range(1, 13)
)


def test_poor_journal_option_needs_acceptance_and_is_logged(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    up = upload_csv(client, tpls["general-ledger"]["id"], content=GL_PER_ACCOUNT, name="gl.csv")
    up = up.json()
    uid, options = up["id"], {o["method"]: o for o in up["journal_options"]}
    assert (options["group"]["unbalanced"], options["balance_run"]["unbalanced"]) == (0, 24)
    rules = [
        {k: s[k] for k in ("source_column", "target_field", "transform")}
        for s in up["suggestions"]
        if s["target_field"]
    ]
    url = f"/uploads/{uid}/mapping"
    body = {"rules": [*rules, options["balance_run"]["rule"]], "confirmed_by": "it@x"}
    r = client.post(url, headers=H, json=body)
    assert r.status_code == 400 and "accept_poor_journal" in r.text
    res = client.post(url, headers=H, json={**body, "accept_poor_journal": True}).json()
    assert res["status"] == "ingested"

    log = client.get(f"/audit-log?upload_id={uid}", headers=H).json()
    confirms = [e for e in log if e["action"] == "mapping.confirm"]
    assert [e["result"].get("status") for e in confirms] == ["rejected", None]
    journal = confirms[1]["params"]["journal"]
    assert journal["method"] == "balance_run" and journal["unbalanced"] == 24
    assert (journal["suggested_unbalanced"], journal["poor"], journal["accepted_poor"]) == (
        0,
        True,
        True,
    )


def test_results_export_and_pdf_upload(client):
    import sys
    import tempfile

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine" / "tests"))
    from test_mapping_pdf import ledger_pages, make_pdf

    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    with tempfile.TemporaryDirectory() as d:
        content = make_pdf(Path(d) / "gl.pdf", ledger_pages()).read_bytes()
        scan = make_pdf(Path(d) / "scan.pdf", [[]]).read_bytes()

    def upload(name, data):
        return client.post(
            "/uploads",
            headers=H,
            files={"file": (name, data, "application/pdf")},
            data={"template_id": tpls["general-ledger"]["id"]},
        )

    r = upload("scan.pdf", scan)
    assert r.status_code == 400 and "scan" in r.json()["detail"]
    r = upload("gl.pdf", content)
    assert r.status_code == 201, r.text
    up = r.json()
    rules = [
        {k: s[k] for k in ("source_column", "target_field", "transform")}
        for s in up["suggestions"]
        if s["target_field"]
    ]
    body = {"rules": rules, "confirmed_by": "it@x"}
    res = client.post(f"/uploads/{up['id']}/mapping", headers=H, json=body).json()
    assert (res["status"], res["row_count"]) == ("ingested", 4), res
    note = res["validation"]["issues"][-1]
    assert note["severity"] == "warning" and "Debit 1,250,000.50" in note["message"]

    run_id = client.post(f"/uploads/{up['id']}/audit", headers=H).json()["run_id"]
    assert client.get(f"/runs/{run_id}/results.xlsx", headers=H).status_code == 409  # queued
    with psycopg.connect(TEST_DB) as conn:  # the worker is not part of these tests
        conn.execute(
            "UPDATE audit_runs SET status = 'done', dataset_sha256 = %s WHERE id = %s",
            (res["dataset_sha256"], run_id),
        )
    r = client.get(f"/runs/{run_id}/results.xlsx", headers=H)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    log = client.get(f"/audit-log?run_id={run_id}", headers=H).json()
    assert log[-1]["action"] == "report.export"


def test_account_map_suggest_confirm_and_reuse(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}

    def engagement(name, year):
        r = client.post("/engagements", headers=H, json={
            "client_name": name, "period_start": f"{year}-01-01", "period_end": f"{year}-12-31",
        })  # fmt: skip
        assert r.status_code == 201, r.text
        eid = r.json()["id"]
        _ingest_with_suggestions(
            client, tpls["general-ledger"]["id"], JE_FIX / "gl_maju_bersama.csv", eid
        )
        return eid

    client_name = f"PT Peta Akun {uuid.uuid4().hex[:6]}"  # unique: data persists across runs
    eid = engagement(client_name, 2025)
    m = client.get(f"/engagements/{eid}/account-map", headers=H).json()
    acc = {a["account"]: a for a in m["accounts"]}
    assert len(acc) == 15 and m["previous_engagement"] is None  # GL accounts (3101 only in TB)
    assert acc["1201"]["suggestion"] | {} == {**acc["1201"]["suggestion"],
        "category": "piutang_usaha", "confidence": "tinggi", "source": "kamus"}  # fmt: skip
    assert acc["1201"]["journals"] == 5 and acc["1201"]["confirmed"] is None
    assert {r["debit"] for r in m["rules"]} >= {"pendapatan_usaha", "beban_usaha"}

    amap = {a: x["suggestion"]["category"] for a, x in acc.items() if x["suggestion"]["category"]}
    amap["2401"] = "diterima_dimuka"
    off = [{"debit": "kas_bank", "credit": "hpp", "reason": "contoh"}]
    put = client.put(
        f"/engagements/{eid}/account-map",
        headers=H,
        json={"account_map": amap, "disabled_rules": off, "confirmed_by": "auditor"},
    )
    assert put.status_code == 200, put.text
    assert {a["account"]: a["confirmed"] for a in put.json()["accounts"]} == amap
    assert next(r for r in put.json()["rules"] if not r["enabled"])["disabled_reason"] == "contoh"
    log = sql("SELECT params, result FROM audit_log WHERE action = 'account_map.confirm'"
              " AND params->>'engagement_id' = %s", (eid,))[-1]  # fmt: skip
    assert log["params"]["confirmed_by"] == "auditor"
    assert log["params"]["gl_dataset_sha256"] and log["params"]["previous_engagement_id"] is None
    d = {x["account"]: x for x in log["result"]["decisions"]}
    assert (
        len(d) == len(amap) and d["2401"]["new"] == "diterima_dimuka" and d["2401"]["old"] is None
    )
    assert log["result"]["accepted_suggestions"]["kamus"] + log["result"][
        "overridden_suggestions"] == len(amap)  # fmt: skip
    for bad in (
        {"account_map": {"1101": "kas"}},
        {"account_map": amap, "disabled_rules": [{"debit": "kas_bank", "credit": "hpp"}]},
    ):
        r = client.put(f"/engagements/{eid}/account-map", headers=H,
                       json={**bad, "confirmed_by": "auditor"})  # fmt: skip
        assert r.status_code == 400
    r = client.put(f"/engagements/{eid}/account-map", headers=H,
                   json={"account_map": amap, "confirmed_by": "  "})  # fmt: skip
    assert r.status_code == 400  # API-key callers must name the confirmer

    # the map changes only through the confirm endpoint, never via PATCH or run overrides
    sp = client.get(f"/engagements/{eid}", headers=H).json()["screening_params"]
    r = client.patch(f"/engagements/{eid}", headers=H,
                     json={"screening_params": {**sp, "account_map": {}}})  # fmt: skip
    assert r.status_code == 400
    r = client.patch(f"/engagements/{eid}", headers=H,
                     json={"screening_params": {**sp, "round_multiple": 7}})  # fmt: skip
    assert r.status_code == 200 and r.json()["screening_params"]["account_map"] == amap

    # the run pins the confirmed map and the Indonesian rule set
    gl = sql("SELECT id FROM uploads WHERE engagement_id = %s", (eid,))[0]["id"]
    r = client.post(f"/uploads/{gl}/audit", headers=H,
                    json={"params": {"contra_accounts": {"disabled_rules": []}}})  # fmt: skip
    assert r.status_code == 400
    run_id = client.post(f"/uploads/{gl}/audit", headers=H, json={}).json()["run_id"]
    p = sql("SELECT params FROM audit_runs WHERE id = %s", (run_id,))[0]["params"]
    for code in ("je_risk_screening", "contra_accounts"):
        assert p[code]["contra_rule_set"] == "id-1" and p[code]["account_map"] == amap
        assert p[code]["disabled_rules"] == off

    # next year, same client written differently: the confirmed map is suggested again
    nxt = engagement(f"  {client_name.lower()} ", 2026)
    m = client.get(f"/engagements/{nxt}/account-map", headers=H).json()
    assert m["previous_engagement"]["id"] == eid
    s = {a["account"]: a["suggestion"] for a in m["accounts"]}
    assert s["2401"]["category"] == "diterima_dimuka"
    assert s["2401"]["source"] == "penugasan sebelumnya"

    # an earlier period is preferred; without one, the nearest later period is used
    client.put(f"/engagements/{nxt}/account-map", headers=H,
               json={"account_map": {"1101": "kas_bank"}, "confirmed_by": "auditor"})  # fmt: skip
    old = engagement(client_name, 2024)
    assert client.get(f"/engagements/{old}/account-map", headers=H).json()[
        "previous_engagement"]["id"] == eid  # fmt: skip
    m = client.get(f"/engagements/{engagement(client_name, 2027)}/account-map", headers=H)
    assert m.json()["previous_engagement"]["id"] == nxt


def test_fs_lines_suggest_confirm_and_reuse(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    client_name = f"PT Pos LK {uuid.uuid4().hex[:6]}"

    def engagement(year):
        r = client.post("/engagements", headers=H, json={
            "client_name": client_name, "period_start": f"{year}-01-01",
            "period_end": f"{year}-12-31",
        })  # fmt: skip
        eid = r.json()["id"]
        for code, f in (("general-ledger", "gl_maju_bersama.csv"),
                        ("trial-balance", "tb_maju_bersama.csv")):  # fmt: skip
            _ingest_with_suggestions(client, tpls[code]["id"], JE_FIX / f, eid)
        return eid

    eid = engagement(2025)
    m = client.get(f"/engagements/{eid}/account-map", headers=H).json()
    assert m["fs_line_set"] == "sak-1" and m["tb_upload_id"]
    assert {x["key"] for x in m["fs_lines"]} >= {"kas_setara_kas", "aset_tetap", "beban_umum"}
    acc = {a["account"]: a for a in m["accounts"]}
    assert acc["3101"]["journals"] == 0  # only in the TB, still gets a line
    assert acc["1509"]["fs_suggestion"]["fs_line"] == "aset_tetap"  # accumulated dep. nets
    assert acc["1101"]["fs_suggestion"] | {} == {**acc["1101"]["fs_suggestion"],
        "fs_line": "kas_setara_kas", "source": "kamus"}  # fmt: skip
    assert acc["1101"]["fs_confirmed"] is None

    amap = {a: x["suggestion"]["category"] for a, x in acc.items() if x["suggestion"]["category"]}
    fs_map = {a: x["fs_suggestion"]["fs_line"] for a, x in acc.items()
              if x["fs_suggestion"]["fs_line"]}  # fmt: skip
    fs_map["2301"] = "beban_akrual"  # auditor overrides one suggestion
    r = client.put(f"/engagements/{eid}/account-map", headers=H, json={
        "account_map": amap, "fs_map": {**fs_map, "1101": "kas"}, "confirmed_by": "auditor",
    })  # fmt: skip
    assert r.status_code == 400 and "fs_map" in r.text
    r = client.put(f"/engagements/{eid}/account-map", headers=H, json={
        "account_map": amap, "fs_map": fs_map, "confirmed_by": "auditor",
    })  # fmt: skip
    assert r.status_code == 200, r.text
    assert {a["account"]: a["fs_confirmed"] for a in r.json()["accounts"]} == fs_map
    log = sql("SELECT params, result FROM audit_log WHERE action = 'account_map.confirm'"
              " AND params->>'engagement_id' = %s", (eid,))[-1]  # fmt: skip
    assert log["params"]["fs_line_set"] == "sak-1" and log["params"]["fs_map"] == fs_map
    assert log["params"]["tb_dataset_sha256"]
    fs = log["result"]["fs"]
    assert sorted(fs["added"]) == sorted(fs_map) and fs["overridden_suggestions"] >= 1
    d = {x["account"]: x for x in fs["decisions"]}
    assert d["2301"]["new"] == "beban_akrual" and d["2301"]["suggested"] != "beban_akrual"
    assert client.get(f"/engagements/{eid}", headers=H).json()["fs_grouping"] == {
        "fs_line_set": "sak-1", "fs_map": fs_map}  # fmt: skip

    # omitting fs_map keeps the confirmed lines; PATCH cannot touch them
    r = client.put(f"/engagements/{eid}/account-map", headers=H,
                   json={"account_map": amap, "confirmed_by": "auditor"})  # fmt: skip
    assert r.status_code == 200 and r.json()["accounts"][0]["fs_confirmed"]
    r = client.patch(f"/engagements/{eid}", headers=H, json={"fs_grouping": {}})
    assert client.get(f"/engagements/{eid}", headers=H).json()["fs_grouping"]["fs_map"] == fs_map

    # next period: the confirmed lines are suggested again
    m = client.get(f"/engagements/{engagement(2026)}/account-map", headers=H).json()
    s = {a["account"]: a["fs_suggestion"] for a in m["accounts"]}
    assert s["2301"]["fs_line"] == "beban_akrual"
    assert s["2301"]["source"] == "penugasan sebelumnya"


def test_adjustments_and_adjusted_tb(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={
        "client_name": f"PT AJE {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    })  # fmt: skip
    eid = r.json()["id"]
    url = f"/engagements/{eid}/workpaper"

    def post(data, ref=None):
        return client.post(url, headers=H, json={"kind": "adjustment", "ref": ref, "data": data,
                                                 "author": "auditor"})  # fmt: skip

    aje = {"type": "AJE", "reason": "Tambahan cadangan piutang",
           "lines": [{"account": "4101", "debit": 100000}, {"account": "1209", "credit": 100000}]}  # fmt: skip
    assert post(aje).status_code == 409  # no TB yet
    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    tb = client.get(f"/engagements/{eid}/adjusted-tb", headers=H).json()
    base = {x["account"]: x for x in tb["rows"]}
    assert tb["tb_dataset_sha256"] and tb["totals"]["aje"] == 0
    assert tb["totals"]["adjusted"] == tb["totals"]["unadjusted"]

    bad = {**aje, "lines": [{"account": "4101", "debit": 100000}, {"account": "1209", "credit": 1}]}
    assert post(bad).status_code == 400
    r = post({**aje, "lines": [aje["lines"][0], {"account": "9999", "credit": 100000}]})
    assert r.status_code == 400 and "9999" in r.text
    assert post({**aje, "finding_ref": "42"}).status_code == 400
    r = post(aje)
    assert r.status_code == 201 and r.json()["ref"] == "AJE-1"
    assert r.json()["data"]["tb_upload_id"] == tb["tb_upload_id"]
    rje = {"type": "RJE", "reason": "Reklas uang muka",
           "lines": [{"account": "2401", "debit": 50000}, {"account": "2101", "credit": 50000}]}  # fmt: skip
    assert post(rje).json()["ref"] == "RJE-1"
    paje = {"type": "PAJE", "reason": "Di bawah batas trivial",
            "lines": [{"account": "1101", "debit": 10}, {"account": "4101", "credit": 10}]}  # fmt: skip
    assert post(paje).json()["ref"] == "PAJE-1"
    assert post({**aje, "type": "RJE"}, ref="AJE-1").status_code == 400  # type is fixed

    tb = client.get(f"/engagements/{eid}/adjusted-tb", headers=H).json()
    rows = {x["account"]: x for x in tb["rows"]}
    assert rows["4101"]["adjusted"] == base["4101"]["unadjusted"] + 100000
    assert rows["1209"]["adjusted"] == base["1209"]["unadjusted"] - 100000
    assert rows["2401"]["rje"] == 50000 and rows["1101"]["paje"] == 10
    assert rows["1101"]["adjusted"] == base["1101"]["unadjusted"]  # passed: not posted
    assert tb["totals"]["adjusted"] == tb["totals"]["unadjusted"]
    assert tb["entries_on_other_tb"] == []

    # removing an entry = a new version; the TB rows in raw_rows never change
    r = post({**aje, "deleted": True}, ref="AJE-1")
    assert r.status_code == 201
    versions = client.get(f"{url}/history", headers=H,
                          params={"kind": "adjustment", "ref": "AJE-1"}).json()  # fmt: skip
    assert [v["data"]["deleted"] for v in versions] == [True, False]
    tb = client.get(f"/engagements/{eid}/adjusted-tb", headers=H).json()
    assert {x["account"]: x for x in tb["rows"]}["4101"]["adjusted"] == base["4101"]["unadjusted"]
    wp = client.get(url, headers=H).json()
    assert [e["ref"] for e in wp["entries"]["adjustment"]] == ["PAJE-1", "RJE-1"]
    assert wp["summary"]["adjustments"] == {"AJE": 0, "RJE": 1, "PAJE": 1}
    assert post(aje).json()["ref"] == "AJE-2"  # numbers are never reused
    log = sql("SELECT params, result FROM audit_log WHERE action = 'workpaper.adjustment'"
              " AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert len(log) == 5
    assert {"account": "1209", "debit": 0.0, "credit": 100000.0} in log[0]["result"]["data"][
        "lines"
    ]


def test_lead_sheets_and_kkp_export(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={
        "client_name": f"PT LS {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    })  # fmt: skip
    eid = r.json()["id"]
    assert client.get(f"/engagements/{eid}/lead-sheets", headers=H).status_code == 409
    assert client.get(f"/engagements/{eid}/materiality", headers=H).json()["tb"] is None
    r = client.put(f"/engagements/{eid}/materiality", headers=H, json={
        "benchmark": "revenue", "pct": 1, "pm_pct": 75, "trivial_pct": 5, "rationale": "x",
        "author": "a"})  # fmt: skip
    assert r.status_code == 409
    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    ls = client.get(f"/engagements/{eid}/lead-sheets", headers=H).json()
    assert ls["lines"] == [] and ls["unmapped"]  # nothing confirmed yet: all accounts kept
    m = client.get(f"/engagements/{eid}/account-map", headers=H).json()
    acc = {a["account"]: a for a in m["accounts"]}
    amap = {a: x["suggestion"]["category"] for a, x in acc.items() if x["suggestion"]["category"]}
    fs_map = {a: x["fs_suggestion"]["fs_line"] for a, x in acc.items()
              if x["fs_suggestion"]["fs_line"]}  # fmt: skip
    r = client.put(f"/engagements/{eid}/account-map", headers=H, json={
        "account_map": amap, "fs_map": fs_map, "confirmed_by": "auditor"})  # fmt: skip
    assert r.status_code == 200, r.text
    r = client.post(f"/engagements/{eid}/workpaper", headers=H, json={
        "kind": "adjustment", "author": "auditor", "data": {"type": "AJE", "reason": "x",
        "lines": [{"account": "4101", "debit": 100000}, {"account": "1209", "credit": 100000}]}})  # fmt: skip
    assert r.status_code == 201, r.text

    ls = client.get(f"/engagements/{eid}/lead-sheets", headers=H).json()
    rows = {a["account"]: (ln["code"], a) for ln in ls["lines"] for a in ln["accounts"]}
    assert rows["1101"][0] == "kas_setara_kas"
    assert rows["4101"][1]["refs"] == ["AJE-1"] and rows["4101"][1]["aje"] == 100000
    assert all(k in rows["1101"][1] for k in ("py", "unadjusted", "audited", "paje"))
    assert ls["entry_refs"] == ["AJE-1"] and ls["tb_dataset_sha256"]
    tb = client.get(f"/engagements/{eid}/adjusted-tb", headers=H).json()
    assert ls["totals"]["audited"] == tb["totals"]["adjusted"]

    r = client.get(f"/engagements/{eid}/lead-sheets.xlsx", headers=H)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    log = sql("SELECT params, result FROM audit_log WHERE action = 'report.export'"
              " AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert log[-1]["params"]["format"] == "lead_sheets.xlsx"
    assert log[-1]["result"]["sha256"] == hashlib.sha256(r.content).hexdigest()
    assert log[-1]["result"]["tb_dataset_sha256"] == ls["tb_dataset_sha256"]

    # B4 analytical review: without a PY TB, P&L lines have no PY
    ar = client.get(f"/engagements/{eid}/analytical-review", headers=H).json()
    lines = {ln["code"]: ln for ln in ar["lines"]}
    assert ar["py_upload_id"] is None and lines["pendapatan"]["py"] is None
    assert lines["kas_setara_kas"]["py_source"] == "opening"
    assert {r["code"] for r in ar["ratios"]} == {"current_ratio", "gpm_pct", "dso_days", "dpo_days"}
    # PY TB = the same file: only the AJE moves revenue
    _ingest_with_suggestions(
        client, tpls["trial-balance-py"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    ar = client.get(f"/engagements/{eid}/analytical-review?pct=0", headers=H).json()
    lines = {ln["code"]: ln for ln in ar["lines"]}
    assert ar["py_dataset_sha256"] and ar["params"]["py_source"] == "tb_py"
    assert lines["pendapatan"]["change"] == 100000 and lines["pendapatan"]["flagged"]
    assert lines["kas_setara_kas"]["change"] == 0 and not lines["kas_setara_kas"]["flagged"]
    assert ar["flagged_count"] == 2  # revenue and the credited receivable line
    assert client.get(f"/engagements/{eid}/analytical-review?k=-1", headers=H).status_code == 400
    r = client.get(f"/engagements/{eid}/analytical-review.xlsx?pct=0", headers=H)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    log = sql("SELECT params, result FROM audit_log WHERE action = 'report.export'"
              " AND params->>'engagement_id' = %s ORDER BY id", (eid,))  # fmt: skip
    assert log[-1]["params"]["format"] == "analytical_review.xlsx"
    assert log[-1]["params"]["params"]["pct"] == 0 and log[-1]["result"]["flagged_count"] == 2
    assert log[-1]["result"]["sha256"] == hashlib.sha256(r.content).hexdigest()
    assert log[-1]["result"]["py_dataset_sha256"] == ar["py_dataset_sha256"]

    # B5 SAD: PAJE + uncorrected JE-6 misstatement vs materiality
    sad = client.get(f"/engagements/{eid}/sad", headers=H).json()
    assert sad["items"] == [] and sad["level"] == "no_materiality"
    r = client.patch(f"/engagements/{eid}", headers=H, json={
        "overall_materiality": 100000, "performance_materiality": 75000})  # fmt: skip
    assert r.status_code == 200, r.text
    for kind, data in [
        ("adjustment", {"type": "PAJE", "reason": "cut-off", "lines": [
            {"account": "4101", "debit": 60000}, {"account": "1209", "credit": 60000}]}),
        ("finding", {"description": "selisih kas", "category": "Salah saji",
                     "misstatement": 30000}),
        ("finding", {"description": "kecil", "category": "Salah saji", "misstatement": 2000}),
    ]:  # fmt: skip
        r = client.post(f"/engagements/{eid}/workpaper", headers=H,
                        json={"kind": kind, "author": "auditor", "data": data})  # fmt: skip
        assert r.status_code == 201, r.text
    sad = client.get(f"/engagements/{eid}/sad", headers=H).json()
    assert [(i["ref"], i["trivial"]) for i in sad["items"]] == [
        ("PAJE-1", False), ("1", False), ("2", True)]  # fmt: skip
    assert sad["params"]["trivial_threshold"] == 5000
    assert sad["totals"]["accumulated"] == 90000 and sad["totals"]["profit"] == -60000
    assert sad["level"] == "above_pm" and sad["finding_refs"] == ["1", "2"]
    assert sad["params"]["trivial_pct"] == 5 and sad["trivial_pct_source"] == "default"
    r = client.get(f"/engagements/{eid}/sad.xlsx", headers=H)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    log = sql("SELECT params, result FROM audit_log WHERE action = 'report.export'"
              " AND params->>'engagement_id' = %s ORDER BY id", (eid,))  # fmt: skip
    assert log[-1]["params"]["format"] == "sad.xlsx" and log[-1]["result"]["level"] == "above_pm"
    assert log[-1]["result"]["sha256"] == hashlib.sha256(r.content).hexdigest()

    # C2 materiality: benchmarks recomputed from the TB via the confirmed FS map
    m = client.get(f"/engagements/{eid}/materiality", headers=H).json()
    assert m["current"] is None and m["in_sync"] is None and m["tb"]["fs_map_confirmed"]
    revenue = -sum(round(x["unadjusted"] * 100) for x in tb["rows"]
                   if fs_map.get(x["account"]) == "pendapatan") / 100  # fmt: skip
    assert revenue > 0 and m["tb"]["values"]["revenue"] == revenue
    body = {"benchmark": "revenue", "pct": 1, "pm_pct": 75, "trivial_pct": 3,
            "rationale": "Entitas berorientasi laba, pendapatan stabil", "author": "partner"}  # fmt: skip
    url = f"/engagements/{eid}/materiality"
    assert client.put(url, headers=H, json={**body, "pct": 0}).status_code == 400
    assert client.put(url, headers=H, json={**body, "rationale": ""}).status_code == 422
    r = client.put(url, headers=H, json=body)
    assert r.status_code == 200, r.text
    cur = r.json()["current"]["data"]
    om = round(revenue * 100 * 1 / 100) / 100
    assert (cur["om"], cur["pm"]) == (om, round(om * 100 * 0.75) / 100)
    assert cur["tb_dataset_sha256"] == tb["tb_dataset_sha256"] and r.json()["in_sync"]
    eng = client.get(f"/engagements/{eid}", headers=H).json()
    assert (float(eng["overall_materiality"]), float(eng["performance_materiality"])) == (
        cur["om"], cur["pm"])  # fmt: skip
    log = sql("SELECT params, result FROM audit_log WHERE action = 'workpaper.materiality'"
              " AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert len(log) == 1 and log[0]["result"]["before"] == {"om": 100000.0, "pm": 75000.0}
    assert log[0]["result"]["after"] == {"om": cur["om"], "pm": cur["pm"]}
    sad = client.get(f"/engagements/{eid}/sad", headers=H).json()
    assert sad["trivial_pct_source"] == "materiality" and sad["params"]["trivial_pct"] == 3
    r = client.patch(f"/engagements/{eid}", headers=H, json={"overall_materiality": 1})
    assert client.get(url, headers=H).json()["in_sync"] is False
    # the generic working-paper endpoint cannot write a materiality entry
    r = client.post(f"/engagements/{eid}/workpaper", headers=H,
                    json={"kind": "materiality", "author": "x", "data": body})  # fmt: skip
    assert r.status_code == 422


def test_evidence_attach_dedup_integrity_and_kkp(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={
        "client_name": f"PT EV {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    })  # fmt: skip
    eid = r.json()["id"]
    url = f"/engagements/{eid}/evidence"
    pdf = b"%PDF-1.4 konfirmasi bank " + uuid.uuid4().bytes

    def attach(kind, ref, data=pdf, name="konfirmasi.pdf"):
        return client.post(url, headers=H, files={"file": (name, io.BytesIO(data))},
                           data={"target_kind": kind, "target_ref": ref, "author": "auditor",
                                 "description": "Konfirmasi bank"})  # fmt: skip

    def attach_logs():
        return sql("SELECT params, result FROM audit_log WHERE action = 'evidence.attach'"
                   " AND params->>'engagement_id' = %s ORDER BY id", (eid,))  # fmt: skip

    r = attach("fs_line", "kas_setara_kas")
    assert r.status_code == 201, r.text
    first = r.json()
    assert first["file_sha256"] == hashlib.sha256(pdf).hexdigest() and not first["deduplicated"]
    r = attach("fs_line", "kas_setara_kas")  # same bytes, same ref: no new row, no new log
    assert r.status_code == 200 and r.json()["deduplicated"] and r.json()["id"] == first["id"]
    assert len(attach_logs()) == 1
    assert attach("fs_line", "bukan_baris").status_code == 400
    assert attach("finding", "1").status_code == 400  # finding not in the working paper yet
    assert attach("fs_line", "kas_setara_kas", name="x.exe").status_code == 400
    r = client.post(f"/engagements/{eid}/workpaper", headers=H, json={
        "kind": "finding", "author": "auditor",
        "data": {"description": "Selisih kas", "category": "Salah saji"}})  # fmt: skip
    assert r.status_code == 201, r.text
    r = attach("finding", r.json()["ref"])
    assert r.status_code == 201, r.text
    logs = attach_logs()
    assert len(logs) == 2 and logs[1]["result"]["file_reused"] is True
    paths = sql("SELECT DISTINCT file_path FROM evidence WHERE engagement_id = %s", (eid,))
    assert len(paths) == 1  # one write-once file for both refs
    ev = client.get(url, headers=H).json()
    assert len(ev["items"]) == 2 and ev["targets"]["finding"][0]["label"] == "Selisih kas"
    assert {"ref": "kas_setara_kas", "label": "Kas dan setara kas"} in ev["targets"]["fs_line"]

    r = client.get(f"{url}/{first['id']}/file", headers=H)
    assert r.status_code == 200 and r.content == pdf
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-evidence-sha256"] == first["file_sha256"]
    assert client.get(f"{url}/{uuid.uuid4()}/file", headers=H).status_code == 404

    # KKP lead sheets list FS-line evidence with its hash
    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    r = client.get(f"/engagements/{eid}/lead-sheets.xlsx", headers=H)
    assert r.status_code == 200, r.text
    from openpyxl import load_workbook

    b = load_workbook(io.BytesIO(r.content))["Bukti"]
    assert (b["B5"].value, b["D5"].value) == ("kas_setara_kas", first["file_sha256"])
    assert b["B6"].value is None  # the finding evidence belongs to the JE KKP, not here

    # tampered file on disk → integrity error, also when re-attaching the same bytes
    path = Path(paths[0]["file_path"])
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    assert client.get(f"{url}/{first['id']}/file", headers=H).status_code == 409
    assert attach("fs_line", "piutang_usaha").status_code == 409


def test_tickmarks_legend_xrefs_and_kkp(client):
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={
        "client_name": f"PT TM {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    })  # fmt: skip
    eid = r.json()["id"]
    url = f"/engagements/{eid}/workpaper"

    def post(kind, ref=None, **data):
        return client.post(url, headers=H, json={"kind": kind, "ref": ref, "author": "auditor",
                                                 "data": data})  # fmt: skip

    def wp():
        return client.get(url, headers=H).json()

    assert [s["symbol"] for s in wp()["legend"]] == ["✓", "Σ", "↔", "⊗"]
    fnd = post("finding", description="Selisih kas", category="Salah saji").json()["ref"]
    t = f"finding:{fnd}"
    assert post("tickmark", "finding:99", symbols=["✓"]).status_code == 400  # no such item
    assert post("tickmark", "raw_row:1", symbols=["✓"]).status_code == 400  # never raw GL lines
    assert post("tickmark", t, symbols=["Z"]).status_code == 400  # not in the legend
    assert post("tickmark_legend", "Z", meaning="Dikonfirmasi ke pihak ketiga").status_code == 201
    r = post("tickmark", t, symbols=["✓", "Σ", "Z"], note="cek faktur")
    assert r.status_code == 201, r.text
    lg = {s["symbol"]: s for s in wp()["legend"]}
    assert lg["Σ"]["used"] == 1 and lg["Z"] == {
        "symbol": "Z", "meaning": "Dikonfirmasi ke pihak ketiga", "default": False, "used": 1
    }  # fmt: skip
    assert post("tickmark_legend", "Σ", deleted=True).status_code == 409  # still in use
    assert post("tickmark", t, symbols=["✓", "Z"], note="cek faktur").status_code == 201
    assert post("tickmark_legend", "Σ", deleted=True).status_code == 201
    assert post("tickmark_legend", "Q", deleted=True).status_code == 404
    assert "Σ" not in {s["symbol"] for s in wp()["legend"]}

    # cross-references: one-way, both ends must exist, backlinks on the target
    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    assert post("xref", from_ref="fs_line:kas_setara_kas", to_ref="finding:99").status_code == 400
    r = post("xref", from_ref="fs_line:kas_setara_kas", to_ref=t)
    assert r.status_code == 201 and r.json()["ref"] == "1"
    assert post("xref", from_ref="fs_line:kas_setara_kas", to_ref=t).status_code == 409
    assert post("xref", "7", from_ref=t, to_ref="fs_line:kas_setara_kas").status_code == 404
    assert post("xref", from_ref=t, to_ref=t).status_code == 400
    got = wp()
    assert got["backlinks"] == {t: ["fs_line:kas_setara_kas"]}
    assert [e["ref"] for e in got["entries"]["tickmark"]] == [t]
    logs = sql("SELECT action FROM audit_log WHERE params->>'engagement_id' = %s"
               " AND action IN ('workpaper.tickmark','workpaper.tickmark_legend','workpaper.xref')",
               (eid,))  # fmt: skip
    # 2 marks, 2 legend writes (Z added, Σ deleted), 1 xref; refusals are not logged
    assert len(logs) == 5
    assert post("tickmark", "fs_line:kas_setara_kas", symbols=["↔"]).status_code == 201

    acc = client.get(f"/engagements/{eid}/account-map", headers=H).json()["accounts"]
    r = client.put(f"/engagements/{eid}/account-map", headers=H, json={
        "account_map": {}, "confirmed_by": "auditor",
        "fs_map": {a["account"]: a["fs_suggestion"]["fs_line"] for a in acc
                   if a["fs_suggestion"]["fs_line"]},
    })  # fmt: skip
    assert r.status_code == 200, r.text

    # KKP lead sheets: marks column + Legenda sheet with the engagement legend and xrefs
    r = client.get(f"/engagements/{eid}/lead-sheets.xlsx", headers=H)
    assert r.status_code == 200, r.text
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(r.content))
    ls0 = wb["LS-0 Ringkasan"]
    kas = next(r for r in range(12, 60) if (ls0.cell(r, 2).value or "").startswith("Kas"))
    assert ls0.cell(kas, 10).value == "↔"
    lg = wb["Legenda"]
    assert [lg.cell(r, 1).value for r in range(5, 9)] == ["✓", "↔", "⊗", "Z"]
    assert lg["B12"].value == "Baris LK kas_setara_kas" and lg["C12"].value == f"JE-6 {fnd}"


def test_engagement_on_prefix_categories_keeps_v1():
    eng = {"period_end": date(2025, 12, 31), "performance_materiality": None,
           "screening_params": {"account_categories": {"kas": ["11"]}}}  # fmt: skip
    assert screening_params(eng)["contra_rule_set"] == "v1"
    eng["screening_params"]["account_map"] = {"1101": "kas_bank"}
    assert screening_params(eng)["contra_rule_set"] == "id-1"


def _login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_users_login_roles_and_actor(client):
    # the seeded admin exists only if the test DB had no demo users before; create one via key
    email = f"admin-{uuid.uuid4().hex[:8]}@demo.local"
    r = client.post(
        "/users", headers=H,
        json={"email": email.upper(), "name": "Admin IT", "role": "admin", "password": "rahasia123"},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    assert r.json()["email"] == email and "password_hash" not in r.json()
    assert client.post("/users", headers=H, json={"email": email, "name": "x", "role": "staff",
                       "password": "rahasia123"}).status_code == 409  # fmt: skip
    admin = _login(client, email, "rahasia123")
    assert client.get("/auth/me", headers=admin).json()["role"] == "admin"

    bad = client.post("/auth/login", json={"email": email, "password": "salah-salah"})
    assert bad.status_code == 401
    failed = sql(
        "SELECT result FROM audit_log WHERE action = 'auth.login' AND params->>'email' = %s"
        " ORDER BY id DESC LIMIT 1", (email,),
    )  # fmt: skip
    assert failed[0]["result"]["status"] == "failed"

    staff_email = f"staf-{uuid.uuid4().hex[:8]}@demo.local"
    staff_id = client.post(
        "/users", headers=admin,
        json={"email": staff_email, "name": "Sari Staf", "role": "staff", "password": "rahasia123"},
    ).json()["id"]  # fmt: skip
    staff = _login(client, staff_email, "rahasia123")
    assert client.get("/users", headers=staff).status_code == 403
    assert client.get("/auth/me", headers=H).status_code == 401  # API key is not a person

    # author comes from the session, not from the body
    eng = client.post(
        "/engagements", headers=staff,
        json={"client_name": "PT Auth", "period_start": "2026-01-01", "period_end": "2026-12-31"},
    ).json()  # fmt: skip
    e = client.post(
        f"/engagements/{eng['id']}/workpaper", headers=staff,
        json={"kind": "memo", "data": {"scope": "x"}, "author": "Orang Lain"},
    )  # fmt: skip
    assert e.status_code == 201, e.text
    assert e.json()["author"] == "Sari Staf"
    log = sql(
        "SELECT actor FROM audit_log WHERE action = 'workpaper.memo'"
        " AND params->>'engagement_id' = %s", (eng["id"],),
    )  # fmt: skip
    assert log[0]["actor"] == f"user:{staff_id}"
    # API-key callers must still name the author
    assert client.post(f"/engagements/{eng['id']}/workpaper", headers=H,
                       json={"kind": "memo", "data": {"scope": "y"}}).status_code == 400  # fmt: skip

    # self-lockout refused; deactivation revokes sessions
    me_id = client.get("/auth/me", headers=admin).json()["id"]
    assert client.patch(f"/users/{me_id}", headers=admin, json={"active": False}).status_code == 400
    r = client.patch(f"/users/{staff_id}", headers=admin, json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False
    assert client.get("/auth/me", headers=staff).status_code == 401
    assert client.post("/auth/login", json={"email": staff_email, "password": "rahasia123"}
                       ).status_code == 401  # fmt: skip

    # password change + logout
    assert client.post("/auth/password", headers=admin,
                       json={"current_password": "x", "new_password": "baru-12345"}
                       ).status_code == 400  # fmt: skip
    assert client.post("/auth/password", headers=admin,
                       json={"current_password": "rahasia123", "new_password": "baru-12345"}
                       ).status_code == 200  # fmt: skip
    assert client.post("/auth/logout", headers=admin).status_code == 200
    assert client.get("/auth/me", headers=admin).status_code == 401
    _login(client, email, "baru-12345")


def _user(client, role):
    email = f"{role}-{uuid.uuid4().hex[:8]}@demo.local"
    uid = client.post(
        "/users", headers=H,
        json={"email": email, "name": f"{role} {email[:12]}", "role": role, "password": "rahasia123"},
    ).json()["id"]  # fmt: skip
    return uid, _login(client, email, "rahasia123")


def test_engagement_membership_scopes_access(client, bank_template):
    a_id, a = _user(client, "staff")
    b_id, b = _user(client, "staff")
    m_id, m = _user(client, "manager")

    eid = client.post(
        "/engagements", headers=a,
        json={"client_name": "PT Rahasia", "period_start": "2026-01-01", "period_end": "2026-12-31"},
    ).json()["id"]  # fmt: skip
    assert [x["id"] for x in client.get(f"/engagements/{eid}/members", headers=a).json()] == [a_id]
    up = client.post(
        "/uploads", headers=a,
        files={"file": ("m.csv", io.BytesIO(RAW_CSV.encode("utf-8")), "text/csv")},
        data={"template_id": bank_template["id"], "engagement_id": eid},
    )  # fmt: skip
    assert up.status_code == 201, up.text
    uid = up.json()["id"]
    # a free upload (no engagement) stays visible to everyone in the tenant
    free = upload_csv(client, bank_template["id"]).json()["id"]

    # non-member: the engagement and everything under it does not exist
    assert eid not in [e["id"] for e in client.get("/engagements", headers=b).json()]
    for path in (f"/engagements/{eid}", f"/engagements/{eid}/overview",
                 f"/engagements/{eid}/workpaper", f"/engagements/{eid}/account-map",
                 f"/engagements/{eid}/members", f"/uploads/{uid}"):  # fmt: skip
        assert client.get(path, headers=b).status_code == 404, path
    assert (
        client.patch(f"/engagements/{eid}", headers=b, json={"client_name": "x"}).status_code == 404
    )
    listed = [u["id"] for u in client.get("/uploads", headers=b).json()]
    assert uid not in listed and free in listed
    assert client.get("/audit-log", headers=b).status_code == 403
    assert client.get(f"/audit-log?upload_id={uid}", headers=b).status_code == 404
    assert client.get(f"/audit-log?upload_id={uid}", headers=a).status_code == 200
    assert client.post(
        "/uploads", headers=b,
        files={"file": ("m.csv", io.BytesIO(RAW_CSV.encode("utf-8")), "text/csv")},
        data={"template_id": bank_template["id"], "engagement_id": eid},
    ).status_code == 404  # fmt: skip

    # staff cannot manage the team; a manager outside the team cannot see it
    assert client.put(f"/engagements/{eid}/members", headers=a,
                      json={"user_ids": [a_id, b_id]}).status_code == 403  # fmt: skip
    assert client.put(f"/engagements/{eid}/members", headers=m,
                      json={"user_ids": [m_id]}).status_code == 404  # fmt: skip
    # admin (API key) adds the manager, the manager adds B and cannot drop himself
    r = client.put(f"/engagements/{eid}/members", headers=H, json={"user_ids": [a_id, m_id]})
    assert r.status_code == 200 and {x["id"] for x in r.json()} == {a_id, m_id}
    assert client.put(f"/engagements/{eid}/members", headers=m,
                      json={"user_ids": [a_id, b_id]}).status_code == 400  # fmt: skip
    r = client.put(f"/engagements/{eid}/members", headers=m, json={"user_ids": [a_id, b_id, m_id]})
    assert r.status_code == 200
    assert client.get(f"/uploads/{uid}", headers=b).status_code == 200
    log = sql(
        "SELECT actor, result FROM audit_log WHERE action = 'engagement.members'"
        " AND params->>'engagement_id' = %s ORDER BY id", (eid,),
    )  # fmt: skip
    assert log[-1]["actor"] == f"user:{m_id}" and log[-1]["result"]["added"] == [b_id]

    # removal takes effect immediately and history is kept
    client.put(f"/engagements/{eid}/members", headers=m, json={"user_ids": [b_id, m_id]})
    assert client.get(f"/engagements/{eid}", headers=a).status_code == 404
    rows = sql("SELECT removed_at FROM engagement_members WHERE engagement_id = %s AND user_id = %s",
               (eid, a_id))  # fmt: skip
    assert len(rows) == 1 and rows[0]["removed_at"] is not None
    directory = client.get("/users/directory", headers=b).json()
    assert b_id in [u["id"] for u in directory] and "email" not in directory[0]


@pytest.mark.parametrize(
    "stmt",
    [
        "ALTER TABLE raw_rows DISABLE TRIGGER ALL",
        "ALTER TABLE audit_log DISABLE TRIGGER ALL",
        "TRUNCATE audit_log",
        "DELETE FROM uploads",
        "UPDATE templates SET name = name",
        "UPDATE evidence SET filename = filename",
        "DELETE FROM evidence",
        "DROP TRIGGER IF EXISTS raw_rows_append_only ON raw_rows",
        "INSERT INTO schema_migrations (name) VALUES ('9999_fake.sql')",
    ],
)
def test_app_role_cannot_tamper(client, stmt):
    """The runtime role (client fixture enabled its login) is not the owner: no DDL, no delete."""
    with psycopg.connect(APP_DB) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(stmt)


def test_stage_checklist_gate_and_override(client):
    r = client.post("/engagements", headers=H, json={
        "client_name": f"PT C1 {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    })  # fmt: skip
    eid = r.json()["id"]
    assert r.json()["stage"] == "acceptance"
    ck = client.get(f"/engagements/{eid}/checklist", headers=H).json()
    required = ck["open_required"]
    assert ck["stage"] == "acceptance" and "acc-1" in required and "acc-3" not in required

    def item(code, status, note=""):
        return client.put(f"/engagements/{eid}/checklist/{code}", headers=H,
                          json={"status": status, "note": note, "author": "auditor"})  # fmt: skip

    def stage(s, reason=""):
        return client.put(f"/engagements/{eid}/stage", headers=H,
                          json={"stage": s, "override_reason": reason})  # fmt: skip

    assert item("nope-1", "done").status_code == 404
    assert item("acc-3", "na").status_code == 400  # N/A without a reason
    assert stage("planning").status_code == 200  # earlier stages are not gated
    r = stage("reporting")
    assert r.status_code == 409 and "acc-1" in r.json()["detail"]
    for code in required[:-1]:
        assert item(code, "done").status_code == 200
    r = item(required[-1], "na", "tidak relevan")
    assert r.status_code == 200 and r.json()["open_required"] == []
    assert item(required[0], "open").json()["open_required"] == [required[0]]  # reopened
    r = stage("reporting", "dikerjakan paralel, ditutup sebelum laporan")
    assert r.status_code == 200 and r.json()["stage"] == "reporting"
    assert stage("reporting").status_code == 400  # already there
    assert stage("archived").status_code == 400  # C5 only
    assert stage("response").status_code == 200  # moving back is allowed (logged)

    logs = sql("SELECT params, result FROM audit_log WHERE action = 'engagement.stage'"
               " AND params->>'engagement_id' = %s ORDER BY id", (eid,))  # fmt: skip
    assert [(lg["result"]["before"], lg["result"]["after"]) for lg in logs] == [
        ("acceptance", "planning"),
        ("planning", "reporting"),
        ("reporting", "response"),
    ]
    assert logs[1]["result"]["open_required"] == [required[0]] and logs[1]["result"]["overridden"]
    assert logs[1]["params"]["override_reason"].startswith("dikerjakan")
    hist = client.get(f"/engagements/{eid}/workpaper/history", headers=H,
                      params={"kind": "checklist", "ref": required[0]}).json()  # fmt: skip
    assert [h["data"]["status"] for h in hist] == ["open", "done"]
    assert hist[0]["data"]["version"] == "sa-2026.1"


def test_risk_register_responses_and_kkp(client, bank_template):
    from openpyxl import load_workbook

    eid = client.post("/engagements", headers=H, json={
        "client_name": f"PT C3 {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    }).json()["id"]  # fmt: skip
    r = client.post("/uploads", headers=H, data={"template_id": bank_template["id"],
                    "engagement_id": eid},
                    files={"file": ("m.csv", io.BytesIO(RAW_CSV.encode()), "text/csv")})  # fmt: skip
    uid = r.json()["id"]
    r = client.post(f"/uploads/{uid}/mapping", headers=H,
                    json={"rules": RULES, "confirmed_by": "it@x"})  # fmt: skip
    assert r.status_code == 200, r.text
    run_id = client.post(f"/uploads/{uid}/audit", headers=H, json={}).json()["run_id"]
    sql("UPDATE audit_runs SET status = 'done' WHERE id = %s RETURNING id", (run_id,))
    sql("INSERT INTO audit_findings (run_id, test_code, severity, summary, data) VALUES"
        " (%s,'benford','warning','2 digit menyimpang','{\"kind\":\"summary\"}'),"
        " (%s,'benford','warning','digit 9','{}'), (%s,'gaps','info','gap','{}') RETURNING id",
        (run_id, run_id, run_id))  # fmt: skip

    def post(**kw):
        body = {"fs_line": "pendapatan", "assertion": "existence", "description": "Pendapatan fiktif",
                "inherent": "high", "control": "high", "significant": True, "fraud": True,
                "response_refs": [], "author": "auditor", **kw}  # fmt: skip
        return client.post(f"/engagements/{eid}/risks", headers=H, json=body)

    assert post(significant=False).status_code == 400  # fraud => significant
    assert post(response_refs=[{"kind": "run", "ref": str(uuid.uuid4())}]).status_code == 400
    assert post(ref="R-9").status_code == 404
    r = post()
    assert r.status_code == 201 and r.json()["ref"] == "R-1" and r.json()["unanswered"] == ["R-1"]
    ov = client.get(f"/engagements/{eid}/overview", headers=H).json()
    assert ov["risks"] == {"total": 1, "unanswered": ["R-1"]}
    r = post(fs_line="", assertion="", fraud=False, significant=False, description="Override")
    assert r.json()["ref"] == "R-2"
    refs = [{"kind": "test", "ref": "benford"}, {"kind": "run", "ref": run_id},
            {"kind": "kkp", "ref": "JE-4"}]  # fmt: skip
    reg = post(ref="R-1", response_refs=refs).json()
    assert reg["unanswered"] == ["R-2"] and reg["total"] == 2
    res = [x["result"] for x in reg["rows"][0]["responses"]]
    assert res[0] == {"run_id": run_id, "status": "done", "findings": 1,
                      "summary": "2 digit menyimpang"}  # fmt: skip
    assert res[1]["findings"] == 2 and res[2] is None
    assert post(ref="R-2", deleted=True).json()["unanswered"] == []
    assert client.get(f"/engagements/{eid}/overview", headers=H).json()["risks"]["total"] == 1

    r = client.get(f"/engagements/{eid}/risks.xlsx", headers=H)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    rows = [[c.value for c in row] for row in wb["RR-1 Risiko-Respons"].iter_rows(min_row=5)]
    assert [x[8] for x in rows] == ["Uji audit benford", f"Run {run_id}", "JE-4 Uji atribut jurnal"]
    logs = sql("SELECT result FROM audit_log WHERE action = 'workpaper.risk'"
               " AND params->>'engagement_id' = %s ORDER BY id", (eid,))  # fmt: skip
    assert len(logs) == 4 and logs[2]["result"]["before"]["response_refs"] == []
    exp = sql("SELECT params FROM audit_log WHERE action = 'report.export'"
              " AND params->>'format' = 'risks.xlsx' AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert len(exp) == 1 and len(exp[0]["params"]["entry_ids"]) == 1


def test_working_paper_index_counts_match(client):
    """C4: the index lists every ref and its counts match the underlying endpoints."""
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    eid = client.post("/engagements", headers=H, json={
        "client_name": f"PT C4 {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    }).json()["id"]  # fmt: skip
    base = f"/engagements/{eid}"
    r = client.get(f"{base}/index", headers=H)
    assert r.status_code == 200, r.text
    assert {x["status"] for x in r.json()["rows"]} == {"not_started"}

    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    for desc in ("Selisih kas", "Piutang fiktif"):
        r = client.post(f"{base}/workpaper", headers=H, json={
            "kind": "finding", "author": "auditor",
            "data": {"description": desc, "category": "Salah saji"}})  # fmt: skip
        assert r.status_code == 201, r.text
    # review notes need a logged-in user; insert one directly as the owner
    sql("INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
        " SELECT tenant_id, id, 'review_note', '1', %s, 'reviewer' FROM engagements WHERE id = %s"
        " RETURNING id", ('{"target_ref": "je6", "text": "Lengkapi", "status": "open"}', eid))  # fmt: skip
    r = client.post(f"{base}/evidence", headers=H,
                    files={"file": ("k.pdf", io.BytesIO(b"%PDF-1.4 " + uuid.uuid4().bytes))},
                    data={"target_kind": "finding", "target_ref": "1", "author": "auditor"})  # fmt: skip
    assert r.status_code == 201, r.text
    r = client.post(f"{base}/risks", headers=H, json={
        "fs_line": "", "assertion": "", "description": "Override", "inherent": "high",
        "control": "high", "significant": True, "fraud": True, "response_refs": [],
        "author": "auditor"})  # fmt: skip
    assert r.status_code == 201, r.text
    items = client.get(f"{base}/checklist", headers=H).json()["items"]
    r = client.put(f"{base}/checklist/{items[0]['code']}", headers=H,
                   json={"status": "done", "author": "auditor"})  # fmt: skip
    assert r.status_code == 200, r.text

    idx = {x["ref"]: x for x in client.get(f"{base}/index", headers=H).json()["rows"]}
    summary = client.get(f"{base}/workpaper", headers=H).json()["summary"]
    evidence = client.get(f"{base}/evidence", headers=H).json()["items"]
    risks = client.get(f"{base}/risks", headers=H).json()
    checklist = client.get(f"{base}/checklist", headers=H).json()["items"]
    assert idx["JE-6"]["items"] == summary["findings"] == 2
    assert idx["JE-6"]["evidence"] == 1 and idx["JE-6"]["open_notes"] == summary["notes_open"] == 1
    assert idx["JE-4"]["items"] == summary["je_tested"] == 0
    assert idx["EV"]["items"] == len(evidence) == 1
    assert idx["RR"]["items"] == risks["total"] == 1 and idx["RR"]["status"] == "in_progress"
    done = sum(i["status"] in ("done", "na") for i in checklist)
    assert idx["CL"]["detail"] == f"{done}/{len(checklist)} selesai" and done == 1
    assert idx["LS"]["status"] == idx["AR"]["status"] == "done"
    assert idx["JE-2"]["status"] == "not_started"  # no GL run yet
    assert idx["RR"]["prepared"]["name"] and idx["RR"]["reviewed"] is None

    # C6: the portfolio row is the same engagement's index, aggregated
    r = client.patch(base, headers=H, json={"report_date": "2099-03-31"})
    assert r.status_code == 200 and r.json()["report_date"] == "2099-03-31", r.text
    rows = client.get(f"{base}/index", headers=H).json()["rows"]
    r = client.get("/portfolio", headers=H)
    assert r.status_code == 200, r.text
    p = next(x for x in r.json() if x["engagement_id"] == eid)
    assert p["papers_total"] == len(rows)
    assert p["papers_done"] == sum(x["status"] == "done" for x in rows)
    assert p["papers_in_progress"] == sum(x["status"] == "in_progress" for x in rows)
    assert p["open_notes"] == sum(x["open_notes"] for x in rows) == 1
    assert p["signoff_level"] == 0 and p["stage"] == "acceptance"
    assert p["days_to_report"] > 0


def test_lock_and_archive(client):
    """C5: partner-only permanent lock, archive bundle with verifiable hashes, writes refused."""
    from audit_engine.archive import MANIFEST, verify_bundle
    from audit_engine.checklists import ITEMS

    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    eid = client.post("/engagements", headers=H, json={
        "client_name": f"PT C5 {uuid.uuid4().hex[:6]}", "period_start": "2025-01-01",
        "period_end": "2025-12-31",
    }).json()["id"]  # fmt: skip
    base = f"/engagements/{eid}"
    _ingest_with_suggestions(
        client, tpls["trial-balance"]["id"], JE_FIX / "tb_maju_bersama.csv", eid
    )
    r = client.post(f"{base}/workpaper", headers=H, json={
        "kind": "finding", "author": "auditor",
        "data": {"description": "Selisih kas", "category": "Salah saji"}})  # fmt: skip
    assert r.status_code == 201, r.text
    pdf = b"%PDF-1.4 arsip " + uuid.uuid4().bytes
    r = client.post(f"{base}/evidence", headers=H, files={"file": ("bukti.pdf", io.BytesIO(pdf))},
                    data={"target_kind": "finding", "target_ref": "1", "author": "auditor"})  # fmt: skip
    assert r.status_code == 201, r.text

    st_id, st = _user(client, "staff")
    se_id, se = _user(client, "senior")
    pa_id, pa = _user(client, "partner")
    r = client.put(f"{base}/members", headers=H, json={"user_ids": [st_id, se_id, pa_id]})
    assert r.status_code == 200, r.text

    assert client.post(f"{base}/lock", headers=st).status_code == 403
    assert client.post(f"{base}/lock", headers=H).status_code == 403  # API key is not a partner
    r = client.post(f"{base}/lock", headers=pa)
    assert r.status_code == 409 and "tahap harus reporting" in r.text
    assert len(client.get(f"{base}/lock", headers=pa).json()["blockers"]) == 3
    assert client.get(f"{base}/archive.zip", headers=pa).status_code == 404

    for i in ITEMS:
        if i["required"]:
            r = client.put(
                f"{base}/checklist/{i['code']}",
                headers=H,
                json={"status": "done", "author": "auditor"},
            )
            assert r.status_code == 200, r.text
    assert client.put(f"{base}/stage", headers=H, json={"stage": "reporting"}).status_code == 200
    for slot, who in (("prepared", st), ("senior", se), ("partner", pa)):
        r = client.post(
            f"{base}/workpaper", headers=who, json={"kind": "signoff", "ref": slot, "data": {}}
        )
        assert r.status_code == 201, r.text
    assert client.get(f"{base}/lock", headers=pa).json()["blockers"] == []

    r = client.post(f"{base}/lock", headers=pa)
    assert r.status_code == 200, r.text
    lock = r.json()
    assert (
        lock["locked"]
        and lock["locked_by"] == f"user:{pa_id}"
        and lock["blockers"] == ["perikatan sudah dikunci"]
    )
    assert client.get(base, headers=pa).json()["stage"] == "archived"

    r = client.get(f"{base}/archive.zip", headers=st)
    assert r.status_code == 200 and r.headers["x-archive-sha256"] == lock["archive_sha256"]
    assert hashlib.sha256(r.content).hexdigest() == lock["archive_sha256"]
    assert len(r.content) == lock["archive_size"]
    assert verify_bundle(r.content) == []
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read(MANIFEST))
        ev_name = next(n for n in names if n.startswith("evidence/finding-1/"))
        assert zf.read(ev_name) == pdf
        log = json.loads(zf.read("audit_log.json"))
    assert {"kkp/SAD.xlsx", "kkp/Risk-Register.xlsx", "kkp/Lead-Schedule.xlsx",
            "kkp/Analytical-Review.xlsx", "audit_log.json", MANIFEST} <= names  # fmt: skip
    assert (
        manifest["engagement"]["id"] == eid
        and manifest["evidence"][0]["file_sha256"] == hashlib.sha256(pdf).hexdigest()
    )
    assert {s["slot"] for s in manifest["signoffs"]} == {"prepared", "senior", "partner"}
    assert {x["action"] for x in log} >= {
        "workpaper.finding",
        "evidence.attach",
        "engagement.stage",
    }
    logs = sql("SELECT result FROM audit_log WHERE action = 'engagement.lock'"
               " AND params->>'engagement_id' = %s", (eid,))  # fmt: skip
    assert len(logs) == 1 and logs[0]["result"]["archive_sha256"] == lock["archive_sha256"]

    # every write after the lock is refused (API 409, enforced by DB triggers)
    r = client.post(f"{base}/workpaper", headers=H, json={
        "kind": "finding", "author": "x", "data": {"description": "Baru", "category": "Lainnya"}})  # fmt: skip
    assert r.status_code == 409, r.text
    r = client.post(f"{base}/evidence", headers=H, files={"file": ("b.pdf", io.BytesIO(pdf + b"2"))},
                    data={"target_kind": "finding", "target_ref": "1", "author": "x"})  # fmt: skip
    assert r.status_code == 409, r.text
    r = client.post("/uploads", headers=H, data={"template_id": tpls["trial-balance"]["id"], "engagement_id": eid},
                    files={"file": ("tb.csv", io.BytesIO((JE_FIX / "tb_maju_bersama.csv").read_bytes()), "text/csv")})  # fmt: skip
    assert r.status_code == 409, r.text
    assert client.patch(base, headers=H, json={"overall_materiality": 1}).status_code == 409
    assert client.put(f"{base}/stage", headers=H, json={"stage": "reporting"}).status_code == 409
    assert client.post(f"{base}/lock", headers=pa).status_code == 409
    with psycopg.connect(APP_DB) as conn, pytest.raises(psycopg.Error) as exc:
        conn.execute("INSERT INTO wp_entries (tenant_id, engagement_id, kind, ref, data, author)"
                     " SELECT tenant_id, id, 'memo', 'je0', '{}', 'x' FROM engagements WHERE id = %s",
                     (eid,))  # fmt: skip
    assert exc.value.sqlstate == "AA001"

    # tampered bundle on disk → download refused
    path = Path(
        sql("SELECT archive_path FROM engagements WHERE id = %s", (eid,))[0]["archive_path"]
    )
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    assert client.get(f"{base}/archive.zip", headers=pa).status_code == 409


def test_ar_cycle_receipts_attached_and_as_of_from_engagement(client):
    """D1 AR: latest cash-receipts dataset auto-attached, as_of = engagement balance date."""
    from audit_engine import run_audit
    from audit_engine.frames import build_frame

    fix = Path(__file__).resolve().parents[3] / "scripts" / "fixtures" / "ar"
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={"client_name": "PT AR (fiktif)",
        "period_start": "2026-01-01", "period_end": "2026-12-31"})  # fmt: skip
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    ar = _ingest_with_suggestions(client, tpls["ar-open-items"]["id"],
                                  fix / "ar_maju_bersama.csv", eid)  # fmt: skip
    r = client.post(f"/uploads/{ar['upload_id']}/audit", headers=H,
                    json={"test_codes": ["ar_subsequent_receipts"]})  # fmt: skip
    assert r.status_code == 400 and "receipts" in r.text
    cr = _ingest_with_suggestions(client, tpls["cash-receipts"]["id"],
                                  fix / "receipts_maju_bersama.csv", eid)  # fmt: skip
    assert (ar["row_count"], cr["row_count"]) == (6, 5)

    r = client.post(f"/uploads/{ar['upload_id']}/audit", headers=H,
                    json={"params": {"aging": {"buckets": [30, 90]}}})  # fmt: skip
    assert r.status_code == 202, r.text
    run = sql("SELECT * FROM audit_runs WHERE id = %s", (r.json()["run_id"],))[0]
    assert run["test_codes"] == ["aging", "ar_confirmation_sample", "ar_subsequent_receipts"]
    assert run["datasets"]["receipts"]["upload_id"] == cr["upload_id"]
    assert run["params"]["aging"] == {"as_of": "2026-12-31", "buckets": [30, 90]}
    assert run["params"]["ar_subsequent_receipts"] == {"as_of": "2026-12-31"}

    def frame(upload_id):
        tpl = sql("SELECT template_id FROM uploads WHERE id = %s", (upload_id,))[0]
        fields = sql("SELECT key, data_type FROM template_fields WHERE template_id = %s"
                     " ORDER BY ord", (tpl["template_id"],))  # fmt: skip
        rows = sql("SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
                   (upload_id,))  # fmt: skip
        return build_frame(rows, fields)

    res = run_audit(frame(ar["upload_id"]), run["roles"], run["test_codes"], run["params"],
                    {"receipts": (frame(cr["upload_id"]), run["datasets"]["receipts"]["roles"])})  # fmt: skip
    by = {tr.test_code: tr.findings for tr in res.results}
    s = by["ar_subsequent_receipts"][0].data
    assert (s["open_total"], s["collected_total"], s["uncollected_count"]) == (2.075e9, 1.65e9, 3)
    assert (s["receipts_in_window"], s["receipts_before_as_of"], s["credit_items"]) == (4, 1, 1)
    un = [f.data for f in by["ar_subsequent_receipts"] if f.data["kind"] == "unapplied"]
    assert un == [{"kind": "unapplied", "customer": "C-009", "amount": 3e7,
                   "customer_in_ar": False, "receipt_nos": ["BKM-0015"]}]  # fmt: skip
    assert by["ar_confirmation_sample"][0].data["population_count"] == 4
    assert {f.data["as_of"] for f in by["aging"]} == {"2026-12-31"}


def test_ap_cycle_payments_attached_and_as_of_from_engagement(client):
    """D1 AP: latest cash-disbursements dataset auto-attached, as_of = engagement balance date."""
    from audit_engine import run_audit
    from audit_engine.frames import build_frame

    fix = Path(__file__).resolve().parents[3] / "scripts" / "fixtures" / "ap"
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={"client_name": "PT AP (fiktif)",
        "period_start": "2026-01-01", "period_end": "2026-12-31"})  # fmt: skip
    assert r.status_code == 201, r.text
    eid = r.json()["id"]
    ap = _ingest_with_suggestions(client, tpls["ap-open-items"]["id"],
                                  fix / "ap_maju_bersama.csv", eid)  # fmt: skip
    r = client.post(f"/uploads/{ap['upload_id']}/audit", headers=H,
                    json={"test_codes": ["ap_unrecorded_liabilities"]})  # fmt: skip
    assert r.status_code == 400 and "payments" in r.text
    cd = _ingest_with_suggestions(client, tpls["cash-disbursements"]["id"],
                                  fix / "payments_maju_bersama.csv", eid)  # fmt: skip
    assert (ap["row_count"], cd["row_count"]) == (5, 6)

    r = client.post(f"/uploads/{ap['upload_id']}/audit", headers=H, json={})
    assert r.status_code == 202, r.text
    run = sql("SELECT * FROM audit_runs WHERE id = %s", (r.json()["run_id"],))[0]
    assert run["test_codes"] == ["aging", "ap_unrecorded_liabilities"]
    assert run["datasets"]["payments"]["upload_id"] == cd["upload_id"]
    assert run["params"]["aging"] == {"as_of": "2026-12-31"}
    assert run["params"]["ap_unrecorded_liabilities"] == {"as_of": "2026-12-31"}

    def frame(upload_id):
        tpl = sql("SELECT template_id FROM uploads WHERE id = %s", (upload_id,))[0]
        fields = sql("SELECT key, data_type FROM template_fields WHERE template_id = %s"
                     " ORDER BY ord", (tpl["template_id"],))  # fmt: skip
        rows = sql("SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
                   (upload_id,))  # fmt: skip
        return build_frame(rows, fields)

    res = run_audit(frame(ap["upload_id"]), run["roles"], run["test_codes"], run["params"],
                    {"payments": (frame(cd["upload_id"]), run["datasets"]["payments"]["roles"])})  # fmt: skip
    by = {tr.test_code: tr.findings for tr in res.results}
    s = by["ap_unrecorded_liabilities"][0].data
    assert (s["open_total"], s["paid_total"], s["unpaid_total"]) == (9.5e8, 5e8, 4.5e8)
    assert (s["payments_in_window"], s["rows_before_as_of"], s["debit_items"]) == (5, 1, 1)
    assert (s["unmatched_total"], s["flagged_count"], s["flagged_total"]) == (2.5e8, 2, 1.9e8)
    un = {f.data["payment_no"]: f.data["basis"] for f in by["ap_unrecorded_liabilities"][1:]}
    assert un == {"BKK-0011": "invoice_before_as_of", "BKK-0014": "inspect",
                  "BKK-0019": "invoice_after_as_of"}  # fmt: skip
    assert {f.data["as_of"] for f in by["aging"]} == {"2026-12-31"}


def test_fa_cycle_period_from_engagement(client):
    """D1 fixed assets: default tests get period_start / as_of from the engagement."""
    from audit_engine import run_audit
    from audit_engine.frames import build_frame

    fix = Path(__file__).resolve().parents[3] / "scripts" / "fixtures" / "fa"
    tpls = {t["code"]: t for t in client.get("/templates", headers=H).json()}
    r = client.post("/engagements", headers=H, json={"client_name": "PT FA (fiktif)",
        "period_start": "2026-01-01", "period_end": "2026-12-31"})  # fmt: skip
    assert r.status_code == 201, r.text
    far = _ingest_with_suggestions(client, tpls["fixed-asset-register"]["id"],
                                   fix / "far_maju_bersama.csv", r.json()["id"])  # fmt: skip
    assert far["row_count"] == 6
    for bad in ({"fa_additions_disposals": {"first_month": "Next"}},
                {"fa_depreciation_recalc": {"period_start": "2027-01-01"}}):  # fmt: skip
        r = client.post(f"/uploads/{far['upload_id']}/audit", headers=H, json={"params": bad})
        assert r.status_code == 400, r.text

    r = client.post(f"/uploads/{far['upload_id']}/audit", headers=H, json={})
    assert r.status_code == 202, r.text
    run = sql("SELECT * FROM audit_runs WHERE id = %s", (r.json()["run_id"],))[0]
    assert run["test_codes"] == ["fa_depreciation_recalc", "fa_additions_disposals"]
    period = {"period_start": "2026-01-01", "as_of": "2026-12-31"}
    assert run["params"] == {"fa_depreciation_recalc": period, "fa_additions_disposals": period}

    tpl = sql("SELECT template_id FROM uploads WHERE id = %s", (far["upload_id"],))[0]
    fields = sql("SELECT key, data_type FROM template_fields WHERE template_id = %s ORDER BY ord",
                 (tpl["template_id"],))  # fmt: skip
    rows = sql("SELECT row_index, data FROM raw_rows WHERE upload_id = %s ORDER BY row_index",
               (far["upload_id"],))  # fmt: skip
    res = run_audit(build_frame(rows, fields), run["roles"], run["test_codes"], run["params"], {})
    by = {tr.test_code: tr.findings for tr in res.results}
    dep = by["fa_depreciation_recalc"]
    assert dep[0].data["expected_charge"] == 2.1e8
    assert [f.data["asset"] for f in dep if f.data["kind"] == "difference"] == ["AT-MSN-0012"]
    s = by["fa_additions_disposals"][0].data
    assert (s["opening_cost"], s["additions_cost"], s["disposals_cost"]) == (2.28e9, 1.2e8, 2.4e8)
