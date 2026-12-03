# Build with context = repo root (see docker-compose.yml): the engine is a
# path dependency at apps/engine and must be inside the build context.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_HTTP_TIMEOUT=300 DB_DIR=/app/db
RUN pip install --no-cache-dir uv
WORKDIR /app

COPY apps/engine /app/engine
COPY apps/api /app/api
COPY db /app/db
WORKDIR /app/api
# Downloads are kept between builds (also failed ones): slow or broken connections resume per package.
RUN --mount=type=cache,target=/root/.cache/uv uv sync --no-dev   # [tool.uv.sources] resolves audit-engine -> ../engine

RUN useradd -m appuser && mkdir -p /data/uploads && chown appuser /data/uploads
USER appuser
EXPOSE 8000
# Run from the synced venv directly (`uv run` would re-sync dev deps at start).
CMD ["/app/api/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
