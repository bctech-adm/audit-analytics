"""Enqueue audit runs on RQ by string path (the API never imports the worker)."""

from __future__ import annotations

import os

JOB_PATH = "worker.jobs.run_audit_job"


def enqueue_audit(run_id: str) -> None:
    from redis import Redis
    from rq import Queue

    redis = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    Queue("audit", connection=redis).enqueue(JOB_PATH, run_id, job_timeout=3600)
