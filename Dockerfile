FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    PORT=8080 \
    APP_ENV=local \
    EVENT_BUS=inprocess \
    STATE_STORE=sqlite \
    SQLITE_PATH=/tmp/orchestrator.db \
    GEMINI_MODE=mock

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY orchestrator ./orchestrator
COPY agents ./agents
COPY data ./data

EXPOSE 8080

CMD ["uv", "run", "--no-dev", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
