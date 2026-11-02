"""Table views: relative names inside a table, qualified everywhere else (ADR-0002)."""

from __future__ import annotations

from typing import Any

import pytest

from cosmovars import ModelError, ParamType, Store, TableView
from cosmovars.overlay import ParameterSpace


class RecordingSpace(ParameterSpace):
    """Records the qualified calls a view makes, without any real evaluation."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def tables(self) -> list[str]:
        return ["chasis", "ligero.chasis"]

    def set(self, ref: str, expression: str, **kwargs: Any) -> None:  # type: ignore[override]
        self.calls.append(("set", ref, expression, kwargs))

    def delete(self, ref: str) -> None:
        self.calls.append(("delete", ref))

    def rename(self, ref: str, new_name: str) -> None:
        self.calls.append(("rename", ref, new_name))

    def value(self, ref: str) -> Any:
        return ("value", ref)


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-TAB-005")
@pytest.mark.parametrize("table", ["chasis", "ligero.chasis"])
def test_view_qualifies_relative_names(table: str) -> None:
    space = RecordingSpace()
    view = space.table(table)
    view.set("largo", "1200[mm]", unit="mm")
    view.rename("largo", "longitud")
    view.delete("longitud")
    assert view.value("ancho") == ("value", f"{table}.ancho")
    assert space.calls == [
        ("set", f"{table}.largo", "1200[mm]",
         {"type": None, "unit": "mm", "description": None, "tags": None, "locked": None,
          "tolerance": None, "uncertainty": None, "min": None, "max": None}),
        ("rename", f"{table}.largo", "longitud"),
        ("delete", f"{table}.longitud"),
    ]  # fmt: skip


@pytest.mark.milestone("M0")
def test_view_rejects_qualified_names() -> None:
    view = RecordingSpace().table("chasis")
    with pytest.raises(ModelError):
        view.set("otra.largo", "1")


@pytest.mark.milestone("M0")
def test_view_of_missing_table() -> None:
    with pytest.raises(ModelError):
        RecordingSpace().table("nada")


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-TAB-001")
def test_create_table_returns_a_live_view() -> None:
    store = Store()
    chasis = store.create_table("chasis")
    assert isinstance(chasis, TableView)
    chasis.set("largo", "1200[mm]", unit="mm")
    chasis.set("margen", "15[mm]", unit="mm")
    chasis.set("largo_total", "largo + 2 * margen", unit="mm")
    assert chasis.value("largo_total") == store.value("chasis.largo_total") == 1230
    store.set("chasis.margen", "20[mm]", unit="mm")
    assert chasis.value("largo_total") == 1240  # live, not a copy
    assert sorted(chasis.names()) == ["largo", "largo_total", "margen"]
    assert store.table("chasis").parameter("largo").type is ParamType.FLOAT


@pytest.mark.milestone("M3")
@pytest.mark.req("REQ-OVL-001")
def test_views_work_on_sessions() -> None:
    store = Store()
    store.create_table("chasis").set("largo", "1")
    with store.session() as s:
        s.table("chasis").set("largo", "2")
        assert s.table("chasis").value("largo") == 2
        assert store.table("chasis").value("largo") == 1
