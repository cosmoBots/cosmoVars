"""astropy as the oracle of the native unit engine (ADR-0004, REQ-UNI-001/003/006)."""

from __future__ import annotations

from typing import Any

import pytest

from cosmovars import ModelError, ParamType, Store, UnitError
from cosmovars.units import get_unit_system

astropy = pytest.importorskip("astropy")
import astropy.constants as const  # noqa: E402
import astropy.units as u  # noqa: E402

from cosmovars.units.astropy_edge import to_astropy  # noqa: E402

pytestmark = pytest.mark.milestone("M1")

CONVERSIONS = [
    (1, "m", "mm"), (2.5, "km", "m"), (1, "um", "nm"), (3, "h", "s"), (90, "deg", "rad"),
    (1, "arcmin", "arcsec"), (1000, "rpm", "rad/s"), (10, "Hz", "1/min"), (101325, "Pa", "bar"),
    (1, "kN", "N"), (1, "kW*h", "J"), (7850, "kg/m**3", "g/cm**3"), (1, "L", "m**3"),
    (1, "inch", "mm"), (1, "ft", "inch"), (1, "lbf", "N"), (1, "psi", "Pa"), (1, "t", "kg"),
    (1, "eV", "J"), (20, "degC", "K"), (212, "degF", "degC"), (300, "K", "degF"),
    (-40, "degC", "degF"), (5, "delta_degC", "K"), (9, "delta_degF", "delta_degC"),
    (1, "percent", "ppm"), (1, "ohm*A", "V"), (2, "m*km", "m**2"),
]  # fmt: skip


@pytest.mark.req("REQ-UNI-001", "REQ-UNI-003", "REQ-UNI-006")
@pytest.mark.parametrize(("value", "source", "target"), CONVERSIONS)
def test_conversions_match_astropy(value: float, source: str, target: str) -> None:
    units = get_unit_system()
    ours = units.to(units.quantity(value, source), target).magnitude
    theirs = to_astropy(value, source).to_value(
        to_astropy(1, target).unit, equivalencies=u.temperature()
    )
    # astropy's lbf (and so psi) is 1.4e-8 above the exact NIST value that we use.
    tolerance = 1e-6 if source in ("lbf", "psi") else 1e-9
    assert ours == pytest.approx(theirs, rel=tolerance)


@pytest.mark.req("REQ-UNI-009")
@pytest.mark.parametrize(
    ("source", "target"),
    [("rpm", "Hz"), ("Hz", "rpm"), ("rad/s", "Hz"), ("Hz", "rad/s"), ("deg", "1")],
)
def test_angle_clashes_are_refused_like_astropy(source: str, target: str) -> None:
    """Option H agrees with astropy (angle as a dimension) wherever the rest is pure time."""
    units = get_unit_system()
    with pytest.raises(UnitError):
        units.to(units.quantity(1, source), target)
    with pytest.raises(u.UnitConversionError):
        to_astropy(1, source).to(to_astropy(1, target).unit)


@pytest.mark.req("REQ-EXP-013")
@pytest.mark.parametrize(
    ("name", "reference"),
    [("c", const.c), ("h", const.h), ("hbar", const.hbar), ("k_B", const.k_B),
     ("N_A", const.N_A), ("R", const.R), ("q_e", const.e), ("G", const.G),
     ("eps0", const.eps0), ("mu0", const.mu0), ("sigma_SB", const.sigma_sb),
     ("g0", const.g0)],
)  # fmt: skip
def test_constants_are_the_codata_edition_of_astropy(name: str, reference: Any) -> None:
    units = get_unit_system()
    constant = units.constant(name)
    expected = to_astropy(constant.magnitude, units.format_unit(constant.unit))
    assert expected.si.value == pytest.approx(reference.si.value, rel=1e-9)


@pytest.mark.req("REQ-UNI-001")
def test_edge_converter_round_trip() -> None:
    quantity = to_astropy(120.0, "mm")
    assert quantity.unit == u.mm
    assert quantity.to_value(u.m) == pytest.approx(0.12)
    assert to_astropy(3.0, "").unit == u.dimensionless_unscaled


@pytest.mark.req("REQ-UNI-001")
def test_store_quantity(store: Store) -> None:
    store.set("t.l", "1[m]", unit="mm")
    store.set("t.n", "3")
    store.set("t.s", '"x"', type=ParamType.STR)
    assert store.quantity("t.l").to_value(u.m) == pytest.approx(1)
    assert store.quantity("t.n").unit == u.dimensionless_unscaled
    assert store.table("t").quantity("l") == store.quantity("t.l")
    with pytest.raises(UnitError):
        store.quantity("t.s")
    with pytest.raises(ModelError):
        store.quantity("t.missing")


