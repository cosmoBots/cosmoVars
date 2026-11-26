"""Logarithmic units, model T: absolute levels are points, relative ones their differences
(``docs/studies/logarithmic-units.md``, ADR-0004)."""

from __future__ import annotations

from typing import Any

import pytest

from cosmovars import ErrorCode, ModelError, ParamType, Store, UnitError
from cosmovars.units import get_unit_system
from tests.support import error_code

pytestmark = [pytest.mark.milestone("M4"), pytest.mark.req("REQ-UNI-012")]


@pytest.fixture
def units() -> Any:
    return get_unit_system()


@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        (30, "dBm", "W", 1),
        (0, "dBW", "dBm", 30),
        (1, "mW", "dBm", 0),
        (20, "dBV", "V", 10),  # a field level: 20 * log10, not 10 (astropy differs)
        (10, "V", "dBV", 20),
        (120, "dBuV", "V", 1),
        (0, "dBV", "dBuV", 120),
        (-30, "dBm", "uW", 1),
        (1, "Np", "dB", 8.685889638065035),
        (1, "mag", "dex", -0.4),
        (0, "ABmag", "Jy", 3630.780547701003),
        (5, "ABmag", "Jy", 36.30780547701003),
        (0, "STmag", "W/m**3", 0.03630780547701003),
    ],
)
def test_conversions(units: Any, value: float, source: str, target: str, expected: float) -> None:
    converted = units.to(units.quantity(value, source), target)
    assert converted.magnitude == pytest.approx(expected, rel=1e-12, abs=1e-12)


@pytest.mark.parametrize(
    ("value", "source", "target"),
    [
        (10, "dBm", "dB"),  # a level is not a difference
        (3, "dB", "dBm"),
        (10, "dBm", "dBV"),  # power and field: references of other dimensions
        (10, "dBm", "V"),
        (1, "dB", "dex"),  # the ISO family and decimal ratios do not convert
        (0, "W", "dBm"),  # no level of zero
        (-1, "W", "dBm"),
        (0, "ABmag", "W/m**3"),  # per frequency, not per wavelength
    ],
)
def test_refused_conversions(units: Any, value: float, source: str, target: str) -> None:
    with pytest.raises(UnitError):
        units.to(units.quantity(value, source), target)


@pytest.mark.parametrize(
    ("expression", "value", "unit"),
    [
        ("10[dBm] + 3[dB]", 13, "dBm"),
        ("3[dB] + 10[dBm]", 13, "dBm"),
        ("10[dBm] - 3[dB]", 7, "dBm"),
        ("13[dBm] - 10[dBm]", 3, "dB"),
        ("13[dBm] - 10[dBW]", -27, "dB"),  # in the scale of the first
        ("20[dBV] - 100[dBuV]", 40, "dB"),
        ("10[dBm] + 1[Np]", 18.685889638065035, "dBm"),
        ("20[ABmag] - 1[mag]", 19, "ABmag"),
        ("20[ABmag] - 18[ABmag]", 2, "mag"),
        ("3[dB] * 2", 6, "dB"),
        ("0.5[dB/m] * 20[m]", 10, "dB"),
        ("6[dB] / 3[dB]", 2, ""),
        ("-80[dB/Hz] * 1[kHz]", -80000, "dB"),
        ("max(3[dB], 1[Np])", 1, "Np"),
        ("abs(-3[dB])", 3, "dB"),
        ("round(3.14[dB], 0.1[dB])", 3.1, "dB"),
    ],
)
def test_arithmetic(store: Store, expression: str, value: float, unit: str) -> None:
    store.set("t.p", expression)
    assert store.value("t.p") == pytest.approx(value, rel=1e-12)
    assert store.unit("t.p") == unit


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("10[dBm] + 10[dBm]", "declare a parameter in a linear unit"),
        ("10[dBm] * 2", "point of a scale"),
        ("10[dBm] ** 2", "point of a scale"),
        ("sqrt(10[dBm])", "point of a scale"),
        ("3[dB] + 50[percent]", "cannot add"),
        ("10[dBm] - 10[dBV]", "cannot convert"),
        ("3[dB] - 10[dBm]", "ambiguous"),
        ("abs(-10[dBm])", "origin of its scale"),
        ("round(10.3[dBm], 1[dB])", "origin of its scale"),
        ("max(10[dBm], 1[W])", "a level and a linear quantity"),
        ("1[dB] + 1[dex]", "cannot add"),
    ],
)
def test_errors(store: Store, expression: str, message: str) -> None:
    store.set("t.p", expression)
    resolved = store.snapshot()["t.p"]
    assert error_code(resolved) is ErrorCode.UNIT, resolved
    assert message in str(resolved.error)


