"""Stores served by one service instance and the snapshot payload (REQ-SVC-007).

Only the core: these run without the ``service`` extra. Like the rest of the service, they
are not part of the pyodide suite (REQ-NFR-005 covers the core in library mode).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cosmovars import ModelError, ParamType, Store
from cosmovars.service.stores import (
    MAX_REFS,
    StoreRegistry,
    UnknownStoreError,
    parse_refs,
    snapshot_payload,
)

pytestmark = [pytest.mark.milestone("M2", step=2), pytest.mark.req("REQ-SVC-007")]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    s = Store.open(tmp_path / "proj.cvstore")
    s.create_table("geom")
    s.set("geom.ancho", "120[mm]", unit="mm")
    s.set("geom.area", "ancho**2", unit="cm**2")
    s.set("geom.m", "rho * 2")
    s.set("geom.label", '"A"', type=ParamType.STR)
    return tmp_path


def test_payload_has_values_errors_and_missing(root: Path) -> None:
    store = StoreRegistry(root).get("proj")
    refs = ["geom.ancho", "geom.area", "geom.m", "geom.label", "geom.nope", "not a ref"]
    assert snapshot_payload(store, refs) == {
        "revision": 5,
        "values": {
            "geom.ancho": {"value": 120, "unit": "mm", "status": "ok", "expression": "120[mm]"},
            "geom.area": {"value": 144, "unit": "cm**2", "status": "ok", "expression": "ancho**2"},
            "geom.m": {
                "value": None,
                "unit": None,
                "status": "error",
                "expression": "rho * 2",
                "error": {
                    "code": "unresolved_reference",
                    "message": "unresolved reference: geom.rho",
                },
            },
            "geom.label": {"value": "A", "unit": None, "status": "ok", "expression": '"A"'},
        },
        "missing": ["geom.nope", "not a ref"],
    }


def test_stores_are_reopened_when_their_files_change(root: Path) -> None:
    registry = StoreRegistry(root)
    first = registry.get("proj")
    assert registry.get("proj") is first  # unchanged: the same store
    Store.open(root / "proj.cvstore").set("geom.ancho", "130[mm]")  # e.g. the CLI
    again = registry.get("proj")
    assert again is not first
    assert again.value("geom.ancho") == pytest.approx(130)


def test_unknown_and_invalid_names(root: Path) -> None:
    registry = StoreRegistry(root)
    (root / "plain.cvstore").mkdir()
    for name in ("nope", "plain", "../proj", "proj.cvstore", ""):
        with pytest.raises(UnknownStoreError):
            registry.get(name)
    assert not (root / "nope.cvstore").exists()  # a read never creates a store
    assert registry.names() == ["proj"]


def test_a_broken_store_fails_alone(root: Path) -> None:
    Store.open(root / "other.cvstore").create_table("t")
    (root / "other.cvstore" / "tables" / "t.json").write_text("{", encoding="utf-8")
    registry = StoreRegistry(root)
    with pytest.raises(ModelError, match=r"tables/t.json"):
        registry.get("other")
    assert registry.get("proj").value("geom.ancho") == pytest.approx(120)


def test_parse_refs() -> None:
    assert parse_refs(" a.b, c.d ,a.b,, ") == ["a.b", "c.d"]
    for text in (None, "", " , "):
        with pytest.raises(ValueError, match="refs is required"):
            parse_refs(text)
    with pytest.raises(ValueError, match="too many"):
        parse_refs(",".join(f"t.p{i}" for i in range(MAX_REFS + 1)))


@pytest.mark.milestone("M2", step=3)
def test_sqlite_stores_are_served_and_reopened(root: Path) -> None:
    Store.open(root / "plant.sqlite3").create_table("t")
    registry = StoreRegistry(root)
    assert registry.names() == ["plant", "proj"]
    first = registry.get("plant")
    assert registry.get("plant") is first
    Store.open(root / "plant.sqlite3").set("t.a", "2")  # e.g. the CLI
    again = registry.get("plant")
    assert again is not first
    assert again.value("t.a") == 2
    with pytest.raises(UnknownStoreError):
        registry.get("nope")
    assert not (root / "nope.sqlite3").exists()  # a read never creates a store


@pytest.mark.milestone("M2", step=3)
def test_a_name_with_two_stores_is_an_error(root: Path) -> None:
    Store.open(root / "proj.sqlite3")
    with pytest.raises(ModelError, match=r"proj.cvstore and proj.sqlite3"):
        StoreRegistry(root).get("proj")
