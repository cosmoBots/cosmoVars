"""Tables, namespaces, renames and relative references (ADR-0005, ADR-0010)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ErrorCode,
    ModelError,
    ReferenceRetargetedWarning,
    Store,
)
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-TAB-001")
def test_table_names_are_unique(store: Store) -> None:
    with pytest.raises(ModelError):
        store.create_table("t")
    with pytest.raises(ModelError):
        store.create_table("not valid")


@pytest.mark.req("REQ-PAR-001", "REQ-EXP-013")
@pytest.mark.parametrize("name", ["const", "ns.const", "const.t", "pi", "max", "if", "None"])
def test_reserved_table_and_namespace_names(store: Store, name: str) -> None:
    with pytest.raises(ModelError):
        store.create_table(name)


@pytest.mark.req("REQ-TAB-002")
def test_create_rename_delete_tables_and_parameters(store: Store) -> None:
    store.set("t.a", "1")
    store.create_table("u")
    store.set("u.b", "t.a + 1")
    store.rename_table("t", "base")
    assert store.parameter("u.b").expression == "base.a + 1"
    store.rename("base.a", "alpha")
    assert store.value("u.b") == 2
    store.delete("u.b")
    store.delete_table("u")
    assert store.tables() == ["base"]


@pytest.mark.req("REQ-TAB-003")
def test_rename_rewrites_references_across_the_store(store: Store) -> None:
    store.create_table("u")
    store.set("t.largo", "2")
    store.set("t.area", "largo  *  largo")
    store.set("u.vol", "t.largo*3")
    store.rename("t.largo", "longitud")
    assert store.parameter("t.area").expression == "longitud  *  longitud"
    assert store.parameter("u.vol").expression == "t.longitud*3"


@pytest.mark.req("REQ-TAB-003")
def test_delete_leaves_dependents_in_error(store: Store) -> None:
    store.set("t.a", "1")
    store.set("t.b", "a + 1")
    store.delete("t.a")
    assert error_code(store.snapshot()["t.b"]) is ErrorCode.UNRESOLVED_REFERENCE


@pytest.mark.req("REQ-TAB-005")
def test_namespaced_reference() -> None:
    s = Store()
    s.create_table("proy.geom")
    s.create_table("t")
    s.set("proy.geom.ancho", "3")
    s.set("t.doble", "proy.geom.ancho * 2")
    assert s.value("t.doble") == 6


@pytest.mark.req("REQ-TAB-006")
def test_relative_reference_resolves_namespace_first() -> None:
    s = Store()
    s.create_table("mat")
    s.create_table("ns.mat")
    s.create_table("ns.geo")
    s.set("mat.rho", "1")
    s.set("ns.mat.rho", "2")
    s.set("ns.geo.m", "mat.rho")
    assert s.value("ns.geo.m") == 2


@pytest.mark.req("REQ-DEP-010", "REQ-TAB-007")
def test_creating_a_table_retargets_relative_references_with_warning() -> None:
    s = Store()
    s.create_table("mat")
    s.create_table("ns.geo")
    s.set("mat.rho", "1")
    s.set("ns.geo.m", "mat.rho")
    assert s.value("ns.geo.m") == 1
    with pytest.warns(ReferenceRetargetedWarning):
        s.create_table("ns.mat")  # the table decides, even before it has the parameter
    assert error_code(s.snapshot()["ns.geo.m"]) is ErrorCode.UNRESOLVED_REFERENCE
    s.set("ns.mat.rho", "2")
    assert s.value("ns.geo.m") == 2
    with pytest.warns(ReferenceRetargetedWarning):
        s.delete_table("ns.mat")
    assert s.value("ns.geo.m") == 1


@pytest.mark.milestone("M2")
@pytest.mark.req("REQ-TAB-004")
def test_list_and_find(store: Store) -> None:
    store.create_table("u")
    store.set("t.ancho", "1", tags={"geom"}, description="ancho del panel")
    store.set("u.masa", "2", tags={"mass"})
    assert store.tables() == ["t", "u"]
    assert store.find(tags={"geom"}) == ["t.ancho"]
    assert store.find("panel") == ["t.ancho"]
    assert store.find("masa") == ["u.masa"]
