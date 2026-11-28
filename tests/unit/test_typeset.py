"""Units as they are printed in the Jupyter display (ADR-0022, REQ-EXP-012)."""

from __future__ import annotations

import pytest

from cosmovars import Store
from cosmovars.units import _typeset, native

pytestmark = [pytest.mark.milestone("M4"), pytest.mark.req("REQ-EXP-012")]


@pytest.mark.parametrize(
    ("written", "text", "html"),
    [
        ("mm", "mm", "mm"),
        ("kg/m**3", "kg/m³", "kg/m<sup>3</sup>"),
        ("N*m", "N·m", "N·m"),
        ("kg*m**2/s**2", "kg·m²/s²", "kg·m<sup>2</sup>/s<sup>2</sup>"),
        ("W/m**2/K", "W/(m²·K)", "W/(m<sup>2</sup>·K)"),
        ("1/s", "1/s", "1/s"),
        ("s**-1", "s⁻¹", "s<sup>−1</sup>"),
        ("um", "µm", "µm"),
        ("ohm", "Ω", "Ω"),
        ("kohm", "kΩ", "kΩ"),
        ("uohm", "µΩ", "µΩ"),
        ("deg/s", "°/s", "°/s"),
        ("degC", "°C", "°C"),
        ("delta_degF", "Δ°F", "Δ°F"),
        ("percent", "%", "%"),
        ("dBuV", "dBµV", "dBµV"),
        ("min", "min", "min"),
    ],
)
def test_units_are_typeset(written: str, text: str, html: str) -> None:
    assert _typeset.to_text(written) == text
    assert _typeset.to_html(written) == html.replace("<sup>", _typeset.SUP)


@pytest.mark.parametrize("written", ["m**0.5", "", "a b", "m//s", "*m"])
def test_what_does_not_read_as_a_unit_stays_as_written(written: str) -> None:
    assert _typeset.to_text(written) == written


def test_html_is_escaped() -> None:
    assert _typeset.to_html("<b>") == "&lt;b&gt;"


def test_every_symbol_names_a_unit_of_the_engine() -> None:
    system = native.create()
    for name in _typeset.SYMBOLS:
        system.parse_unit(name)


def test_the_display_shows_the_unit_typeset_with_the_written_form_as_a_tooltip() -> None:
    store = Store()
    table = store.create_table("t")
    table.set("density", "2700[kg/m**3]")
    assert f'title="kg/m**3">kg/m{_typeset.SUP}3</sup></td>' in table._repr_html_()
