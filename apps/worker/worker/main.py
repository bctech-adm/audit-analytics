"""RQ worker entrypoint. Consumes audit jobs from Redis and runs them."""

from __future__ import annotations

import os

from redis import Redis
from rq import Queue, SimpleWorker, Worker

QUEUE_NAME = "audit"


def main() -> None:
    redis = Redis.from_url(os.environ["REDIS_URL"])
    # Worker forks a work-horse per job (POSIX only); SimpleWorker runs in-process for
    # local development on Windows.
    worker_cls = SimpleWorker if os.name == "nt" else Worker
    worker = worker_cls([Queue(QUEUE_NAME, connection=redis)], connection=redis)
    worker.work()


if __name__ == "__main__":
    main()
