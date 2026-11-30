"""FastAPI entrypoint. Thin layer: it enqueues audit runs, never runs them.

Routes are stubs to be filled following docs/WORKFLOW.md. Keep heavy work in
the worker; the API only validates requests, persists, and enqueues.
"""

from __future__ import annotations

from fastapi import FastAPI

app = FastAPI(title="audit-analytics API")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# --- Stubs (see docs/WORKFLOW.md) ------------------------------------------
# POST /templates                 create a template definition
# GET  /templates/{id}/excel      download the guided Excel (engine.templates.generator)
# POST /uploads                   receive file/API payload -> store original + hash
# POST /uploads/{id}/mapping      save confirmed mapping profile, transform, validate
# POST /uploads/{id}/audit        enqueue an audit run (returns run_id)
# GET  /runs/{id}                 run status + findings summary
# ---------------------------------------------------------------------------
