"""RQ worker entrypoint. Consumes audit jobs from Redis and runs them."""

from __future__ import annotations

import os

from redis import Redis
from rq import Queue, Worker

QUEUE_NAME = "audit"


def main() -> None:
    redis = Redis.from_url(os.environ["REDIS_URL"])
    worker = Worker([Queue(QUEUE_NAME, connection=redis)], connection=redis)
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
