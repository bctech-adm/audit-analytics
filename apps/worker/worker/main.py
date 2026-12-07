"""RQ worker entrypoint. Consumes audit jobs from Redis and runs them."""

from __future__ import annotations

import logging
import os
import threading

from redis import Redis
from rq import Queue, SimpleWorker, Worker

from worker.jobs import reap_stale_runs

QUEUE_NAME = "audit"
REAP_EVERY_SECONDS = 300
log = logging.getLogger(__name__)


def _reap_forever() -> None:
    """Fail runs whose worker died (container kill, OOM-killed work-horse)."""
    while True:
        try:
            if reaped := reap_stale_runs():
                log.warning("reaped stale runs: %s", reaped)
        except Exception:
            log.exception("stale-run reaper failed")
        threading.Event().wait(REAP_EVERY_SECONDS)


def main() -> None:
    threading.Thread(target=_reap_forever, name="stale-run-reaper", daemon=True).start()
    redis = Redis.from_url(os.environ["REDIS_URL"])
    # Worker forks a work-horse per job (POSIX only); SimpleWorker runs in-process for
    # local development on Windows.
    worker_cls = SimpleWorker if os.name == "nt" else Worker
    worker = worker_cls([Queue(QUEUE_NAME, connection=redis)], connection=redis)
    worker.work()


if __name__ == "__main__":
    main()