@pytest.mark.req("REQ-UNI-012", "REQ-UNI-006")
@pytest.mark.parametrize("expression", ["abs(-10[degC])", "hypot(3[degC], 4[degC])"])
def test_abs_and_hypot_of_a_temperature_are_errors(store: Store, expression: str) -> None:
    store.set("t.p", expression)
    assert error_code(store.snapshot()["t.p"]) is ErrorCode.UNIT


def test_an_absolute_level_goes_alone(units: Any) -> None:
    with pytest.raises(UnitError, match="alone"):
        units.parse_unit("dBm/Hz")
    assert units.format_unit(units.parse_unit("dB/m")) == "dB/m"


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("13[dBm] > 10[dBm]", True),
        ("30[dBm] == 0[dBW]", True),
        ("3[dB] < 1[Np]", True),
        ("1[mag] < 2[mag]", True),  # in its own scale: mag grows as the flux shrinks
        ("19[ABmag] < 20[ABmag]", True),
    ],
)
def test_comparisons(store: Store, expression: str, expected: bool) -> None:
    store.set("t.p", expression, type=ParamType.BOOL)
    assert store.value("t.p") is expected


@pytest.mark.parametrize(
    "expression",
    ["10[dBm] == 10[mW]", "10[dBm] < 1[W]", "1[mag] < 1[dex]", "1[W] > 0[dBm]"],
)
def test_a_level_and_a_linear_quantity_do_not_compare(store: Store, expression: str) -> None:
    """Comparing in linear would reverse the order of magnitudes without notice."""
    store.set("t.p", expression, type=ParamType.BOOL)
    assert error_code(store.snapshot()["t.p"]) is ErrorCode.UNIT


def test_a_declared_unit_converts(store: Store) -> None:
    store.set("t.level", "1[W]", unit="dBm")
    assert store.value("t.level") == pytest.approx(30)
    store.set("t.power", "level + 3[dB]", unit="mW")
    assert store.value("t.power") == pytest.approx(1995.2623149688789)
    store.set("t.none", "0[W]", unit="dBm")
    assert error_code(store.snapshot()["t.none"]) is ErrorCode.UNIT
    store.set("t.bare", "level - 30", unit="dBm")  # no default unit: an error
    assert error_code(store.snapshot()["t.bare"]) is ErrorCode.UNIT


def test_the_deviations_of_a_level_are_relative(store: Store) -> None:
    store.set("t.p", "10[dBm]", unit="dBm", tolerance="0.5", uncertainty="0.2[dB]")
    assert store.parameter("t.p").tolerance == ("0.5[dB]", "-(0.5[dB])")
    entry = store.snapshot()["t.p"]
    assert entry.tolerance == pytest.approx((0.5, -0.5))
    assert entry.uncertainty == pytest.approx(0.2)
    store.set("t.q", "10[dBm]", unit="dBm", tolerance="1[dBm]")
    assert error_code(store.snapshot()["t.q"]) is ErrorCode.UNIT


def test_default_units_take_relative_levels_only() -> None:
    store = Store()
    with pytest.raises(ModelError, match="points of a scale"):
        store.set_default_units(["dBm"])
    store.set_default_units(["dB"])
    store.create_table("t")
    store.set("t.p", "10[dBm]")
    store.set("t.q", "p + 3")
    assert store.parameter("t.q").expression == "p + 3[dB]"
    assert (store.value("t.q"), store.unit("t.q")) == (pytest.approx(13), "dBm")
