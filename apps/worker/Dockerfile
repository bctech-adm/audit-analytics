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
CMD ["uv", "run", "python", "-m", "worker.main"]
