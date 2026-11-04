"""Spike: ``UnitSystem`` port implemented on astropy.units (ADR-0004, revisited 2026-11-04).

Adapter decisions, to compare with the other spikes on equal terms:

* Errors surface as :class:`UnitError`.
* Offset units: astropy accepts ``deg_C + deg_C`` and ``deg_C * 2`` silently; the wrapper
  rejects any arithmetic on them (REQ-UNI-006). Conversions and comparisons go through
  ``u.temperature()``.
* Spelling: cosmovars writes ``degC``/``degF``/``rpm``/``ppm``; they are mapped to astropy
  units. Formatting writes ``num*num/den/den**2`` from astropy's bases, so it is stable
  but in astropy's order (``kg*m**2`` -> ``m**2*kg``).
* Angles: astropy gives them their own dimension. ``dimensionless_angles=True`` adds
  ``u.dimensionless_angles()`` to every conversion to emulate the SI/pint behaviour.
"""

from __future__ import annotations

import hashlib
from fractions import Fraction
from typing import Any

import astropy
import astropy.constants as c
import astropy.units as u
from astropy.units import imperial

from cosmovars.errors import UnitError

#: Spellings of cosmovars mapped to astropy units missing or named differently.
ALIASES = {"degC": u.deg_C, "degF": imperial.deg_F}
EXTRA_UNITS = [
    u.def_unit("rpm", u.cycle / u.min),
    u.def_unit("ppm", 1e-6 * u.dimensionless_unscaled),
]
NAMES = {**{str(v): k for k, v in ALIASES.items()}}
OFFSET = {u.deg_C, imperial.deg_F}

CONSTANTS = {
    "g0": c.g0, "c": c.c, "h": c.h, "hbar": c.hbar, "k_B": c.k_B, "N_A": c.N_A, "R": c.R,
    "q_e": c.e.si, "G": c.G, "eps0": c.eps0, "mu0": c.mu0, "sigma_SB": c.sigma_sb,
}  # fmt: skip


class AstropyQuantity:
    __slots__ = ("_q", "_s")
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, q: Any, system: AstropyUnitSystem) -> None:
        self._q = q
        self._s = system

    @property
    def magnitude(self) -> float:
        return float(self._q.value)

    @property
    def unit(self) -> Any:
        return self._q.unit

    @property
    def astropy(self) -> Any:
        """The underlying ``astropy.units.Quantity`` (what library users would get)."""
        return self._q

    def __repr__(self) -> str:
        return f"<{self.magnitude!r} {self._s.format_unit(self.unit)}>"

    def _raw(self, other: Any) -> Any:
        return other._q if isinstance(other, AstropyQuantity) else other

    def _arith(self, name: str, other: Any = None) -> AstropyQuantity:
        operands = [self._q] + ([self._raw(other)] if other is not None else [])
        for q in operands:
            if getattr(q, "unit", None) in OFFSET:
                raise UnitError(f"ambiguous operation with offset unit ({q.unit})")
        try:
            with u.set_enabled_equivalencies(self._s.equivalencies):
                args = () if other is None else (self._raw(other),)
                return AstropyQuantity(getattr(self._q, name)(*args), self._s)
        except (u.UnitsError, TypeError) as exc:
            raise UnitError(str(exc)) from exc

    def _cmp(self, name: str, other: Any) -> bool:
        try:
            with u.set_enabled_equivalencies(self._s.equivalencies + u.temperature()):
                a, b = self._q, self._raw(other)
                if a.unit in OFFSET or getattr(b, "unit", None) in OFFSET:
                    a = a.to(u.K)
                    b = b.to(u.K) if hasattr(b, "unit") else b
                return bool(getattr(a, name)(b))
        except (u.UnitsError, TypeError) as exc:
            raise UnitError(str(exc)) from exc

    def __add__(self, o: Any) -> AstropyQuantity:
        return self._arith("__add__", o)

    def __radd__(self, o: Any) -> AstropyQuantity:
        return self._arith("__radd__", o)

    def __sub__(self, o: Any) -> AstropyQuantity:
        return self._arith("__sub__", o)

    def __rsub__(self, o: Any) -> AstropyQuantity:
        return self._arith("__rsub__", o)

    def __mul__(self, o: Any) -> AstropyQuantity:
        return self._arith("__mul__", o)

    def __rmul__(self, o: Any) -> AstropyQuantity:
        return self._arith("__rmul__", o)

    def __truediv__(self, o: Any) -> AstropyQuantity:
        return self._arith("__truediv__", o)

    def __rtruediv__(self, o: Any) -> AstropyQuantity:
        return self._arith("__rtruediv__", o)

    def __pow__(self, o: float) -> AstropyQuantity:
        return self._arith("__pow__", o)

    def __neg__(self) -> AstropyQuantity:
        return self._arith("__neg__")

    def __eq__(self, o: object) -> bool:
        try:
            return self._cmp("__eq__", o)
        except UnitError:
            return False

    def __lt__(self, o: Any) -> bool:
        return self._cmp("__lt__", o)

    def __le__(self, o: Any) -> bool:
        return self._cmp("__le__", o)

    def __gt__(self, o: Any) -> bool:
        return self._cmp("__gt__", o)

    def __ge__(self, o: Any) -> bool:
        return self._cmp("__ge__", o)


