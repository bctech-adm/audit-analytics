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
    assert wb["JE-0"]["B18"].value == gl["dataset_sha256"]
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
    add("signoff", {"name": "C. Hartono", "date": "2027-02-06"}, "manager")
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    assert w["summary"]["je_exceptions"] == 1 and w["summary"]["fraud_indications"] == 1
    assert w["entries"]["je_test"][0]["result"] == "Pengecualian"
    assert w["entries"]["signoff"][0]["stale"] is False

    add("je_test", {"attributes": {k: "✓" for k in "ABCDE"}}, "SJ-0988")  # new version
    w = client.get(f"/engagements/{eid}/workpaper", headers=H).json()
    assert w["entries"]["je_test"][0]["result"] == "Memuaskan"
    assert w["entries"]["signoff"][0]["stale"] is True  # changed after sign-off
    hist = client.get(
        f"/engagements/{eid}/workpaper/history?kind=je_test&ref=SJ-0988", headers=H
    ).json()
    assert len(hist) == 2 and hist[1]["data"]["attributes"]["B"] == "✗"
    with pytest.raises(psycopg.errors.RaiseException):
        sql("UPDATE wp_entries SET author = 'x' WHERE engagement_id = %s", (eid,))
    assert sql("SELECT count(*) AS n FROM audit_log WHERE action = 'workpaper.je_test'"
               " AND params->>'engagement_id' = %s", (eid,))[0]["n"] == 2  # fmt: skip

    wb = load_workbook(io.BytesIO(client.get(f"/runs/{run_id}/kkp.xlsx", headers=H).content))
    je4 = wb["JE-4"]
    r = next(r for r in range(10, 30) if je4.cell(r, 2).value == "SJ-0988")
    assert [je4.cell(r, k).value for k in range(10, 15)] == ["✓"] * 5
    assert (
        wb["JE-6"]["D10"].value == "Indikasi" and wb["JE-0"]["B13"].value == "Seluruh jurnal FY2026"
    )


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
