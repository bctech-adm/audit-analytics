# Build with context = repo root (see docker-compose.yml).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir uv
WORKDIR /app

COPY apps/engine /app/engine
COPY apps/worker /app/worker
WORKDIR /app/worker
RUN uv sync --no-dev

RUN useradd -m appuser
USER appuser
# Run from the synced venv directly (`uv run` would re-sync dev deps at start).
CMD ["/app/worker/.venv/bin/python", "-m", "worker.main"]
