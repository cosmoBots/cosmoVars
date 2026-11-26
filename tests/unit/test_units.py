"""The unit system, written against the ``UnitSystem`` port (ADR-0004)."""

from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

import pytest

from cosmovars import ErrorCode, ParamType, Status, Store, UnitError, UnresolvedReferenceError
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


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-006")
@pytest.mark.parametrize(
    "expression",
    ["5[K] + 20[degC]", "20[degC] + 5[K]", "5[delta_degC] + 20[degC]", "9[delta_degF] + 20[degC]"],
)
def test_a_difference_plus_a_point_commutes(store: Store, expression: str) -> None:
    store.set("t.point", expression)
    assert (store.value("t.point"), store.unit("t.point")) == (pytest.approx(25), "degC")


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-006")
def test_a_difference_minus_a_point_is_an_error(store: Store) -> None:
    store.set("t.point", "5[K] - 20[degC]")
    assert error_code(store.snapshot()["t.point"]) is ErrorCode.UNIT


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-UNI-011")
@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("2[m] * 3[mm]", 0.006, "m**2"),  # same dimension: into the first
        ("100[km/h] * 30[min]", 50, "km"),
        ("1000[kg/m**3] * 2[L]", 2, "kg"),  # L is m**3: folds into the lower power
        ("2[L] * 1000[kg/m**3]", 2, "kg"),  # whatever the order
        ("6[L] / 2[m**2]", 0.003, "m"),
        ("50[Hz] * 2[s]", 100, ""),  # dimensions cancel out: no unit
        ("10[N*m] / 2[J]", 5, ""),
        ("1000[rpm] * 2[min]", 2000, "rev"),  # rpm expands to rev/min when it cancels
        ("1000[rpm] * 3[s]", 50, "rev"),
        ("1000[rpm] / 50[Hz]", 1 / 3, "rev"),
        ("1500[rpm] * 20[N*m]", 30000, "rpm*N*m"),  # expanding would not cancel anything
        ("2[kW] * 3[h]", 6, "kW*h"),  # SI derived units are never expanded
        ("20[N] * 30[mm]", 600, "N*mm"),
        ("10[rad/s] * 0.5[m]", 5, "rad*m/s"),  # the angle stays visible (ADR-0004)
        ("10[percent] * 2[m]", 0.2, "m"),  # percent and ppm become their factor
    ],
)
def test_computed_units_are_readable(store: Store, text: str, value: float, unit: str) -> None:
    store.set("t.x", text)
    assert store.value("t.x") == pytest.approx(value)
    assert store.unit("t.x") == unit


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-UNI-011")
def test_written_and_declared_units_are_kept(store: Store) -> None:
    """A ratio such as a spirit level's ``mm/m`` is never simplified away."""
    store.set("t.level", "0.02[mm/m]")
    store.set("t.ratio", "3[mm] / 2[m]", unit="mm/m")
    store.set("t.drop", "level * 1500[mm]")
    assert (store.value("t.level"), store.unit("t.level")) == (0.02, "mm/m")
    assert (store.value("t.ratio"), store.unit("t.ratio")) == (pytest.approx(1.5), "mm/m")
    assert (store.value("t.drop"), store.unit("t.drop")) == (pytest.approx(0.03), "mm")


@pytest.mark.milestone("M1")
def test_unit_of_a_value_in_error_raises_like_value(store: Store) -> None:
    """A parameter declared in ``mm`` and in error must not look unitless."""
    store.set("t.a", "missing * 2", unit="mm")
    for read in (store.value, store.unit, lambda ref: store.table("t").unit("a")):
        with pytest.raises(UnresolvedReferenceError, match="missing"):
            read("t.a")


