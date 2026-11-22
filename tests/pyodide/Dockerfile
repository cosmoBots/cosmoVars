# Core test suite inside pyodide, in Node (REQ-NFR-005, docs/testing.md).
#   docker compose --profile pyodide run --build --rm pyodide
# The repository is mounted read-only at /repo (compose.yml). pyodide, its packages and
# the hypothesis wheels are downloaded when the image is built, so runs need no network.
FROM node:22-slim

ARG PYODIDE_VERSION=314.0.7
# As in uv.lock: hypothesis is not part of the pyodide distribution.
ENV HYPOTHESIS=6.170.14 SORTEDCONTAINERS=2.4.0
WORKDIR /pyodide
RUN npm install --silent --no-audit --no-fund "pyodide@${PYODIDE_VERSION}"
COPY run.mjs .
RUN node run.mjs --prepare 2>&1 | cut -c1-300

CMD ["node", "run.mjs", "/repo/tests/pyodide/run_tests.py"]
