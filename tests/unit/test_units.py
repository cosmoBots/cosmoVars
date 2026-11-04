"""Unit systems, written against the ``UnitSystem`` port and parametrised by backend.

Also the test bench of the M1 spike that closes ADR-0004.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest

from cosmovars import Status, Store, UnitError
from cosmovars.units import BACKENDS, UnitSystem

ENGINEERING_UNITS = ["mm", "km", "g", "kg", "s", "min", "h", "N", "Pa", "J", "W", "V", "A",
                     "deg", "rad", "m/s**2", "kg*m**2"]  # fmt: skip


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-UNI-007")
def test_unit_system_is_a_port() -> None:
    assert getattr(UnitSystem, "_is_protocol", False)
    expected = {"parse_unit", "format_unit", "quantity", "to", "is_compatible",
                "is_dimensionless", "define", "constant", "fingerprint"}  # fmt: skip
    assert expected <= {n for n, _ in inspect.getmembers(UnitSystem, inspect.isfunction)}
    assert set(BACKENDS) == {"native", "pint"}


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-001")
def test_conversion(units: Any) -> None:
    assert units.to(units.quantity(1, "m"), "mm").magnitude == pytest.approx(1000)
    assert units.to(units.quantity(90, "deg"), "rad").magnitude == pytest.approx(1.5707963)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-002")
def test_incompatible_dimensions(units: Any) -> None:
    assert not units.is_compatible("m", "s")
    with pytest.raises(UnitError):
        units.to(units.quantity(1, "m"), "s")


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-002")
@pytest.mark.parametrize("text", ["1[m] + 1[s]", "1[m] > 1[kg]"])
def test_incompatible_operations_are_errors(store: Store, text: str) -> None:
    store.set("t.p", text)
    result = store.snapshot()["t.p"]
    assert result.status is Status.ERROR
    assert isinstance(result.error, UnitError)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-003")
@pytest.mark.parametrize("text", ENGINEERING_UNITS)
def test_engineering_units_are_known(units: Any, text: str) -> None:
    units.parse_unit(text)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-003")
def test_derived_units_are_consistent(units: Any) -> None:
    assert units.is_compatible("N", "kg*m/s**2")
    assert units.is_compatible("J", "N*m")
    assert units.is_dimensionless("mm/m")


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-004")
@pytest.mark.parametrize("text", ENGINEERING_UNITS)
def test_unit_text_round_trip(units: Any, text: str) -> None:
    once = units.format_unit(units.parse_unit(text))
    assert units.format_unit(units.parse_unit(once)) == once
    assert units.is_compatible(once, text)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-006")
def test_offset_units_reject_ambiguous_arithmetic(store: Store) -> None:
    store.set("t.sum", "20[degC] + 10[degC]")
    assert isinstance(store.snapshot()["t.sum"].error, UnitError)
    store.set("t.abs", "20[degC]", unit="K")
    assert store.value("t.abs") == pytest.approx(293.15)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-006")
@pytest.mark.parametrize(
    ("value", "unit", "target", "expected"),
    [
        (212, "degF", "degC", 100.0),
        (32, "degF", "K", 273.15),
        (-40, "degC", "degF", -40.0),
        (300, "K", "degF", 80.33),
    ],
)
def test_offset_unit_conversion(
    units: Any, value: float, unit: str, target: str, expected: float
) -> None:
    converted = units.to(units.quantity(value, unit), target)
    assert converted.magnitude == pytest.approx(expected)


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-008")
def test_custom_units(units: Any) -> None:
    units.define("furlong = 201.168 m")
    assert units.to(units.quantity(1, "furlong"), "m").magnitude == pytest.approx(201.168)


@pytest.mark.milestone("M1")
def test_fingerprint_changes_with_definitions(units: Any) -> None:
    """The fingerprint goes into ``Semantics.units`` (ADR-0016)."""
    before = units.fingerprint()
    units.define("smoot = 1.7018 m")
    assert units.fingerprint() != before
