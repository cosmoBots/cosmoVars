"""Tables, namespaces, renames and references between them (ADR-0005, ADR-0020)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ErrorCode,
    ModelError,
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
@pytest.mark.parametrize(
    "name", ["const", "ns.const", "const.t", "root", "ns.root", "root.t", "pi", "max", "if", "None"]
)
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


@pytest.mark.req("REQ-TAB-005", "REQ-EXP-003")
def test_namespaces_nest_and_absolute_references_start_with_root() -> None:
    s = Store()
    s.create_table("proy.geom")
    s.create_table("proy.sub.dims")
    s.create_table("t")
    s.set("proy.geom.ancho", "3")
    s.set("proy.sub.dims.alto", "root.proy.geom.ancho + 1")
    s.set("t.doble", "root.proy.geom.ancho * 2")
    assert s.value("t.doble") == 6
    assert s.value("proy.sub.dims.alto") == 4
    assert s.tables() == ["proy.geom", "proy.sub.dims", "t"]
    with pytest.raises(ModelError):
        s.create_table("a." * 9 + "t")  # deeper than MAX_NAMESPACE_DEPTH


@pytest.mark.req("REQ-TAB-006")
def test_table_name_references_stay_in_their_namespace() -> None:
    s = Store()
    s.create_table("mat")
    s.create_table("ns.geo")
    s.set("mat.rho", "1")
    s.set("ns.geo.m", "mat.rho")  # no ns.mat: no fallback to the root
    assert error_code(s.snapshot()["ns.geo.m"]) is ErrorCode.UNRESOLVED_REFERENCE
    s.set("ns.geo.root_m", "root.mat.rho")
    assert s.value("ns.geo.root_m") == 1
    s.create_table("ns.mat")
    s.set("ns.mat.rho", "2")
    assert s.value("ns.geo.m") == 2
    assert s.value("ns.geo.root_m") == 1  # creating ns.mat changes nothing for it


@pytest.mark.req("REQ-DEP-010")
def test_creating_and_deleting_a_table_resolves_and_breaks_references() -> None:
    s = Store()
    s.create_table("geo")
    s.set("geo.m", "mat.rho * 2")
    assert error_code(s.snapshot()["geo.m"]) is ErrorCode.UNRESOLVED_REFERENCE
    s.create_table("mat")
    s.set("mat.rho", "3")
    assert s.value("geo.m") == 6
    s.delete_table("mat")
    assert error_code(s.snapshot()["geo.m"]) is ErrorCode.UNRESOLVED_REFERENCE


@pytest.mark.req("REQ-TAB-007")
def test_a_table_and_a_namespace_cannot_share_a_name() -> None:
    s = Store()
    s.create_table("aero")
    with pytest.raises(ModelError, match="is a table"):
        s.create_table("aero.alas")
    s.create_table("ns.sub.t")
    for name in ("ns", "ns.sub"):
        with pytest.raises(ModelError, match="is a namespace"):
            s.create_table(name)
    s.create_table("ns.u")
    with pytest.raises(ModelError, match="is a namespace"):
        s.rename_table("ns.u", "sub")


@pytest.mark.req("REQ-TAB-002", "REQ-TAB-003")
def test_rename_table_rewrites_both_reference_forms() -> None:
    s = Store()
    s.create_table("aero.alas")
    s.create_table("aero.perfil")
    s.create_table("informe")
    s.set("aero.alas.cl", "1.2")
    s.set("aero.perfil.cl", "alas.cl * 2")
    s.set("informe.cl", "root.aero.alas.cl + 1")
    s.rename_table("aero.alas", "ala")
    assert s.parameter("aero.perfil.cl").expression == "ala.cl * 2"
    assert s.parameter("informe.cl").expression == "root.aero.ala.cl + 1"
    assert s.value("informe.cl") == pytest.approx(2.2)


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-TAB-004")
def test_list_and_find(store: Store) -> None:
    store.create_table("u")
    store.set("t.ancho", "1", tags={"geom"}, description="ancho del panel")
    store.set("u.masa", "2", tags={"mass"})
    assert store.tables() == ["t", "u"]
    assert store.find(tags={"geom"}) == ["t.ancho"]
    assert store.find("panel") == ["t.ancho"]
    assert store.find("masa") == ["u.masa"]


@pytest.fixture
def catalogue() -> Store:
    s = Store()
    for table in ("geom", "mass", "ligero.geom"):
        s.create_table(table)
    s.set("geom.ancho", "120[mm]", description="ancho del panel", tags={"geom"})
    s.set("geom.ancho_total", "ancho * 2")
    s.set("mass.masa", "2[kg]", description="Masa del Panel", tags={"mass", "calc"})
    s.set("ligero.geom.presion", "1[bar]", description="presión de prueba")
    return s


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-TAB-004")
@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("geom", ["geom.ancho", "geom.ancho_total", "ligero.geom.presion"]),  # the table too
        ("ancho", ["geom.ancho", "geom.ancho_total"]),
        ("PANEL", ["geom.ancho", "mass.masa"]),  # any case
        ("presion", ["ligero.geom.presion"]),  # any accent, both ways
        ("PRESIÓN", ["ligero.geom.presion"]),
        ("masa panel", ["mass.masa"]),  # every word, in any order
        ("panel masa", ["mass.masa"]),
        ("geom.anc", ["geom.ancho", "geom.ancho_total"]),  # one table, by its prefix
        ("nada", []),
    ],
)
def test_find_by_text(catalogue: Store, text: str, found: list[str]) -> None:
    assert catalogue.find(text) == found


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-TAB-004")
def test_find_by_tags_and_text(catalogue: Store) -> None:
    assert catalogue.find(tags={"mass", "calc"}) == ["mass.masa"]  # every tag
    assert catalogue.find(tags={"geom", "calc"}) == []
    assert catalogue.find(tags={"Mass"}) == []  # tags are exact
    assert catalogue.find("panel", tags={"geom"}) == ["geom.ancho"]
    with pytest.raises(TypeError, match="collection of tags"):
        catalogue.find(tags="geom")


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-TAB-004")
def test_find_without_criteria_lists_everything_in_reference_order(catalogue: Store) -> None:
    everything = ["geom.ancho", "geom.ancho_total", "mass.masa", "ligero.geom.presion"]
    assert catalogue.find() == catalogue.find("") == catalogue.find(" ") == everything
    catalogue.delete("geom.ancho_total")
    assert "geom.ancho_total" not in catalogue.find()
