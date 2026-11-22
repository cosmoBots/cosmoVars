"""ASGI application factory.

Run a single worker: the process owns the store snapshots and the write lock (ADR-0006,
ADR-0009). ``cosmovars serve <directory>``, or
``COSMOVARS_STORES=<directory> uvicorn cosmovars.service.app:create_app --factory --workers 1``.

No authentication until M5 (ADR-0012): listen on localhost or a private network only.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from cosmovars._features import require
from cosmovars._version import __version__
from cosmovars.errors import CosmovarsError
from cosmovars.semantics import ENGINE_SEMANTICS, FORMAT_VERSION
from cosmovars.service.stores import StoreRegistry, UnknownStoreError, parse_refs, snapshot_payload

#: Environment variable with the directory of stores, for ``uvicorn --factory``.
STORES_ENV = "COSMOVARS_STORES"


def health_payload() -> dict[str, Any]:
    """Body of ``GET /health`` (REQ-SVC-004)."""
    return {
        "status": "ok",
        "version": __version__,
        "format_version": FORMAT_VERSION,
        "engine_semantics": ENGINE_SEMANTICS,
    }


def create_app(stores: str | Path | None = None) -> Any:
    """Build the Starlette app.

    ``stores`` is the directory whose ``<name>.cvstore`` and ``<name>.sqlite3`` stores are
    served (default: the ``COSMOVARS_STORES`` environment variable). Without one, only
    ``/health`` exists.
    """
    applications = require("starlette.applications", extra="service", feature="the service")
    responses = require("starlette.responses", extra="service", feature="the service")
    routing = require("starlette.routing", extra="service", feature="the service")

    def error(status: int, message: str) -> Any:
        return responses.JSONResponse({"error": message}, status_code=status)

    async def health(request: Any) -> Any:
        return responses.JSONResponse(health_payload())

    routes = [routing.Route("/health", health, methods=["GET"])]
    root = stores if stores is not None else os.environ.get(STORES_ENV)
    if root is not None:
        registry = StoreRegistry(root)

        def snapshot(request: Any) -> Any:  # sync: Starlette runs it in its threadpool
            name = request.path_params["store"]
            try:
                refs = parse_refs(request.query_params.get("refs"))
            except ValueError as exc:
                return error(400, str(exc))
            try:
                store = registry.get(name)
            except UnknownStoreError as exc:
                return error(404, str(exc))
            except CosmovarsError as exc:  # a store whose files cannot be read
                return error(500, f"store {name!r}: {exc}")
            return responses.JSONResponse(snapshot_payload(store, refs))

        routes.append(routing.Route("/v1/stores/{store}/snapshot", snapshot, methods=["GET"]))
    return applications.Starlette(routes=routes)
