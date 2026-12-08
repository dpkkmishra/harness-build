# syntax=docker/dockerfile:1
# Image for the Harness Builder API (FastAPI). Build it from this folder:
#   docker build -t harness-builder-api backend

FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Third-party dependencies first, so this layer is reused until the lockfile changes.
COPY pyproject.toml uv.lock ./
COPY harness/pyproject.toml harness/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-workspace --package harness-builder-api

# Then the two workspace packages themselves.
COPY harness harness
COPY api api
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --package harness-builder-api

FROM python:3.15-slim
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8080
# Cloud Run provides PORT; 8080 is the default for local runs.
# The WebSocket frame limit backs up the application's own, smaller message limit.
CMD ["sh", "-c", "exec uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8080} --ws-max-size 1048576"]
