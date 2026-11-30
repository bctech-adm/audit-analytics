# Build with context = repo root (see docker-compose.yml): the engine is a
# path dependency at apps/engine and must be inside the build context.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir uv
WORKDIR /app

COPY apps/engine /app/engine
COPY apps/api /app/api
WORKDIR /app/api
RUN uv sync --no-dev   # [tool.uv.sources] resolves audit-engine -> ../engine

RUN useradd -m appuser
USER appuser
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
