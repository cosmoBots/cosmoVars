"""Health endpoint, available since M0 (REQ-SVC-004)."""

from __future__ import annotations

import pytest

import cosmovars
from cosmovars.service.app import health_payload

pytestmark = [pytest.mark.milestone("M0"), pytest.mark.req("REQ-SVC-004")]


def test_health_payload() -> None:
    assert health_payload()["status"] == "ok"
    assert health_payload()["version"] == cosmovars.__version__


def test_health_endpoint() -> None:
    pytest.importorskip("starlette")
    pytest.importorskip("httpx")
    from starlette.testclient import TestClient

    from cosmovars.service import create_app

    response = TestClient(create_app()).get("/health")
    assert response.status_code == 200
    assert response.json() == health_payload()
