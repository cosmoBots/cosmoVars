# Linux environment for performance budgets and the profiling report (docs/testing.md).
# Sources are copied into the image (not bind-mounted): on Docker Desktop a bind mount
# adds file-system latency that would distort the import footprint. Only .perf/ is
# mounted, to collect the results. Rebuild after changing code: `--build`.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/venv \
    PATH="/venv/bin:$PATH"

WORKDIR /src
COPY . .
# Bytecode compiled at build time, as an installed package would have it.
RUN uv sync --locked --all-extras \
    && python -m compileall -q src tests

CMD ["python", "-m", "tests.performance.report"]
