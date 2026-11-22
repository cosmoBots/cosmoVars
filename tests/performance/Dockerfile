# Linux environment for performance budgets and the profiling report (docs/testing.md).
# Sources are copied into the image (not bind-mounted): on Docker Desktop a bind mount
# adds file-system latency that would distort the import footprint. Only .perf/ is
# mounted, to collect the results. Rebuild after changing code: `--build`.
# PYTHON_VERSION selects the interpreter (3.12, 3.13, 3.14…); see compose.yml.
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
# Overrides .python-version (3.12) so uv uses the image's interpreter.
ARG PYTHON_VERSION

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/venv \
    UV_PYTHON=${PYTHON_VERSION} \
    PATH="/venv/bin:$PATH"

WORKDIR /src
# Dependencies first, in their own layer: rebuilt only when uv.lock or pyproject.toml
# change, not on every code change (installing every extra takes a while).
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --all-extras --no-install-project
COPY . .
# Bytecode compiled at build time, as an installed package would have it.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --all-extras \
    && python -m compileall -q src tests

CMD ["python", "-m", "tests.performance.report"]
