"""The only bridge from cosmovars values to ``astropy.units`` (ADR-0004, optional extra).

The native engine's quantities never leave cosmovars: a value and the text of its unit
cross this edge and become an ``astropy.units.Quantity``. The library mode and the
service client share this one converter, so both give the same quantity.
"""

from __future__ import annotations

from typing import Any

from cosmovars._features import require
from cosmovars.errors import UnitError


def _special(name: str, u: Any) -> Any | None:
    """Units whose astropy spelling differs from ours (or has no simple one)."""
    return {
        "degC": u.deg_C,
        "degF": u.imperial.deg_F,
        "delta_degC": u.K,  # a difference of Celsius degrees is a difference of kelvin
        "delta_degF": u.K * (5 / 9),
        "rev": u.cycle,
        "rpm": u.cycle / u.min,
        "inch": u.imperial.inch,
        "ft": u.imperial.ft,
        "lbf": u.imperial.lbf,
        "psi": u.imperial.psi,
        "ppm": u.Unit(1e-6),
    }.get(name)


def astropy_unit(unit: str) -> Any:
    """The ``astropy.units`` unit equal to the cosmovars unit text ``unit``."""
    u = require("astropy.units", extra="astropy", feature="astropy quantities")
    # Imported when used: the native engine stays out of ``import cosmovars``.
    from cosmovars.units import get_unit_system

    terms = get_unit_system().parse_unit(unit).terms  # type: ignore[attr-defined]
    result: Any = u.dimensionless_unscaled
    for name, exponent in terms:
        base = _special(name, u)
        if base is None:
            try:
                base = u.Unit(name)
            except ValueError as error:
                raise UnitError(f"astropy does not know the unit {name!r}") from error
        result = result * base ** (float(exponent) if exponent.denominator != 1 else int(exponent))
    return result


def to_astropy(value: float, unit: str | None) -> Any:
    """``value`` in ``unit`` (``""``/``None`` = dimensionless) as an ``astropy`` Quantity."""
    u = require("astropy.units", extra="astropy", feature="astropy quantities")
    return u.Quantity(value, astropy_unit(unit or ""))