#: Units of edition 2 against astropy's own definitions (``u.imperial`` where it keeps them).
EDITION_2 = [
    ("lb", "imperial.lb"), ("oz", "imperial.oz"), ("yd", "imperial.yd"),
    ("mi", "imperial.mi"), ("nmi", "imperial.nmi"), ("mil", "imperial.mil"),
    ("kn", "imperial.kn"), ("hp", "imperial.hp"), ("cal", "imperial.cal"),
    ("angstrom", "Angstrom"), ("ha", "ha"), ("week", "wk"), ("yr", "yr"), ("Torr", "Torr"),
    ("atm", "cds.atm"), ("lm", "lm"), ("lx", "lx"), ("gauss", "G"), ("Oe", "Oe"),
    ("AU", "AU"), ("ly", "lyr"), ("pc", "pc"), ("Mpc", "Mpc"), ("Jy", "Jy"), ("mJy", "mJy"),
    ("mas", "mas"), ("kWh", "kW*h"), ("mAh", "mA*h"), ("bit", "bit"), ("B", "byte"),
    ("kB", "kbyte"), ("MiB", "Mibyte"), ("Gbit", "Gbit"),
]  # fmt: skip


def _astropy(path: str) -> Any:
    head, _, name = path.rpartition(".")
    if head == "imperial":
        return getattr(u.imperial, name)
    if head == "cds":
        from astropy.units import cds

        return getattr(cds, name)
    return u.Unit(name)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-003")
@pytest.mark.parametrize(("ours", "theirs"), EDITION_2)
def test_units_of_edition_2_match_astropy(ours: str, theirs: str) -> None:
    units = get_unit_system()
    reference = _astropy(theirs)
    composite = to_astropy(1, ours)  # also: the edge gives every unit of the catalogue
    assert composite.to_value(reference) == pytest.approx(1, rel=1e-9)
    assert units.to(units.quantity(1, ours), ours).magnitude == 1


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-001")
def test_every_unit_of_the_catalogue_crosses_the_edge() -> None:
    from cosmovars.units import native

    units = native.create()
    for name in units._units:
        if name in ("degC", "degF") or units._units[name].level is not None:
            continue  # points: checked with the conversions and with the levels below
        if name in ("dB", "Np", "dex", "mag"):
            continue  # relative levels: astropy function units, checked below
        ours = units.parse_unit(name)
        crossed = to_astropy(1.0, name)
        bases = [u.m, u.kg, u.s, u.A, u.K, u.mol, u.cd, u.bit, u.rad]
        value = crossed.decompose(bases=bases).value
        tolerance = 1e-6 if name in ("lbf", "psi", "ksi") else 1e-9  # astropy's lbf, above
        assert value == pytest.approx(float(ours.factor), rel=tolerance), name


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-013")
@pytest.mark.parametrize(
    ("name", "reference"),
    [("GM_earth", const.GM_earth), ("GM_sun", const.GM_sun), ("R_earth", const.R_earth),
     ("R_sun", const.R_sun), ("L_sun", const.L_sun), ("M_earth", const.M_earth),
     ("M_sun", const.M_sun)],
)  # fmt: skip
def test_astronomical_constants_are_the_iau_2015_values(name: str, reference: Any) -> None:
    units = get_unit_system()
    constant = units.constant(name)
    expected = to_astropy(constant.magnitude, units.format_unit(constant.unit))
    assert expected.si.value == pytest.approx(reference.si.value, rel=1e-9)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-012")
@pytest.mark.parametrize(
    ("value", "source", "linear"),
    [
        (30, "dBm", "mW"),
        (-3, "dBW", "W"),
        (20, "dBV", "V"),
        (100, "dBuV", "uV"),
        (0, "ABmag", "Jy"),
        (21.5, "ABmag", "Jy"),
        (0, "STmag", "W/m**3"),
    ],
)
def test_levels_match_astropy(value: float, source: str, linear: str) -> None:
    units = get_unit_system()
    ours = units.to(units.quantity(value, source), linear).magnitude
    crossed = to_astropy(value, source)
    physical = getattr(crossed, "physical", crossed)  # dBV, dBuV cross as volts
    theirs = physical.to(to_astropy(1.0, linear).unit).value
    assert theirs == pytest.approx(ours, rel=1e-9)


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-UNI-012")
@pytest.mark.parametrize(
    ("value", "source", "decibels"), [(1, "Np", 8.685889638065035), (3, "dB", 3)]
)
def test_relative_levels_cross_as_decibels(value: float, source: str, decibels: float) -> None:
    assert to_astropy(value, source).to(u.dB).value == pytest.approx(decibels, rel=1e-12)
