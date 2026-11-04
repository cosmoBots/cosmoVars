"""Spike: ``UnitSystem`` port implemented on pint (ADR-0004).

Thin adapter: pint quantities are wrapped so that every pint error surfaces as
:class:`cosmovars.errors.UnitError`, and units are formatted with pint's compact short
format (``m/s**2``).
"""

from __future__ import annotations

import hashlib
from typing import Any

import pint

from cosmovars.errors import UnitError

_ERRORS = (pint.errors.PintError, pint.errors.DimensionalityError)

#: ``const.<name>`` -> pint name. Same set as the native spike for a fair comparison.
CONSTANTS = {
    "g0": "standard_gravity", "c": "speed_of_light", "h": "planck_constant",
    "hbar": "reduced_planck_constant", "k_B": "boltzmann_constant",
    "N_A": "avogadro_constant", "R": "molar_gas_constant", "q_e": "elementary_charge",
    "G": "gravitational_constant", "eps0": "vacuum_permittivity",
    "mu0": "vacuum_permeability", "sigma_SB": "stefan_boltzmann_constant",
}  # fmt: skip


class PintQuantity:
    """Wrapper translating pint errors into :class:`UnitError`."""

    __slots__ = ("_q",)
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, q: Any) -> None:
        self._q = q

    @property
    def magnitude(self) -> float:
        return float(self._q.magnitude)

    @property
    def unit(self) -> Any:
        return self._q.units

    def __repr__(self) -> str:
        return f"<{self._q:~C}>"

    @staticmethod
    def _raw(other: Any) -> Any:
        return other._q if isinstance(other, PintQuantity) else other

    def _op(self, name: str, other: Any) -> Any:
        try:
            return getattr(self._q, name)(self._raw(other))
        except _ERRORS as exc:
            raise UnitError(str(exc)) from exc

    def __add__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__add__", o))

    def __radd__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__radd__", o))

    def __sub__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__sub__", o))

    def __rsub__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__rsub__", o))

    def __mul__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__mul__", o))

    def __rmul__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__rmul__", o))

    def __truediv__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__truediv__", o))

    def __rtruediv__(self, o: Any) -> PintQuantity:
        return PintQuantity(self._op("__rtruediv__", o))

    def __pow__(self, o: float) -> PintQuantity:
        return PintQuantity(self._op("__pow__", o))

    def __neg__(self) -> PintQuantity:
        return PintQuantity(-self._q)

    def __eq__(self, o: object) -> bool:
        return bool(self._op("__eq__", o))

    def __lt__(self, o: Any) -> bool:
        return bool(self._op("__lt__", o))

    def __le__(self, o: Any) -> bool:
        return bool(self._op("__le__", o))

    def __gt__(self, o: Any) -> bool:
        return bool(self._op("__gt__", o))

    def __ge__(self, o: Any) -> bool:
        return bool(self._op("__ge__", o))


class PintUnitSystem:
    name = "pint"

    def __init__(self) -> None:
        # cache_folder=None: no disk cache (platformdirs), deterministic and pyodide-safe.
        self._ureg = pint.UnitRegistry(cache_folder=None)
        self._defined: list[str] = []

    def _unit(self, unit: Any) -> Any:
        if not isinstance(unit, str):
            return unit
        try:
            return self._ureg.parse_units(unit)
        except _ERRORS as exc:
            raise UnitError(str(exc)) from exc
        except Exception as exc:  # pint's parser raises plain errors on bad syntax
            raise UnitError(f"invalid unit {unit!r}: {exc}") from exc

    def parse_unit(self, text: str) -> Any:
        return self._unit(text)

    def format_unit(self, unit: Any) -> str:
        return f"{self._unit(unit):~C}"

    def quantity(self, magnitude: float, unit: Any) -> PintQuantity:
        return PintQuantity(self._ureg.Quantity(magnitude, self._unit(unit)))

    def to(self, quantity: PintQuantity, unit: Any) -> PintQuantity:
        try:
            return PintQuantity(quantity._q.to(self._unit(unit)))
        except _ERRORS as exc:
            raise UnitError(str(exc)) from exc

    def is_compatible(self, a: Any, b: Any) -> bool:
        return bool(self._unit(a).is_compatible_with(self._unit(b)))

    def is_dimensionless(self, unit: Any) -> bool:
        return bool(self._unit(unit).dimensionless)

    def define(self, definition: str) -> None:
        try:
            self._ureg.define(definition)
        except _ERRORS as exc:
            raise UnitError(str(exc)) from exc
        self._defined.append(definition)

    def constant(self, name: str) -> PintQuantity:
        try:
            return PintQuantity(self._ureg.Quantity(1, CONSTANTS[name]).to_base_units())
        except KeyError:
            raise UnitError(f"unknown constant const.{name}") from None

    def fingerprint(self) -> str:
        payload = "\n".join([pint.__version__, *self._defined])
        return "pint:" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def create() -> PintUnitSystem:
    return PintUnitSystem()