class AstropyUnitSystem:
    name = "astropy"

    def __init__(self, *, dimensionless_angles: bool = False) -> None:
        self.equivalencies: list[Any] = (
            list(u.dimensionless_angles()) if dimensionless_angles else []
        )
        self._custom: list[Any] = []
        self._defined: list[str] = []
        self._cache: dict[str, Any] = {}
        self._enabled = [*EXTRA_UNITS, imperial.deg_F]

    def _unit(self, unit: Any) -> Any:
        if not isinstance(unit, str):
            return unit
        cached = self._cache.get(unit)
        if cached is not None:
            return cached
        if unit in ALIASES:
            parsed = ALIASES[unit]
        else:
            try:
                with u.add_enabled_units(self._enabled + self._custom):
                    parsed = u.Unit(unit, format="generic")
            except ValueError as exc:
                raise UnitError(str(exc).split(" If this")[0]) from exc
        self._cache[unit] = parsed
        return parsed

    def parse_unit(self, text: str) -> Any:
        return self._unit(text)

    def format_unit(self, unit: Any) -> str:
        unit = self._unit(unit)
        if unit in OFFSET or getattr(unit, "name", None) in {"rpm", "ppm"}:
            return NAMES.get(str(unit), str(unit))
        if not hasattr(unit, "bases"):
            return unit.to_string()
        scale = "" if unit.scale == 1 else repr(unit.scale) + "*"
        terms = [
            (str(b), Fraction(p).limit_denominator(1000))
            for b, p in zip(unit.bases, unit.powers, strict=True)
        ]
        num = ["{}{}".format(n, "" if p == 1 else f"**{p}") for n, p in terms if p > 0]
        den = ["{}{}".format(n, "" if p == -1 else f"**{-p}") for n, p in terms if p < 0]
        if not num and not den:
            return scale.rstrip("*")
        return scale + "/".join(["*".join(num) or "1", *den])

    def quantity(self, magnitude: float, unit: Any) -> AstropyQuantity:
        return AstropyQuantity(u.Quantity(magnitude, self._unit(unit)), self)

    def to(self, quantity: AstropyQuantity, unit: Any) -> AstropyQuantity:
        try:
            q = quantity._q.to(self._unit(unit), equivalencies=self.equivalencies + u.temperature())
        except u.UnitsError as exc:
            raise UnitError(str(exc)) from exc
        return AstropyQuantity(q, self)

    def is_compatible(self, a: Any, b: Any) -> bool:
        return bool(
            self._unit(a).is_equivalent(
                self._unit(b), equivalencies=self.equivalencies + u.temperature()
            )
        )

    def is_dimensionless(self, unit: Any) -> bool:
        return self.is_compatible(unit, u.dimensionless_unscaled)

    def define(self, definition: str) -> None:
        name, _, rest = (p.strip() for p in definition.partition("="))
        if any(n == name for n in self._enabled_names()):
            raise UnitError(f"unit {name!r} is already defined")
        value, _, unit = rest.partition(" ")
        try:
            self._custom.append(u.def_unit(name, float(value) * self._unit(unit)))
        except ValueError as exc:
            raise UnitError(str(exc)) from exc
        self._defined.append(definition)
        self._cache.clear()

    def _enabled_names(self) -> set[str]:
        with u.add_enabled_units(self._enabled + self._custom):
            return set(u.get_current_unit_registry().registry)

    def constant(self, name: str) -> AstropyQuantity:
        try:
            return AstropyQuantity(u.Quantity(CONSTANTS[name]).si, self)
        except KeyError:
            raise UnitError(f"unknown constant const.{name}") from None

    def fingerprint(self) -> str:
        payload = "\n".join([astropy.__version__, str(bool(self.equivalencies)), *self._defined])
        return "astropy:" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def create(*, dimensionless_angles: bool = False) -> AstropyUnitSystem:
    return AstropyUnitSystem(dimensionless_angles=dimensionless_angles)
