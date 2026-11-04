"""Spike: minimal stdlib-only unit engine implementing the ``UnitSystem`` port (ADR-0004).

Not wired into ``cosmovars.units`` yet: the M1 test gate would turn passing tests into
strict XPASS failures. ``spikes/units/plugin.py`` points the port tests at this module.

Model
-----
* A unit is an ordered product of named terms with rational exponents (``mm``,
  ``m/s**2``). Terms keep the names the user wrote, so formatting is stable and readable;
  conversions go through the SI factor and the dimension vector derived from the terms.
* Dimensions: the seven SI base dimensions, plus an optional ``angle`` dimension
  (``angles_as_dimension=True``) to compare both treatments of angles.
* Offset units (``degC``, ``degF``) are allowed only alone with exponent 1. Arithmetic
  on them is a :class:`UnitError` (REQ-UNI-006); conversion to and from them is absolute.
* Grammar (only one way to write each thing): names, ``*``, ``/``, ``**`` with a signed
  integer or decimal exponent, parentheses, and ``1`` for "no unit" (``1/s``).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from cosmovars.errors import UnitError

BASE_DIMENSIONS = ("length", "mass", "time", "current", "temperature", "amount", "luminosity")
ANGLE = "angle"

Dims = tuple[Fraction, ...]

#: SI prefixes. ``u`` is the only spelling of micro (ASCII, one way to write it).
PREFIXES: dict[str, float] = {
    "Q": 1e30, "R": 1e27, "Y": 1e24, "Z": 1e21, "E": 1e18, "P": 1e15, "T": 1e12, "G": 1e9,
    "M": 1e6, "k": 1e3, "h": 1e2, "da": 1e1, "d": 1e-1, "c": 1e-2, "m": 1e-3, "u": 1e-6,
    "n": 1e-9, "p": 1e-12, "f": 1e-15, "a": 1e-18, "z": 1e-21, "y": 1e-24, "r": 1e-27,
    "q": 1e-30,
}  # fmt: skip

#: Built-in definitions, in dependency order: ``name = [factor] expression`` plus flags.
#: ``!`` marks a base unit of the dimension named after it; ``+`` makes a unit prefixable.
DEFINITIONS = """
m       ! length        +
g       ! mass          +   0.001
s       ! time          +
A       ! current       +
K       ! temperature   +
mol     ! amount        +
cd      ! luminosity    +
rad     ! angle         +
sr      = rad**2
N       = kg*m/s**2     +
Pa      = N/m**2        +
J       = N*m           +
W       = J/s           +
C       = A*s           +
V       = W/A           +
ohm     = V/A           +
S       = A/V           +
F       = C/V           +
Wb      = V*s           +
T       = Wb/m**2       +
H       = Wb/A          +
Hz      = 1/s           +
L       = 0.001 m**3    +
t       = 1000 kg       +
bar     = 100000 Pa     +
eV      = 1.602176634e-19 J +
min     = 60 s
h       = 3600 s
d       = 86400 s
deg     = 0.017453292519943295 rad
arcmin  = 0.0002908882086657216 rad
arcsec  = 4.84813681109536e-06 rad
rev     = 6.283185307179586 rad
rpm     = rev/min
percent = 0.01 1
ppm     = 1e-06 1
inch    = 0.0254 m
ft      = 0.3048 m
lbf     = 4.4482216152605 N
psi     = 6894.757293168361 Pa
degC    @ 273.15 K
degF    @ 459.67 0.5555555555555556 K
"""

#: Physical constants exposed as ``const.<name>`` (REQ-EXP-013). CODATA 2018 / SI 2019.
CONSTANTS: dict[str, tuple[float, str]] = {
    "g0": (9.80665, "m/s**2"),
    "c": (299792458.0, "m/s"),
    "h": (6.62607015e-34, "J*s"),
    "hbar": (1.0545718176461565e-34, "J*s"),
    "k_B": (1.380649e-23, "J/K"),
    "N_A": (6.02214076e23, "1/mol"),
    "R": (8.31446261815324, "J/mol/K"),
    "q_e": (1.602176634e-19, "C"),
    "G": (6.6743e-11, "m**3/kg/s**2"),
    "eps0": (8.8541878128e-12, "F/m"),
    "mu0": (1.25663706212e-06, "N/A**2"),
    "sigma_SB": (5.670374419e-08, "W/m**2/K**4"),
}

_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_TOKEN = re.compile(r"\s*(?:(\*\*)|([*/()])|(-?\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z_0-9]*))")


@dataclass(frozen=True, slots=True)
class _UnitDef:
    factor: float  # SI factor of one unit
    dims: Dims
    offset: float = 0.0  # absolute SI value = (value + offset) * factor (offset units only)
    prefixable: bool = False


@dataclass(frozen=True, slots=True)
class NativeUnit:
    """Ordered product of named terms; equality is textual (``N != kg*m/s**2``)."""

    terms: tuple[tuple[str, Fraction], ...]
    factor: float
    dims: Dims
    offset: float = 0.0

    def __str__(self) -> str:
        return _format_terms(self.terms)


class NativeQuantity:
    """Magnitude with a :class:`NativeUnit`."""

    __slots__ = ("_magnitude", "_system", "_unit")
    __hash__ = None  # type: ignore[assignment]

    def __init__(self, magnitude: float, unit: NativeUnit, system: NativeUnitSystem) -> None:
        self._magnitude = magnitude
        self._unit = unit
        self._system = system

    @property
    def magnitude(self) -> float:
        return self._magnitude

    @property
    def unit(self) -> NativeUnit:
        return self._unit

    def __repr__(self) -> str:
        return f"<{self._magnitude!r} {self._unit}>"

    # --- helpers ---------------------------------------------------------------------
    def _coerce(self, other: Any) -> NativeQuantity:
        if isinstance(other, NativeQuantity):
            if other._system is not self._system:
                raise UnitError("quantities from different unit systems")
            return other
        if isinstance(other, int | float) and not isinstance(other, bool):
            return NativeQuantity(float(other), self._system.dimensionless, self._system)
        raise TypeError(f"unsupported operand: {type(other).__name__}")

    def _in_my_unit(self, other: Any, op: str) -> float:
        o = self._coerce(other)
        if self._unit.offset or o._unit.offset:
            raise UnitError(f"ambiguous {op} with offset unit ({self._unit}, {o._unit})")
        if o._unit == self._unit:  # fast path: same unit, no conversion
            return o._magnitude
        return self._system.to(o, self._unit).magnitude

    def _combine(self, other: Any, sign: int) -> NativeQuantity:
        o = self._coerce(other)
        if self._unit.offset or o._unit.offset:
            raise UnitError(f"ambiguous product with offset unit ({self._unit}, {o._unit})")
        if not o._unit.terms:  # fast path: scaling by a plain number
            unit = self._unit
        elif not self._unit.terms and sign > 0:
            unit = o._unit
        else:
            unit = self._system._product(self._unit, o._unit, sign)
        mag = self._magnitude * o._magnitude if sign > 0 else self._magnitude / o._magnitude
        return NativeQuantity(mag, unit, self._system)

    # --- arithmetic ------------------------------------------------------------------
    def __add__(self, other: Any) -> NativeQuantity:
        return NativeQuantity(
            self._magnitude + self._in_my_unit(other, "addition"), self._unit, self._system
        )

    def __radd__(self, other: Any) -> NativeQuantity:
        return self._coerce(other) + self

    def __sub__(self, other: Any) -> NativeQuantity:
        return NativeQuantity(
            self._magnitude - self._in_my_unit(other, "subtraction"), self._unit, self._system
        )

    def __rsub__(self, other: Any) -> NativeQuantity:
        return self._coerce(other) - self

    def __mul__(self, other: Any) -> NativeQuantity:
        return self._combine(other, 1)

    def __rmul__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._combine(self, 1)

    def __truediv__(self, other: Any) -> NativeQuantity:
        return self._combine(other, -1)

    def __rtruediv__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._combine(self, -1)

    def __pow__(self, exponent: float) -> NativeQuantity:
        if self._unit.offset:
            raise UnitError(f"ambiguous power of offset unit ({self._unit})")
        exp = Fraction(exponent).limit_denominator(1000)
        unit = self._system._power(self._unit, exp)
        return NativeQuantity(self._magnitude**exponent, unit, self._system)

    def __neg__(self) -> NativeQuantity:
        return NativeQuantity(-self._magnitude, self._unit, self._system)

    # --- comparison (offset units compare by absolute value) -------------------------
    def _absolute_pair(self, other: Any) -> tuple[float, float]:
        o = self._coerce(other)
        if self._unit.dims != o._unit.dims:
            raise UnitError(f"cannot compare {self._unit} with {o._unit}")
        return self._system._to_si(self), self._system._to_si(o)

    def __eq__(self, other: object) -> bool:
        try:
            a, b = self._absolute_pair(other)
        except (UnitError, TypeError):
            return False
        return math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)

    def __lt__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a < b

    def __le__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a <= b

    def __gt__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a > b

    def __ge__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a >= b


class NativeUnitSystem:
    """Stdlib-only implementation of the ``UnitSystem`` port."""

    name = "native"

    def __init__(self, *, angles_as_dimension: bool = False) -> None:
        self._dim_names = BASE_DIMENSIONS + ((ANGLE,) if angles_as_dimension else ())
        self._zero: Dims = tuple(Fraction(0) for _ in self._dim_names)
        self._units: dict[str, _UnitDef] = {}
        self._definitions: list[str] = []
        self._cache: dict[str, NativeUnit] = {}
        self.dimensionless = NativeUnit((), 1.0, self._zero)
        for line in DEFINITIONS.strip().splitlines():
            self._load_builtin(line)

    # --- definitions -----------------------------------------------------------------
    def _load_builtin(self, line: str) -> None:
        words = line.split()
        prefixable = "+" in words
        body = " ".join(w for w in words if w != "+")
        if "!" in body:  # base unit
            name, rest = (p.strip() for p in body.split("!"))
            dim, *factor = rest.split()
            dims = list(self._zero)
            if dim in self._dim_names:
                dims[self._dim_names.index(dim)] = Fraction(1)
            self._add(name, _UnitDef(float(factor[0]) if factor else 1.0, tuple(dims), 0.0,
                                     prefixable), line)  # fmt: skip
        elif "@" in body:  # offset unit: name @ offset [factor] K
            name, rest = (p.strip() for p in body.split("@"))
            parts = rest.split()
            offset = float(parts[0])
            factor = float(parts[1]) if len(parts) == 3 else 1.0
            unit = self.parse_unit(parts[-1])
            # The offset is written in the unit's own scale (459.67 degF), as `_to_si` uses it.
            self._add(name, _UnitDef(factor * unit.factor, unit.dims, offset), line)
        else:
            name, rest = (p.strip() for p in body.split("=", 1))
            factor, unit = self._parse_rhs(rest)
            self._add(name, _UnitDef(factor * unit.factor, unit.dims, 0.0, prefixable), line)

    def _add(self, name: str, unit: _UnitDef, line: str) -> None:
        if name in self._units:
            raise UnitError(f"unit {name!r} is already defined")
        self._units[name] = unit
        self._definitions.append(" ".join(line.split()))
        self._cache.clear()

    def _parse_rhs(self, text: str) -> tuple[float, NativeUnit]:
        head, _, tail = text.strip().partition(" ")
        try:
            factor = float(head)
        except ValueError:
            return 1.0, self.parse_unit(text)
        return factor, self.parse_unit(tail.strip() or "1")

    def define(self, definition: str) -> None:
        """Register ``name = [factor] unit-expression`` (REQ-UNI-008)."""
        name, sep, rest = definition.partition("=")
        name = name.strip()
        if not sep or not _NAME.fullmatch(name):
            raise UnitError(f"invalid unit definition: {definition!r}")
        if self._lookup(name) is not None:
            raise UnitError(f"unit {name!r} is already defined")
        factor, unit = self._parse_rhs(rest)
        if unit.offset:
            raise UnitError("custom units cannot be defined from offset units")
        self._add(name, _UnitDef(factor * unit.factor, unit.dims), definition)

    def _lookup(self, name: str) -> tuple[float, _UnitDef] | None:
        """Exact name first, then prefix + prefixable unit (``mm``, ``kN``)."""
        exact = self._units.get(name)
        if exact is not None:
            return 1.0, exact
        for prefix in sorted(PREFIXES, key=len, reverse=True):
            if name.startswith(prefix) and len(name) > len(prefix):
                base = self._units.get(name[len(prefix) :])
                if base is not None and base.prefixable:
                    return PREFIXES[prefix], base
        return None

    # --- parsing ---------------------------------------------------------------------
    def parse_unit(self, text: str) -> NativeUnit:
        cached = self._cache.get(text)
        if cached is None:
            cached = self._cache[text] = self._parse(text)
        return cached

    def _parse(self, text: str) -> NativeUnit:
        tokens = _tokenize(text)
        if not tokens:
            return self.dimensionless
        terms, pos = _parse_product(tokens, 0)
        if pos != len(tokens):
            raise UnitError(f"invalid unit {text!r}: unexpected {tokens[pos]!r}")
        return self._build(terms, text)

    def _build(self, raw: list[tuple[str, Fraction]], text: str = "") -> NativeUnit:
        merged: dict[str, Fraction] = {}
        for name, exp in raw:
            merged[name] = merged.get(name, Fraction(0)) + exp
        terms = tuple((n, e) for n, e in merged.items() if e != 0)
        factor, dims, offset = 1.0, list(self._zero), 0.0
        for name, exp in terms:
            found = self._lookup(name)
            if found is None:
                raise UnitError(f"unknown unit {name!r}" + (f" in {text!r}" if text else ""))
            prefix, unit = found
            if unit.offset:
                if len(terms) != 1 or exp != 1:
                    raise UnitError(f"offset unit {name!r} must be used alone; use K instead")
                offset = unit.offset
            factor *= (prefix * unit.factor) ** float(exp)
            dims = [d + exp * u for d, u in zip(dims, unit.dims, strict=True)]
        return NativeUnit(terms, factor, tuple(dims), offset)

    def _product(self, a: NativeUnit, b: NativeUnit, sign: int) -> NativeUnit:
        return self._build(list(a.terms) + [(n, e * sign) for n, e in b.terms])

    def _power(self, a: NativeUnit, exp: Fraction) -> NativeUnit:
        return self._build([(n, e * exp) for n, e in a.terms])

    def format_unit(self, unit: Any) -> str:
        return str(self._unit(unit))

    # --- quantities ------------------------------------------------------------------
    def _unit(self, unit: Any) -> NativeUnit:
        return unit if isinstance(unit, NativeUnit) else self.parse_unit(unit)

    def quantity(self, magnitude: float, unit: Any) -> NativeQuantity:
        return NativeQuantity(float(magnitude), self._unit(unit), self)

    def _to_si(self, q: NativeQuantity) -> float:
        return (q.magnitude + q.unit.offset) * q.unit.factor

    def to(self, quantity: NativeQuantity, unit: Any) -> NativeQuantity:
        target = self._unit(unit)
        if quantity.unit.dims != target.dims:
            raise UnitError(
                f"cannot convert from {quantity.unit or '1'} ({self._describe(quantity.unit)})"
                f" to {target or '1'} ({self._describe(target)})"
            )
        return NativeQuantity(self._to_si(quantity) / target.factor - target.offset, target, self)

    def is_compatible(self, a: Any, b: Any) -> bool:
        return self._unit(a).dims == self._unit(b).dims

    def is_dimensionless(self, unit: Any) -> bool:
        return self._unit(unit).dims == self._zero

    def constant(self, name: str) -> NativeQuantity:
        try:
            value, unit = CONSTANTS[name]
        except KeyError:
            raise UnitError(f"unknown constant const.{name}") from None
        return self.quantity(value, unit)

    def fingerprint(self) -> str:
        payload = "\n".join([*self._dim_names, *self._definitions, repr(sorted(CONSTANTS.items()))])
        return "native:" + hashlib.sha256(payload.encode()).hexdigest()[:16]

    def _describe(self, unit: NativeUnit) -> str:
        parts = [(n, e) for n, e in zip(self._dim_names, unit.dims, strict=True) if e]
        return _format_terms(tuple((f"[{n}]", e) for n, e in parts)) or "dimensionless"


# --- grammar -------------------------------------------------------------------------
def _tokenize(text: str) -> list[str]:
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            raise UnitError(f"invalid unit {text!r} at position {pos}")
        tokens.append(next(g for g in match.groups() if g is not None))
        pos = match.end()
    return tokens


def _parse_product(tokens: list[str], pos: int) -> tuple[list[tuple[str, Fraction]], int]:
    terms, pos = _parse_power(tokens, pos)
    while pos < len(tokens) and tokens[pos] in "*/":
        sign = 1 if tokens[pos] == "*" else -1
        more, pos = _parse_power(tokens, pos + 1)
        terms += [(n, e * sign) for n, e in more]
    return terms, pos


def _parse_power(tokens: list[str], pos: int) -> tuple[list[tuple[str, Fraction]], int]:
    if pos >= len(tokens):
        raise UnitError("invalid unit: unexpected end")
    tok = tokens[pos]
    if tok == "(":
        terms, pos = _parse_product(tokens, pos + 1)
        if pos >= len(tokens) or tokens[pos] != ")":
            raise UnitError("invalid unit: missing ')'")
        pos += 1
    elif tok == "1":
        terms, pos = [], pos + 1
    elif _NAME.fullmatch(tok):
        terms, pos = [(tok, Fraction(1))], pos + 1
    else:
        raise UnitError(f"invalid unit: unexpected {tok!r}")
    if pos < len(tokens) and tokens[pos] == "**":
        if pos + 1 >= len(tokens) or not re.fullmatch(r"-?\d+(?:\.\d+)?", tokens[pos + 1]):
            raise UnitError("invalid unit: '**' needs a numeric exponent")
        exp = Fraction(tokens[pos + 1])
        terms, pos = [(n, e * exp) for n, e in terms], pos + 2
    return terms, pos


def _format_exp(exp: Fraction) -> str:
    if exp == 1:
        return ""
    text = str(exp.numerator) if exp.denominator == 1 else repr(float(exp))
    return f"**{text}"


def _format_terms(terms: tuple[tuple[str, Fraction], ...]) -> str:
    """``num*num/den/den**2``: numerator in order of appearance, then denominators."""
    num = [f"{n}{_format_exp(e)}" for n, e in terms if e > 0]
    den = [f"{n}{_format_exp(-e)}" for n, e in terms if e < 0]
    if not num and not den:
        return ""
    return "/".join(["*".join(num) or "1", *den])


def create(*, angles_as_dimension: bool = False) -> NativeUnitSystem:
    """Create the native unit system."""
    return NativeUnitSystem(angles_as_dimension=angles_as_dimension)
