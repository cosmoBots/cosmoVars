"""``GET /v1/stores/{store}/snapshot``: the read the cosmoSys plugin uses (REQ-SVC-007)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("starlette")
pytest.importorskip("httpx")

from starlette.testclient import TestClient

from cosmovars import Store
from cosmovars.service import create_app
from cosmovars.service.app import STORES_ENV

pytestmark = [pytest.mark.milestone("M2", step=2), pytest.mark.req("REQ-SVC-007")]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    s = Store.open(tmp_path / "proj.cvstore")
    s.create_table("geom")
    s.set("geom.ancho", "120[mm]", unit="mm")
    return tmp_path


def test_snapshot(root: Path) -> None:
    client = TestClient(create_app(root))
    response = client.get("/v1/stores/proj/snapshot", params={"refs": "geom.ancho,geom.x"})
    assert response.status_code == 200
    body = response.json()
    assert body["revision"] == 2
    assert body["values"]["geom.ancho"]["value"] == 120
    assert body["missing"] == ["geom.x"]


def test_errors_are_json(root: Path) -> None:
    client = TestClient(create_app(root))
    assert client.get("/v1/stores/proj/snapshot").status_code == 400
    missing = client.get("/v1/stores/nope/snapshot", params={"refs": "a.b"})
    assert missing.status_code == 404
    assert missing.json() == {"error": "no store 'nope'"}
    (root / "proj.cvstore" / "store.json").write_text("{", encoding="utf-8")
    broken = client.get("/v1/stores/proj/snapshot", params={"refs": "a.b"})
    assert broken.status_code == 500
    assert "store.json" in broken.json()["error"]


def test_directory_from_the_environment(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What ``uvicorn cosmovars.service.app:create_app --factory`` uses."""
    monkeypatch.setenv(STORES_ENV, str(root))
    client = TestClient(create_app())
    assert client.get("/v1/stores/proj/snapshot?refs=geom.ancho").status_code == 200


def test_without_a_directory_only_health_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(STORES_ENV, raising=False)
    client = TestClient(create_app())
    assert client.get("/health").status_code == 200
    assert client.get("/v1/stores/proj/snapshot?refs=a.b").status_code == 404
