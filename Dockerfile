# cosmovars service image (ADR-0011). Single process serving the <name>.cvstore stores of
# the /data volume (ADR-0009). No authentication until M5: publish it on localhost or a
# private network only.
# Dependencies come from uv.lock, the same versions as development and CI.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    COSMOVARS_STORES=/data \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app
# Dependencies first, in their own layer: rebuilt only when uv.lock or pyproject.toml
# change, not on every code change.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --extra service --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --extra service \
    && useradd --system --home /app cosmovars \
    && mkdir -p /data && chown cosmovars /data

USER cosmovars
VOLUME ["/data"]
EXPOSE 8080

CMD ["uvicorn", "cosmovars.service.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
