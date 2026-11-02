"""ASGI application factory.

Run a single worker: the process owns the store snapshots and the write lock (ADR-0006,
ADR-0009). ``uvicorn cosmovars.service.app:create_app --factory --workers 1``.
"""

from __future__ import annotations

from typing import Any

from cosmovars._features import require
from cosmovars._version import __version__
from cosmovars.semantics import ENGINE_SEMANTICS, FORMAT_VERSION


def health_payload() -> dict[str, Any]:
    """Body of ``GET /health`` (REQ-SVC-004)."""
    return {
        "status": "ok",
        "version": __version__,
        "format_version": FORMAT_VERSION,
        "engine_semantics": ENGINE_SEMANTICS,
    }


def create_app() -> Any:
    """Build the Starlette app. Only ``/health`` exists until M5."""
    applications = require("starlette.applications", extra="service", feature="the service")
    responses = require("starlette.responses", extra="service", feature="the service")
    routing = require("starlette.routing", extra="service", feature="the service")

    async def health(request: Any) -> Any:
        return responses.JSONResponse(health_payload())

    return applications.Starlette(routes=[routing.Route("/health", health, methods=["GET"])])