@pytest.mark.milestone("M2")
def test_unit_caches_give_the_same_results_and_stay_bounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Products and conversions are cached per system (native engine); a cached result is
    the one computed without the cache, and a full cache starts again."""
    from cosmovars.units import native

    def results(system: native.NativeUnitSystem, a: str, b: str) -> list[tuple[str, float]]:
        qa, qb = system.quantity(3, a), system.quantity(2, b)
        return [(str(q.unit), q.magnitude) for q in (qa * qb, qa / qb, qa * qb)]

    warm = native.create()
    pairs = [("mm", "m"), ("N", "m"), ("kg", "m/s**2"), ("rpm", "min"), ("1/s", "rad")]
    for a, b in pairs * 2:  # the second round hits the cache of `warm`
        assert results(warm, a, b) == results(native.create(), a, b)
    assert warm.to(warm.quantity(1234.5, "mm"), "m").magnitude == 1.2345

    monkeypatch.setattr(native, "CACHE_SIZE", 3)
    small = native.create()
    for unit in ("mm", "m", "km", "s", "h"):
        small.quantity(1, unit) * small.quantity(1, "N")
    assert 0 < len(small._products) <= 3


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-011")
@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("10[m] * 50[percent]", 5, "m"),
        ("10[m] / 50[percent]", 20, "m"),
        ("23[ppm/K] * 100[K] * 1[m]", 0.0023, "m"),
        ("5[percent/K] * 10[K]", 50, "percent"),  # alone, it stays
        ("50[percent] * 2", 100, "percent"),
        ("50[percent] * 50[percent]", 0.25, ""),
        ("1 / 50[percent]", 2, ""),
        ("30[deg] * 2[m]", 60, "deg*m"),  # angles have a dimension: they stay
        ("2[m] * 3[mm]", 0.006, "m**2"),  # the unit of the first operand
        ("3[mm] * 2[m]", 6000, "mm**2"),
    ],
)
def test_percent_and_ppm_become_their_factor(
    store: Store, text: str, value: float, unit: str
) -> None:
    store.set("t.x", text)
    assert store.value("t.x") == pytest.approx(value)
    assert store.unit("t.x") == unit


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-011")
def test_written_ratios_are_kept(store: Store) -> None:
    store.set("t.x", "5[ppm/K]")
    assert store.unit("t.x") == "ppm/K"


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-003")
@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        (1, "lb", "kg", 0.45359237),
        (16, "oz", "lb", 1),
        (1, "mi", "km", 1.609344),
        (1, "kn", "km/h", 1.852),
        (1, "atm", "Torr", 760),
        (1, "mmHg", "Pa", 133.322387415),
        (1, "ksi", "MPa", 6.894757293168361),
        (1, "kgf", "N", 9.80665),
        (1, "kWh", "MJ", 3.6),
        (1, "kcal", "J", 4184),
        (2000, "mAh", "C", 7200),
        (1, "BTU", "J", 1055.05585262),
        (1, "hp", "W", 745.6998715822702),
        (2, "dpt", "1/m", 2),
        (1, "gauss", "mT", 0.1),
        (1, "pc", "AU", 206264.80624709636),
        (1, "ly", "m", 9460730472580800),
        (1000, "mas", "arcsec", 1),
        (1, "yr", "d", 365.25),
        (1, "KiB", "B", 1024),
        (1, "MB", "kB", 1000),
        (1, "Gbit", "MB", 125),
        (1, "Jy", "W/m**2/Hz", 1e-26),
    ],
)
def test_units_of_edition_2(
    units: Any, value: float, source: str, target: str, expected: float
) -> None:
    converted = units.to(units.quantity(value, source), target)
    assert converted.magnitude == pytest.approx(expected, rel=1e-12)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-003")
@pytest.mark.parametrize(
    ("name", "readable"),
    [
        ("kB", True), ("MiB", True), ("Kibit", True), ("Gbit", True),
        ("dB", True), ("mB", False), ("ubit", False),  # information from kilo up: dB is decibel
        ("Mim", False), ("KiJ", False),  # binary prefixes: information only
        ("nmi", True), ("kmi", False), ("Myr", False),  # mi and yr take no prefix
        ("kWh", True), ("mAh", True), ("kcal", True), ("Mpc", True), ("mJy", True),
    ],
)  # fmt: skip
def test_groups_of_prefixes(units: Any, name: str, readable: bool) -> None:
    if readable:
        units.parse_unit(name)
    else:
        with pytest.raises(UnitError, match="unknown unit"):
            units.parse_unit(name)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-002")
def test_information_is_a_dimension(units: Any) -> None:
    with pytest.raises(UnitError):
        units.to(units.quantity(1, "B"), "1")
    rate = units.quantity(100, "Mbit/s") * units.quantity(8, "s")
    assert units.to(rate, "MB").magnitude == pytest.approx(100)


def readme_tables() -> list[dict[str, list[str]]]:
    """The tables of "Units and constants" in the README: first column -> names."""
    text = (Path(__file__).parents[2] / "README.md").read_text(encoding="utf-8")
    section = text.split("## Units and constants", 1)[1].split("\n## ", 1)[0]
    tables: list[dict[str, list[str]]] = []
    for block in section.split("\n\n"):
        rows = [line for line in block.splitlines() if line.startswith("| ")][1:]
        if rows:
            cells = [row.strip("|").split("|", 1) for row in rows]
            tables.append({kind.strip(): re.findall(r"`([^`]+)`", names) for kind, names in cells})
    return tables


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-003", "REQ-EXP-013")
def test_the_readme_lists_every_unit_and_constant() -> None:
    from cosmovars.units import native

    units_table, constants_table = readme_tables()
    listed = [name for names in units_table.values() for name in names]
    system = native.create()
    assert sorted(listed) == sorted(system._units), "README units differ from the catalogue"
    with_prefixes = {
        n for kind, names in units_table.items() if "SI prefixes" in kind for n in names
    }
    si = {n for n, d in system._units.items() if d.prefixes == native.PREFIX_GROUPS["+"]}
    assert with_prefixes == si
    constants = [name for names in constants_table.values() for name in names]
    assert sorted(constants) == sorted(native.CONSTANTS)
