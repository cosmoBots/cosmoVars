"""Rich display in Jupyter and IPython: HTML and aligned text from the same rows
(ADR-0022)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from cosmovars import Store, _display

pytestmark = pytest.mark.milestone("M4")


class Printer:
    """The part of IPython's pretty printer that ``_repr_pretty_`` uses."""

    def __init__(self) -> None:
        self.output = ""

    def text(self, text: str) -> None:
        self.output += text


def pretty(obj: Any) -> str:
    printer = Printer()
    obj._repr_pretty_(printer, False)
    return printer.output


@pytest.fixture
def store() -> Store:
    store = Store()
    beam = store.create_table("beam", description="Simply supported beam")
    beam.set("length", "1200[mm]", description="Span between supports")
    beam.set("width", "40[mm]", tolerance="0.1[mm]")
    beam.set("area", "length * width", unit="m**2")
    material = store.create_table("aero.material")
    material.set("density", "2700[kg/m**3]")
    return store


def test_a_table_shows_its_parameters_with_relative_names(store: Store) -> None:
    text = pretty(store.table("beam"))
    lines = text.splitlines()
    assert lines[0].split() == ["parameter", "expression", "value", "unit", "tolerance"]
    assert lines[1] == "beam  Simply supported beam"
    assert lines[2].split() == ["length", "1200[mm]", "1200", "mm"]
    assert lines[4].split() == ["area", "length", "*", "width", "0.048", "m²"]
    assert "± 0.1" in lines[3]
    assert "density" not in text


def test_a_store_shows_every_table_under_its_own_header(store: Store) -> None:
    html = store._repr_html_()
    assert html.startswith('<table class="cv-table">')
    assert html.index(">aero.material<") < html.index(">beam <")
    assert html.count('class="cv-group"') == 2
    assert ">length * width</code>" in html


def test_each_table_starts_a_band_and_its_parameters_are_indented(store: Store) -> None:
    html = store._repr_html_()
    first, second = html.split('class="cv-group"')[1:]
    assert "background:" in first
    assert "border-top:" not in first.split("</tr>")[0]  # the header row is above it
    assert "border-top:" in second.split("</tr>")[0]
    assert "padding-left:1.4em" in first.split("</tr>")[1]  # first parameter


def test_empty_columns_are_left_out(store: Store) -> None:
    html = store._repr_html_()
    assert ">tolerance</th>" in html
    assert ">uncertainty</th>" not in html
    assert ">bounds</th>" not in html
    assert ">notices</th>" not in html


def test_the_description_is_a_tooltip_and_text_is_escaped() -> None:
    store = Store()
    table = store.create_table("t", description="<b>bold</b>")
    table.set("x", "1", description='a "quoted" <tip>')
    html = table._repr_html_()
    assert 'title="a &quot;quoted&quot; &lt;tip&gt;"' in html
    assert "&lt;b&gt;bold&lt;/b&gt;" in html
    assert "<b>" not in html


def test_an_error_is_shown_in_its_column_instead_of_raising() -> None:
    store = Store()
    table = store.create_table("t")
    table.set("x", "missing * 2")
    cells = pretty(table).splitlines()[2]
    assert "—" in cells
    assert "error: unresolved reference: t.missing" in cells
    assert ">notices</th>" in table._repr_html_()


def test_a_long_space_is_truncated_with_a_note(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_display, "MAX_ROWS", 3)
    store = Store()
    first = store.create_table("first")
    second = store.create_table("second")
    for name in "abc":
        first.set(name, "1")
        second.set(name, "2")
    text = pretty(store)
    assert "second" not in text
    assert text.endswith("… 3 more parameters: display one table at a time with table(name)")
    assert 'class="cv-more"' in store._repr_html_()


def test_an_empty_store_still_renders() -> None:
    store = Store()
    assert pretty(store).split() == ["parameter", "expression", "value"]
    assert "<tbody></tbody>" in store._repr_html_()


def test_repr_stays_short(store: Store) -> None:
    assert repr(store.table("beam")) == "<TableView beam>"


def test_a_session_and_a_revision_display_like_the_store(store: Store) -> None:
    with store.session() as session:
        session.set("beam.length", "1500[mm]")
        assert "1500" in pretty(session)
    assert store.head is not None
    revision = store.at(store.head)
    assert pretty(revision) == pretty(store)


def test_one_sided_bounds_read_as_inequalities() -> None:
    store = Store()
    table = store.create_table("t")
    table.set("low", "5", min="1")
    table.set("high", "5", max="9")
    table.set("both", "5", min="1", max="9")
    lines = pretty(table).splitlines()
    assert lines[2].endswith("≥ 1")
    assert lines[3].endswith("≤ 9")
    assert lines[4].endswith("[1, 9]")


def shown(html: str) -> list[tuple[str, str]]:
    """The shortened references in ``html``: (tooltip, shown)."""
    return re.findall(r'<span class="cv-ref" title="([^"]*)"[^>]*>([^<]*)</span>', html)


def test_references_to_other_tables_show_their_name_with_the_full_one_as_a_tooltip() -> None:
    store = Store()
    store.create_table("aero.wing").set("mass", "10[kg]")
    store.create_table("material").set("density", "2700[kg/m**3]")
    spar = store.create_table("aero.spar")
    spar.set("k", "2")
    spar.set("total", "k * root.aero.wing.mass  +  wing.mass * const.g0 / 1[m/s**2]")
    spar.set("rho", "root.material.density")
    html = spar._repr_html_()
    assert shown(html) == [
        ("aero.wing.mass", "mass"),
        ("aero.wing.mass", "mass"),
        ("material.density", "density"),
    ]
    assert "  +  " in html  # the rest stays as written
    assert "const.g0" in html
    assert "root.aero.wing.mass" in pretty(spar)  # text has no tooltip: in full


def test_a_shortened_name_never_collides_with_another_one() -> None:
    store = Store()
    store.create_table("material").set("density", "1")
    store.create_table("aero.material").set("density", "2")
    spar = store.create_table("aero.spar")
    spar.set("density", "3")
    spar.set("a", "density * root.material.density")
    spar.set("b", "material.density * root.material.density")
    rows = spar._repr_html_().split("<tr>")
    a, b = (next(row for row in rows if f">{name}</td>" in row) for name in "ab")
    assert shown(a) == [("material.density", "material.density")]
    assert shown(b) == [
        ("aero.material.density", "material.density"),
        ("material.density", "root.material.density"),
    ]


def test_inside_a_mount_root_is_the_root_of_the_mount(tmp_path: Path) -> None:
    corp = Store.open(tmp_path / "corp.sqlite3")
    corp.create_table("mat").set("rho", "2700[kg/m**3]")
    corp.create_table("parts.beam").set("mass", "root.mat.rho * 2[m**3]")
    host = Store()
    host.mount("corp", corp)
    assert shown(host.table("corp.parts.beam")._repr_html_()) == [("corp.mat.rho", "rho")]


@pytest.mark.parametrize(
    ("tolerance", "shown"),
    [
        ("0.1", "± 0.1"),
        (("0.021", "0"), "+0.021 / 0"),
        (("0", "-0.013"), "0 / -0.013"),
        (("-0.007", "-0.020"), "-0.007 / -0.02"),
    ],
)
def test_deviations_carry_their_sign(tolerance: Any, shown: str) -> None:
    store = Store()
    table = store.create_table("t")
    table.set("x", "20", tolerance=tolerance)
    assert pretty(table).splitlines()[2].endswith(shown)
