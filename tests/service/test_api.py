"""REST API, contract and access control (ADR-0011, ADR-0012; both still Proposed).

The endpoints do not exist yet, so these tests fail with HTTP errors rather than
``NotImplementedError``: they use ``milestone("M5", any_failure=True)``. Shapes follow
the ``docs/api/openapi.yaml`` draft and will be revised with the ADRs.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.support import ROOT

pytest.importorskip("starlette")
pytest.importorskip("httpx")

from starlette.testclient import TestClient

from cosmovars.service import create_app

pytestmark = pytest.mark.milestone("M5", any_failure=True)

ADMIN = {"Authorization": "Bearer admin-token"}
READER = {"Authorization": "Bearer reader-token"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def put(client: TestClient, ref: str, expression: str, headers: dict[str, str]) -> Any:
    table, name = ref.split(".")
    return client.put(
        f"/tables/{table}/params/{name}", json={"expression": expression}, headers=headers
    )


@pytest.mark.req("REQ-SVC-001")
def test_crud_and_values(client: TestClient) -> None:
    assert client.post("/tables", json={"name": "t"}, headers=ADMIN).status_code == 201
    assert put(client, "t.a", "2[m]", ADMIN).status_code == 200
    assert put(client, "t.b", "a * 2", ADMIN).status_code == 200
    snapshot = client.get("/tables/t/snapshot", headers=ADMIN).json()
    assert snapshot["b"]["value"] == 4


@pytest.mark.req("REQ-SVC-002")
def test_served_contract_matches_the_documented_one(client: TestClient) -> None:
    yaml = pytest.importorskip("yaml")
    documented = yaml.safe_load((ROOT / "docs" / "api" / "openapi.yaml").read_text("utf-8"))
    served = client.get("/openapi.json").json()
    assert set(served["paths"]) == set(documented["paths"])


@pytest.mark.req("REQ-ACL-001")
def test_requests_need_a_token(client: TestClient) -> None:
    assert client.get("/tables").status_code == 401


@pytest.mark.req("REQ-ACL-002")
def test_per_table_permissions(client: TestClient) -> None:
    assert client.get("/tables/t/snapshot", headers=READER).status_code == 200
    assert put(client, "t.a", "1", READER).status_code == 403


@pytest.mark.req("REQ-ACL-003")
def test_read_only_table(client: TestClient) -> None:
    client.post("/tables", json={"name": "ref", "read_only": True}, headers=ADMIN)
    assert put(client, "ref.x", "1", ADMIN).status_code == 403


@pytest.mark.req("REQ-ACL-004")
def test_expressions_cannot_read_forbidden_tables(client: TestClient) -> None:
    client.post("/tables", json={"name": "secret"}, headers=ADMIN)
    put(client, "secret.k", "42", ADMIN)
    assert put(client, "t.leak", "secret.k", READER).status_code in {403, 422}
