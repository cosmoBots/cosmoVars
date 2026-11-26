"""The only bridge from cosmovars values to ``astropy.units`` (ADR-0004, optional extra).

The native engine's quantities never leave cosmovars: a value and the text of its unit
cross this edge and become an ``astropy.units.Quantity``. The library mode and the
service client share this one converter, so both give the same quantity.
"""

from __future__ import annotations

import contextlib
import math
from typing import Any

from cosmovars._features import require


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

    system = get_unit_system()
    terms = system.parse_unit(unit).terms  # type: ignore[attr-defined]
    result: Any = u.dimensionless_unscaled
    for name, exponent in terms:
        base = _special(name, u)
        if base is None:
            base = _named(name, _composite(system.parse_unit(name), u), u)
        result = result * base ** (float(exponent) if exponent.denominator != 1 else int(exponent))
    return result


def _composite(native_unit: Any, u: Any) -> Any:
    """The unit as its SI factor times the astropy base units of its dimensions."""
    from cosmovars.units.native import BASE_DIMENSIONS

    bases = {
        "length": u.m, "mass": u.kg, "time": u.s, "current": u.A, "temperature": u.K,
        "amount": u.mol, "luminosity": u.cd, "information": u.bit, "angle": u.rad,
    }  # fmt: skip
    result: Any = u.Unit(float(native_unit.factor))
    for dimension, exponent in zip(BASE_DIMENSIONS, native_unit.dims, strict=True):
        if exponent:
            power = int(exponent) if exponent.denominator == 1 else float(exponent)
            result = result * bases[dimension] ** power
    return result


def _named(name: str, composite: Any, u: Any) -> Any:
    """astropy's own unit of that name (``mm``, ``Jy``, ``u.imperial.lb``) if it is the
    same unit as ours; otherwise ``composite`` (``kgf``, ``Wh``, ``MiB``...)."""
    candidates = []
    with contextlib.suppress(ValueError):
        candidates.append(u.Unit(name))
    imperial = getattr(u.imperial, name, None)
    if isinstance(imperial, u.UnitBase):
        candidates.append(imperial)
    for candidate in candidates:
        try:
            ratio = candidate.to(composite)
        except u.UnitConversionError:
            continue
        if math.isclose(ratio, 1, rel_tol=1e-9):
            return candidate
    return composite


def to_astropy(value: float, unit: str | None) -> Any:
    """``value`` in ``unit`` (``""``/``None`` = dimensionless) as an ``astropy`` Quantity."""
    u = require("astropy.units", extra="astropy", feature="astropy quantities")
    return u.Quantity(value, astropy_unit(unit or ""))
