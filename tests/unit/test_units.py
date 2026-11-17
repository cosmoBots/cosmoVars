"""The unit system, written against the ``UnitSystem`` port (ADR-0004)."""

from __future__ import annotations

import inspect
from typing import Any

import pytest

from cosmovars import ErrorCode, ParamType, Status, Store, UnitError
from cosmovars.units import UnitSystem, get_unit_system
from tests.support import error_code

ENGINEERING_UNITS = ["mm", "km", "g", "kg", "s", "min", "h", "N", "Pa", "J", "W", "V", "A",
                     "deg", "rad", "m/s**2", "kg*m**2"]  # fmt: skip


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-UNI-007")
def test_unit_system_is_a_port() -> None:
    assert getattr(UnitSystem, "_is_protocol", False)
    expected = {"parse_unit", "format_unit", "quantity", "to", "is_compatible",
                "is_dimensionless", "constant", "fingerprint"}  # fmt: skip
    assert expected <= {n for n, _ in inspect.getmembers(UnitSystem, inspect.isfunction)}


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
def test_errors_name_the_dimensionless_unit(units: Any) -> None:
    with pytest.raises(UnitError, match=r"cannot add m and 1$"):
        units.quantity(1, "m") + 1
    with pytest.raises(UnitError, match=r"from 1 \(dimensionless\) to m"):
        units.to(units.quantity(1, "1"), "m")


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-002")
@pytest.mark.parametrize(
    "text",
    ["1[m] + 1[s]", "1[m] > 1[kg]", "1[m] == 1[s]", "1[m] != 1[s]", "1[m] == 1", "1 != 1[m]"],
)
def test_incompatible_operations_are_errors(store: Store, text: str) -> None:
    store.set("t.p", text, type=ParamType.FLOAT if "+" in text else ParamType.BOOL)
    result = store.snapshot()["t.p"]
    assert result.status is Status.ERROR
    assert error_code(result) is ErrorCode.UNIT


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-001")
@pytest.mark.parametrize(
    ("text", "expected"),
    [("1[m] == 100[cm]", True), ("1[m] != 100[cm]", False), ("1[mm] / 1[m] == 0.001", True),
     ("'a' == 1[m]", False)],
)  # fmt: skip
def test_equality_converts_compatible_units(store: Store, text: str, expected: bool) -> None:
    store.set("t.p", text, type=ParamType.BOOL)
    assert store.value("t.p") is expected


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
    assert error_code(store.snapshot()["t.sum"]) is ErrorCode.UNIT
    store.set("t.absolute", "20[degC]", unit="K")
    assert store.value("t.absolute") == pytest.approx(293.15)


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
def test_fingerprint_is_deterministic() -> None:
    """The fingerprint goes into ``Semantics.units`` (ADR-0016).

    Custom units are out of v1 (REQ-UNI-008), so the definitions are fixed and two
    fresh systems give the same fingerprint.
    """
    first, second = get_unit_system(), get_unit_system()
    assert first.fingerprint() == second.fingerprint() != ""


@pytest.mark.milestone("M1")
@pytest.mark.req("REQ-UNI-006")
def test_a_temperature_difference_is_not_a_temperature(store: Store) -> None:
    """10 degrees of difference are not -263.15 degC."""
    store.set("t.rise", "30[degC] - 20[degC]")
    assert (store.value("t.rise"), store.unit("t.rise")) == (10, "delta_degC")
    for expression in ("30[degC] - 20[degC]", "10[delta_degC]", "18[delta_degF]"):
        store.set("t.point", expression, unit="degC")
        assert error_code(store.snapshot()["t.point"]) is ErrorCode.UNIT
    store.set("t.point", "20[degC] + 10[delta_degC]", unit="degC")
    assert store.value("t.point") == pytest.approx(30)
