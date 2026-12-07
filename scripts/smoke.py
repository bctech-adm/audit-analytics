"""End-to-end smoke test against a running stack (see `make smoke`). Stdlib only.

define template -> generate Excel -> upload sample bank statement -> mapping
(suggested, then confirmed) -> validation -> ingest (+hash) -> audit run
(duplicates, benford, gaps) -> findings stored + audit_log filled.
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

API = os.environ.get("SMOKE_API_URL", f"http://127.0.0.1:{os.environ.get('API_HOST_PORT', '8000')}")
KEY = os.environ.get("SEED_API_KEY", "dev-api-key")
ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "scripts" / "fixtures" / "mutasi_rekening.csv"
SEED = ROOT / "db" / "seed" / "templates" / "bank-statement.v1.json"
TESTS = ["duplicates", "benford", "gaps"]


def call(method: str, path: str, body=None, headers=None, raw=False):
    data = None
    hdrs = {"X-API-Key": KEY, **(headers or {})}
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode()
        hdrs["Content-Type"] = "application/json"
    elif isinstance(body, bytes):
        data = body
    req = urllib.request.Request(API + path, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            payload = r.read()
            return r.status, (payload if raw else json.loads(payload or b"null"))
    except urllib.error.HTTPError as e:
        sys.exit(f"FAIL {method} {path} -> {e.code}: {e.read().decode(errors='replace')}")


def multipart(fields: dict[str, str], file_field: str, filename: str, content: bytes):
    boundary = uuid.uuid4().hex
    buf = io.BytesIO()
    for k, v in fields.items():
        buf.write(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    buf.write(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
        f'filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'.encode()
    )
    buf.write(content + f"\r\n--{boundary}--\r\n".encode())
    return buf.getvalue(), {"Content-Type": f"multipart/form-data; boundary={boundary}"}


def check(cond: bool, msg: str) -> None:
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        sys.exit(1)


def main() -> None:
    print(f"smoke against {API}")
    for _ in range(60):
        try:
            with urllib.request.urlopen(API + "/health", timeout=3) as r:
                if r.status == 200:
                    break
        except OSError:
            pass
        time.sleep(2)
    else:
        sys.exit("FAIL api never became healthy")
    check(True, "GET /health -> 200")

    # 1. define template (new version of the bank-statement definition)
    tpl = json.loads(SEED.read_text(encoding="utf-8"))
    tpl["code"] = "bank-statement-smoke"
    tpl["version"] = int(time.time())
    status, t = call("POST", "/templates", tpl)
    check(status == 201 and len(t["fields"]) == len(tpl["fields"]), f"template defined id={t['id']}")

    # 2. generate Excel
    status, xlsx = call("GET", f"/templates/{t['id']}/excel", raw=True)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        wb = z.read("xl/workbook.xml").decode()
    check(
        status == 200 and 'name="Data"' in wb and 'name="Petunjuk"' in wb,
        f"Excel generated ({len(xlsx)} bytes, sheets Data+Petunjuk)",
    )

    # 3. upload sample bank statement (raw format, ID locale)
    content = SAMPLE.read_bytes()
    body, hdrs = multipart({"template_id": t["id"]}, "file", SAMPLE.name, content)
    status, up = call("POST", "/uploads", body, hdrs)
    check(status == 201 and up["status"] == "uploaded", f"uploaded id={up['id']}")
    check(len(up["file_sha256"]) == 64, f"file_sha256={up['file_sha256']}")

    # 4. mapping: take the suggestions, confirm them (human step simulated)
    _, detail = call("GET", f"/uploads/{up['id']}")
    rules = [
        {"source_column": s["source_column"], "target_field": s["target_field"],
         "transform": s["transform"] or {"kind": "rename"}}
        for s in detail["suggestions"]
        if s["target_field"]
    ]
    for r in rules:
        print(f"         {r['source_column']!s:>10} -> {r['target_field']:<16} {r['transform']}")
    required = {f["key"] for f in tpl["fields"] if f["required"]}
    check(required <= {r["target_field"] for r in rules}, "suggestions cover all required fields")

    # 5+6. confirm -> validate -> ingest
    status, res = call("POST", f"/uploads/{up['id']}/mapping", {"rules": rules, "confirmed_by": "smoke"})
    v = res["validation"]
    print(f"         validation: errors={v['errors']} warnings={v['warnings']}")
    check(res["status"] == "ingested", "validated + ingested")
    expected_rows = len(content.decode().strip().splitlines()) - 1
    check(res["row_count"] == expected_rows, f"row_count={res['row_count']}")
    check(len(res["dataset_sha256"] or "") == 64, f"dataset_sha256={res['dataset_sha256']}")

    # 7. audit run
    status, run = call("POST", f"/uploads/{up['id']}/audit", {"test_codes": TESTS})
    check(status == 202, f"audit enqueued run_id={run['run_id']}")
    for _ in range(90):
        _, r = call("GET", f"/runs/{run['run_id']}")
        if r["status"] in ("done", "failed"):
            break
        time.sleep(1)
    check(r["status"] == "done", f"run finished status={r['status']} error={r.get('error')}")
    check(r["dataset_sha256"] == res["dataset_sha256"], "run verified dataset hash")

    # 8. findings stored
    _, findings = call("GET", f"/runs/{run['run_id']}/findings")
    by_test: dict[str, list] = {}
    for f in findings:
        by_test.setdefault(f["test_code"], []).append(f)
    for code in TESTS:
        for f in by_test.get(code, []):
            print(f"         [{code}] {f['severity']}: {f['summary']}")
    check(all(by_test.get(c) for c in TESTS), "findings stored for duplicates, benford, gaps")
    check(
        any(125 in f["data"].get("missing", []) for f in by_test["gaps"]),
        "gaps found missing TRX-000125",
    )
    check(any(len(f["row_refs"]) == 2 for f in by_test["duplicates"]), "duplicate TRX-000112 found")

    # 9. audit trail
    _, log = call("GET", f"/audit-log?upload_id={up['id']}&limit=500")
    actions = [e["action"] for e in log]
    for a in ("upload.create", "mapping.confirm", "validation.run", "ingest", "audit.enqueue"):
        check(a in actions, f"audit_log has {a}")
    _, runlog = call("GET", f"/audit-log?run_id={run['run_id']}&limit=500")
    run_actions = [e["action"] for e in runlog]
    check(run_actions.count("audit.test") == len(TESTS), "audit_log has audit.test x3")
    check("audit.run" in run_actions, "audit_log has audit.run")
    print(f"bank-statement OK: {len(findings)} findings, {len(set(actions) | set(run_actions))} action types")
    smoke_je()
    print("SMOKE OK")


def ingest_suggested(template_id: str, path: Path, engagement_id: str) -> dict:
    body, hdrs = multipart(
        {"template_id": template_id, "engagement_id": engagement_id}, "file", path.name, path.read_bytes()
    )
    status, up = call("POST", "/uploads", body, hdrs)
    check(status == 201, f"uploaded {path.name}")
    rules = [
        {"source_column": s["source_column"], "target_field": s["target_field"], "transform": s["transform"]}
        for s in up["suggestions"]
        if s["target_field"]
    ]
    _, res = call("POST", f"/uploads/{up['id']}/mapping", {"rules": rules, "confirmed_by": "smoke"})
    check(res["status"] == "ingested", f"{path.name} ingested rows={res['row_count']}")
    return {**res, "id": up["id"]}


def smoke_je() -> None:
    """Journal-entry testing E2E: numbers must equal the sample KKP (PT Maju Bersama)."""
    je = ROOT / "scripts" / "fixtures" / "je"
    _, tpls = call("GET", "/templates")
    by_code = {t["code"]: t for t in tpls}
    status, eng = call("POST", "/engagements", {
        "client_name": "PT Maju Bersama (fiktif) — smoke",
        "period_start": "2026-01-01",
        "period_end": "2026-12-31",
        "overall_materiality": 2_000_000_000,
        "performance_materiality": 1_500_000_000,
        "screening_params": {
            "estimate_prefixes": ["1209", "2301"],
            "unusual_users": ["dir01", "itadmin"],
            "round_multiple": 100_000_000,
            "account_pairs": [{"debit_prefix": "12", "credit_prefix": "6", "label": "Dr Piutang – Cr Beban"}],
        },
    })  # fmt: skip
    check(status == 201, f"engagement created id={eng['id']}")
    ingest_suggested(by_code["trial-balance"]["id"], je / "tb_maju_bersama.csv", eng["id"])
    gl = ingest_suggested(by_code["general-ledger"]["id"], je / "gl_maju_bersama.csv", eng["id"])
    status, run = call("POST", f"/uploads/{gl['id']}/audit", {})
    check(status == 202, f"JE run enqueued run_id={run['run_id']}")
    for _ in range(90):
        _, r = call("GET", f"/runs/{run['run_id']}")
        if r["status"] in ("done", "failed"):
            break
        time.sleep(1)
    check(r["status"] == "done", f"JE run finished status={r['status']} error={r.get('error')}")
    _, ov = call("GET", f"/engagements/{eng['id']}/overview")
    s = {k: v["data"] for k, v in ov["summaries"].items()}
    check(s["je_balance"]["journal_count"] == 13, "JE-2: 13 journals, balanced")
    check(s["tb_rollforward"]["exception_count"] == 0, "JE-2: rollforward complete (0 differences)")
    scr = s["je_risk_screening"]
    check((scr["flagged_journals"], scr["priority_journals"]) == (7, 6), "JE-3: 7 journals >=1 criterion, 6 >=2")
    con = s["contra_accounts"]
    check(con["pair_count"] > 0 and bool(con["untestable"]), "JE-3B: contra pairs listed, rarity untestable on 13 journals")
    status, xlsx = call("GET", f"/runs/{run['run_id']}/kkp.xlsx", raw=True)
    with zipfile.ZipFile(io.BytesIO(xlsx)) as z:
        wb = z.read("xl/workbook.xml").decode()
    check(status == 200 and 'name="JE-3B"' in wb and 'name="JE-4"' in wb and 'name="Data_GL"' in wb, f"KKP workbook exported ({len(xlsx)} bytes)")

    # phase 2: working paper entries (insert-only versions) + sign-off
    def wp(kind, ref, data):
        st, e = call("POST", f"/engagements/{eng['id']}/workpaper",
                     {"kind": kind, "ref": ref, "data": data, "author": "smoke"})  # fmt: skip
        check(st == 201, f"workpaper {kind} {e['ref']} saved")
        return e

    wp("je_test", "GJ-1010", {"attributes": {"A": "✗", "B": "✗", "C": "✗", "D": "N/A", "E": "✗"}})
    wp("finding", None, {"journal_ref": "GJ-1010", "description": "Jurnal tanpa dokumen oleh itadmin",
                         "category": "Indikasi kecurangan", "misstatement": 200_000_000})  # fmt: skip
    # sign-off needs a logged-in user (A1): throwaway staff user on the team, then sign "prepared"
    email = f"smoke-{int(time.time())}@demo.local"
    _, u = call("POST", "/users", {"email": email, "name": "Smoke Staff", "role": "staff",
                                   "password": "smoke-12345"})  # fmt: skip
    call("PUT", f"/engagements/{eng['id']}/members", {"user_ids": [u["id"]]})
    _, tok = call("POST", "/auth/login", {"email": email, "password": "smoke-12345"})
    st, so = call("POST", f"/engagements/{eng['id']}/workpaper",
                  {"kind": "signoff", "ref": "prepared", "data": {}},
                  headers={"Authorization": f"Bearer {tok['token']}"})  # fmt: skip
    check(st == 201 and so["data"]["name"] == "Smoke Staff", "sign-off by logged-in staff user")
    _, w = call("GET", f"/engagements/{eng['id']}/workpaper")
    check(w["summary"]["je_exceptions"] == 1 and w["summary"]["fraud_indications"] == 1,
          "workpaper summary: 1 exception, 1 fraud indication")  # fmt: skip
    check(w["entries"]["signoff"][0]["stale"] is False, "sign-off bound to current state hash")


if __name__ == "__main__":
    main()
