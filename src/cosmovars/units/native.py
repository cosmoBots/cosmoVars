"""Native unit engine: stdlib only, implementing the ``UnitSystem`` port (ADR-0004).

Model
-----
* A unit is an ordered product of named terms with rational exponents (``mm``,
  ``m/s**2``). Terms keep the names the user wrote, so formatting is stable and readable;
  conversions go through the SI factor (an exact :class:`~fractions.Fraction` where the
  definition allows) and the dimension vector derived from the terms.
* Dimensions: the seven SI base dimensions, information (``bit``) and the angle, the
  last one tracked but mostly erased
  (option H, ADR-0004): two units whose dimensions differ only in the angle are compatible,
  as in the SI (``rad/s * m`` -> ``m/s``, ``N*m*rad`` -> ``J``), *except* when the rest of
  the dimension is a power of time alone (frequency, angular acceleration, dimensionless).
  There a plain ``1/s`` may mean cycles or radians per second and the engine cannot know
  which, so mixing it with an angular unit is a :class:`UnitError` (``rpm`` -> ``Hz``,
  ``1[rpm] == 1[1/min]``, ``90[deg] + k``); ``* 1[rev]`` or ``* 1[rad]`` says which it is.
* Temperatures: ``degC`` and ``degF`` are *points* of a scale (they carry an offset);
  ``delta_degC`` and ``delta_degF`` are *differences*. point - point = difference,
  point ± difference = point; adding or multiplying points is a :class:`UnitError`
  (REQ-UNI-006). ``K`` is absolute and acts as a difference next to a point.
* Levels (model T, ``docs/studies/logarithmic-units.md``): absolute levels (``dBm``,
  ``dBV``, ``ABmag``) are points too, ``L = k * log10(x / reference)``; relative ones
  (``dB``, ``Np``, ``dex``, ``mag``) are units of the dimensions ``level`` and
  ``decimal_ratio``, their differences. A level converts to its linear quantity and back
  exponentially, and to another level of the same reference dimension by an offset.
* Products and quotients merge terms of the same dimension into the one that appears
  first (``2[m] * 3[mm]`` is ``0.006 m**2``), never into derived names (``N*m`` stays).
* Grammar (one way to write each thing): names, ``*``, ``/``, ``**`` with a signed integer
  or decimal exponent, parentheses, and ``1`` for "no unit" (``1/s``). Micro is ``u``.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from cosmovars.errors import UnitError
from cosmovars.units.base import close

BASE_DIMENSIONS = (
    "length", "mass", "time", "current", "temperature", "amount", "luminosity",
    "information", "level", "decimal_ratio", "angle",
)  # fmt: skip
# The angle goes last: option H compares the dimensions before it (``_angle_clash``).

Dims = tuple[Fraction, ...]

_ZERO = Fraction(0)
_ONE = Fraction(1)
_TIME = BASE_DIMENSIONS.index("time")
_ANGLE = BASE_DIMENSIONS.index("angle")


def _angle_clash(a: Dims, b: Dims) -> bool | None:
    """Compatibility of two dimensions under option H (module docstring).

    ``None`` when compatible, ``True`` when only the angle makes them incompatible and
    ``False`` when the physical dimensions differ.
    """
    if a == b:
        return None
    if a[:_ANGLE] != b[:_ANGLE]:
        return False
    pure_time = all(e == 0 for i, e in enumerate(a[:_ANGLE]) if i != _TIME)
    return True if pure_time else None


class _AngleClashError(UnitError):
    """A plain frequency (or number) mixed with an angular unit (option H, ADR-0004)."""

    def __init__(self, a: NativeUnit, b: NativeUnit) -> None:
        super().__init__(
            f"cannot mix {_name(a)} and {_name(b)}: only one of them carries an angle, and a"
            " plain value may mean cycles or radians. Write * 1[rev] (cycles) or * 1[rad]"
            " (radians) to say which, or divide by 1[rev] to get a plain frequency"
        )


def _name(unit: NativeUnit) -> str:
    """The unit as written, ``1`` when dimensionless (for messages)."""
    return str(unit) or "1"


#: SI prefixes. ``u`` is the only spelling of micro (ASCII, one way to write it).
PREFIXES: dict[str, Fraction] = {
    name: Fraction(10) ** power
    for name, power in {
        "Q": 30, "R": 27, "Y": 24, "Z": 21, "E": 18, "P": 15, "T": 12, "G": 9, "M": 6,
        "k": 3, "h": 2, "da": 1, "d": -1, "c": -2, "m": -3, "u": -6, "n": -9, "p": -12,
        "f": -15, "a": -18, "z": -21, "y": -24, "r": -27, "q": -30,
    }.items()
}  # fmt: skip

#: Binary prefixes (IEC), for units of information only.
BINARY_PREFIXES: dict[str, Fraction] = {
    name: Fraction(2) ** (10 * (i + 1))
    for i, name in enumerate(("Ki", "Mi", "Gi", "Ti", "Pi", "Ei", "Zi", "Yi"))
}
#: The prefixes a unit may take, by the mark in its definition: ``+`` for the SI ones,
#: ``+i`` for units of information (SI from kilo up, so ``dB`` is never a decibyte, and
#: binary).
PREFIX_GROUPS: dict[str, frozenset[str]] = {
    "+": frozenset(PREFIXES),
    "+i": frozenset(p for p, f in PREFIXES.items() if f >= 1000) | frozenset(BINARY_PREFIXES),
}
_ALL_PREFIXES = PREFIXES | BINARY_PREFIXES
_PREFIXES_LONGEST_FIRST = sorted(_ALL_PREFIXES, key=len, reverse=True)

#: Built-in definitions, in dependency order: ``name = [factor] expression`` plus flags.
#: ``!`` marks a base unit of the dimension named after it; ``+`` makes a unit prefixable
#: (``+i``: the prefixes of information, ``PREFIX_GROUPS``); ``@ offset [factor] unit``
#: defines a point of a temperature scale; ``~ k relative reference`` an absolute level,
#: ``L = k * log10(x / reference)`` in the unit ``relative``.
DEFINITIONS = """
m       ! length        +
g       ! mass          +   0.001
s       ! time          +
A       ! current       +
K       ! temperature   +
mol     ! amount        +
cd      ! luminosity    +
bit     ! information   +i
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
B       = 8 bit         +i
yd      = 0.9144 m
mi      = 1609.344 m
nmi     = 1852 m
mil     = 0.001 inch
angstrom = 1e-10 m
ha      = 10000 m**2
week    = 7 d
yr      = 365.25 d
lb      = 0.45359237 kg
oz      = 1/16 lb
kn      = nmi/h
mph     = mi/h
atm     = 101325 Pa
Torr    = 101325/760 Pa
mmHg    = 133.322387415 Pa
ksi     = 1000 psi
kgf     = 9.80665 N
Wh      = 3600 J        +
cal     = 4.184 J       +
Ah      = 3600 C        +
BTU     = 1055.05585262 J
hp      = 550 ft*lbf/s
lm      = cd*sr         +
lx      = lm/m**2       +
dpt     = 1/m
gauss   = 0.0001 T
Oe      = 79.57747154594767 A/m
AU      = 149597870700 m +
ly      = 9460730472580800 m +
pc      = 206264.80624709636 AU +
Jy      = 1e-26 W/m**2/Hz +
mas     = 0.001 arcsec
delta_degC = K
delta_degF = 5/9 K
degC    @ 273.15 K
degF    @ 459.67 5/9 K
dB      ! level
Np      = 8.685889638065035 dB
dex     ! decimal_ratio
mag     = -0.4 dex
dBm     ~ 10 dB 1 mW
dBW     ~ 10 dB 1 W
dBV     ~ 20 dB 1 V
dBuV    ~ 20 dB 1 uV
ABmag   ~ -2.5 mag 3.630780547701003e-23 W/m**2/Hz
STmag   ~ -2.5 mag 0.03630780547701003 W/m**3
"""

#: The difference unit of each point (point - point): temperatures and absolute levels.
DELTA_UNIT = {
    "degC": "delta_degC", "degF": "delta_degF",
    "dBm": "dB", "dBW": "dB", "dBV": "dB", "dBuV": "dB", "ABmag": "mag", "STmag": "mag",
}  # fmt: skip

#: Physical constants exposed as ``const.<name>`` (REQ-EXP-013). CODATA 2022 (SI 2019 exact
#: values for ``c``, ``h``, ``k_B``, ``N_A``, ``q_e``), the edition astropy uses.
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
    "eps0": (8.8541878188e-12, "F/m"),
    "mu0": (1.25663706127e-06, "N/A**2"),
    "sigma_SB": (5.670374419e-08, "W/m**2/K**4"),
    # IAU 2015 nominal values (Resolution B3); the masses follow from GM / G.
    "GM_earth": (3.986004e14, "m**3/s**2"),
    "GM_sun": (1.3271244e20, "m**3/s**2"),
    "R_earth": (6.3781e6, "m"),  # equatorial
    "R_sun": (6.957e8, "m"),
    "L_sun": (3.828e26, "W"),
    "M_earth": (3.986004e14 / 6.6743e-11, "kg"),
    "M_sun": (1.3271244e20 / 6.6743e-11, "kg"),
}

_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_TOKEN = re.compile(r"\s*(?:(\*\*)|([*/()])|(-?\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z_0-9]*))")
_MICRO_SIGNS = "µμ"  # micro sign and Greek mu


def _scale(magnitude: float, ratio: Fraction) -> float:
    """``magnitude * ratio`` with the exact ratio, rounding once for typical values."""
    if ratio.denominator == 1:
        return magnitude * ratio.numerator
    return magnitude * ratio.numerator / ratio.denominator


def _power(base: Fraction, exponent: Fraction) -> Fraction:
    """``base ** exponent``, exact for integer exponents."""
    if exponent.denominator == 1:
        return base ** int(exponent)
    return Fraction(float(base) ** float(exponent))


#: Entries of each cache of a unit system; when full it starts again (few pairs repeat).
CACHE_SIZE = 4096


def _remember[K, V](cache: dict[K, V], key: K, value: V) -> V:
    """Store ``value`` under ``key`` in a bounded cache and return it."""
    if len(cache) >= CACHE_SIZE:
        cache.clear()
    cache[key] = value
    return value


def _power_of(dims: Dims, base: Dims) -> Fraction | None:
    """``k`` if ``dims == k * base`` for a non-zero integer ``k`` (``Hz`` is ``s**-1``)."""
    k: Fraction | None = None
    for d, b in zip(dims, base, strict=True):
        if b == 0:
            if d != 0:
                return None
            continue
        if k is None:
            k = d / b
        elif d / b != k:
            return None
    if k is None or k == 0 or k.denominator != 1:
        return None
    return k


@dataclass(frozen=True, slots=True)
class Level:
    """An absolute level: ``L = k * log10(x / reference)``, with ``reference`` the SI value
    of a quantity of dimensions ``dims`` (``dBm``: 10, 0.001, power)."""

    k: Fraction
    reference: Fraction
    dims: Dims


@dataclass(frozen=True, slots=True)
class _UnitDef:
    factor: Fraction  # SI factor of one unit
    dims: Dims
    offset: Fraction = _ZERO  # absolute SI value = (value + offset) * factor (points only)
    prefixes: frozenset[str] = frozenset()  # the prefixes it may take (``PREFIX_GROUPS``)
    #: Terms of a compound unit that may be expanded when simplifying (``rpm`` -> ``rev/min``)
    #: and the number in its definition. Only non-prefixable units with several terms.
    expansion: tuple[tuple[str, Fraction], ...] | None = None
    number: Fraction = _ONE
    level: Level | None = None  # absolute levels; their dims are those of the relative unit


@dataclass(frozen=True, slots=True)
class NativeUnit:
    """Ordered product of named terms; equality is textual (``N != kg*m/s**2``)."""

    terms: tuple[tuple[str, Fraction], ...]
    factor: Fraction
    dims: Dims
    offset: Fraction = _ZERO
    level: Level | None = None
    _hash: int = field(init=False, repr=False, compare=False, default=0)

    def __post_init__(self) -> None:
        # Units are keys of the system's caches: hash them once (Fraction hashes in Python).
        key = (self.terms, self.factor, self.dims, self.offset, self.level)
        object.__setattr__(self, "_hash", hash(key))

    def __hash__(self) -> int:
        return self._hash

    def __str__(self) -> str:
        return _format_terms(self.terms)

    @property
    def is_point(self) -> bool:
        """True for a point of a scale: a temperature (``degC``) or an absolute level
        (``dBm``)."""
        return bool(self.offset) or self.level is not None

    @property
    def is_difference(self) -> bool:
        """True for ``delta_degC`` / ``delta_degF``."""
        return len(self.terms) == 1 and self.terms[0][0] in ("delta_degC", "delta_degF")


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
        """Numeric value in the quantity's own unit."""
        return self._magnitude

    @property
    def unit(self) -> NativeUnit:
        """Unit of the quantity."""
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

    def _check_dims(self, other: NativeQuantity, op: str) -> None:
        clash = self._system._relation(self._unit, other._unit)[0]
        if clash:
            raise _AngleClashError(self._unit, other._unit)
        if clash is not None:
            raise UnitError(f"cannot {op} {_name(self._unit)} and {_name(other._unit)}")

    def _in_my_unit(self, other: NativeQuantity) -> float:
        """``other``'s magnitude expressed in this quantity's unit (no offsets involved)."""
        if other._unit == self._unit:  # fast path: same unit, no conversion
            return other._magnitude
        return _scale(other._magnitude, self._system._relation(other._unit, self._unit)[1])

    def _additive(self, other: Any, sign: int) -> NativeQuantity:
        o = self._coerce(other)
        op = "add" if sign > 0 else "subtract"
        self._check_dims(o, op)
        a, b = self._unit, o._unit
        if a.is_point and b.is_point:
            if sign > 0 and a.level is not None:
                raise UnitError(
                    f"cannot add two levels ({a}, {b}): to add the powers, declare a"
                    " parameter in a linear unit (W) for each and add those"
                )
            if sign > 0:
                raise UnitError(f"cannot add two temperatures ({a}, {b})")
            delta = self._system.parse_unit(DELTA_UNIT[a.terms[0][0]])
            if a.level is not None:  # in the scale of the first: 13[dBm] - 10[dBW] = -27 dB
                span = self._magnitude - self._system.to(o, a).magnitude
                return NativeQuantity(span, delta, self._system)
            span = self._system._to_si(self) - self._system._to_si(o)
            return NativeQuantity(span / float(delta.factor), delta, self._system)
        if a.is_point:  # point ± difference (or kelvin) stays a point
            return NativeQuantity(self._magnitude + sign * self._in_my_unit(o), a, self._system)
        if b.is_point:
            if sign > 0:  # difference (or kelvin) + point: the point, as point + difference
                return o._additive(self, 1)
            raise UnitError(f"ambiguous {op} of {a} and the point {b} of a scale")
        return NativeQuantity(self._magnitude + sign * self._in_my_unit(o), a, self._system)

    def _combine(self, other: Any, sign: int) -> NativeQuantity:
        o = self._coerce(other)
        if self._unit.is_point or o._unit.is_point:
            raise UnitError(f"ambiguous product with a point of a scale ({self._unit}, {o._unit})")
        magnitude = self._magnitude * o._magnitude if sign > 0 else self._magnitude / o._magnitude
        if not o._unit.terms:  # fast path: scaling by a plain number
            return NativeQuantity(magnitude, self._unit, self._system)
        if not self._unit.terms and sign > 0:
            return NativeQuantity(magnitude, o._unit, self._system)
        unit, scale = self._system._product(self._unit, o._unit, sign)
        return NativeQuantity(_scale(magnitude, scale), unit, self._system)

    # --- arithmetic ------------------------------------------------------------------
    def __add__(self, other: Any) -> NativeQuantity:
        return self._additive(other, 1)

    def __radd__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._additive(self, 1)

    def __sub__(self, other: Any) -> NativeQuantity:
        return self._additive(other, -1)

    def __rsub__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._additive(self, -1)

    def __mul__(self, other: Any) -> NativeQuantity:
        return self._combine(other, 1)

    def __rmul__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._combine(self, 1)

    def __truediv__(self, other: Any) -> NativeQuantity:
        return self._combine(other, -1)

    def __rtruediv__(self, other: Any) -> NativeQuantity:
        return self._coerce(other)._combine(self, -1)

    def __pow__(self, exponent: float) -> NativeQuantity:
        if self._unit.is_point:
            raise UnitError(f"ambiguous power of a point of a scale ({self._unit})")
        exp = Fraction(exponent).limit_denominator(1000)
        unit, _ = self._system._build([(n, e * exp) for n, e in self._unit.terms])
        return NativeQuantity(self._magnitude**exponent, unit, self._system)

    def __neg__(self) -> NativeQuantity:
        return NativeQuantity(-self._magnitude, self._unit, self._system)

    # --- comparison (in the unit of the left one; the rule of ``close``) --------------
    def _absolute_pair(self, other: Any) -> tuple[float, float]:
        """Both magnitudes in this quantity's unit (points by absolute value). A level and
        a linear quantity do not compare, nor units where one grows as the other shrinks
        (``mag`` and ``dex``): the order would be reversed without notice."""
        o = self._coerce(other)
        clash, ratio = self._system._relation(self._unit, o._unit)
        if clash:
            raise _AngleClashError(self._unit, o._unit)
        if clash is not None:
            raise UnitError(f"cannot compare {_name(self._unit)} with {_name(o._unit)}")
        if ratio < 0:
            raise UnitError(
                f"cannot compare {_name(self._unit)} with {_name(o._unit)}: one grows where"
                " the other shrinks"
            )
        return self._magnitude, self._system.to(o, self._unit).magnitude

    def __eq__(self, other: object) -> bool:
        """Equal in absolute value. Incompatible units raise ``UnitError``, as ``<`` does
        (``1[m] == 1[s]`` is a mistake, not ``False``; REQ-UNI-002); only a value that is
        not a number (text, booleans) compares unequal."""
        try:
            a, b = self._absolute_pair(other)
        except TypeError:
            return False
        return close(a, b)

    def __lt__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a < b and not close(a, b)

    def __le__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a < b or close(a, b)

    def __gt__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a > b and not close(a, b)

    def __ge__(self, other: Any) -> bool:
        a, b = self._absolute_pair(other)
        return a > b or close(a, b)


class NativeUnitSystem:
    """Stdlib-only implementation of the ``UnitSystem`` port."""

    name = "native"

    def __init__(self) -> None:
        self._zero: Dims = tuple(_ZERO for _ in BASE_DIMENSIONS)
        self._units: dict[str, _UnitDef] = {}
        self._cache: dict[str, NativeUnit] = {}
        self._lookups: dict[str, tuple[Fraction, _UnitDef] | None] = {}
        # Units are immutable, so products and relations between two of them are cached:
        # a store repeats the same few pairs of units in every expression.
        self._products: dict[tuple[NativeUnit, NativeUnit, int], tuple[NativeUnit, Fraction]]
        self._products = {}
        self._relations: dict[tuple[NativeUnit, NativeUnit], tuple[bool | None, Fraction]] = {}
        self.dimensionless = NativeUnit((), _ONE, self._zero)
        for line in DEFINITIONS.strip().splitlines():
            self._load_builtin(line)

    # --- definitions -----------------------------------------------------------------
    def _load_builtin(self, line: str) -> None:
        words = line.split()
        marks = [w for w in words if w in PREFIX_GROUPS]
        prefixes = PREFIX_GROUPS[marks[0]] if marks else frozenset()
        body = " ".join(w for w in words if w not in PREFIX_GROUPS)
        if "!" in body:  # base unit
            name, rest = (p.strip() for p in body.split("!"))
            dim, *scale = rest.split()
            dims = list(self._zero)
            dims[BASE_DIMENSIONS.index(dim)] = _ONE
            factor_value = Fraction(scale[0]) if scale else _ONE
            self._add(name, _UnitDef(factor_value, tuple(dims), _ZERO, prefixes), line)
        elif "~" in body:  # absolute level: name ~ k relative reference
            name, rest = (p.strip() for p in body.split("~"))
            k, relative, reference = rest.split(None, 2)
            number, ref_unit = self._parse_rhs(reference)
            level = Level(Fraction(k), number * ref_unit.factor, ref_unit.dims)
            base = self._found(relative)[1]
            self._add(name, _UnitDef(base.factor, base.dims, level=level), line)
        elif "@" in body:  # point of a scale: name @ offset [factor] unit
            name, rest = (p.strip() for p in body.split("@"))
            parts = rest.split()
            offset = Fraction(parts[0])
            factor = Fraction(parts[1]) if len(parts) == 3 else _ONE
            unit = self.parse_unit(parts[-1])
            # The offset is written in the unit's own scale (459.67 degF), as `_to_si` uses it.
            self._add(name, _UnitDef(factor * unit.factor, unit.dims, offset), line)
        else:
            name, rest = (p.strip() for p in body.split("=", 1))
            factor, unit = self._parse_rhs(rest)
            expansion = unit.terms if not prefixes and len(unit.terms) > 1 else None
            definition = _UnitDef(
                factor * unit.factor, unit.dims, _ZERO, prefixes, expansion, factor
            )
            self._add(name, definition, line)

    def is_angle(self, unit: Any) -> bool:
        """True for units that carry an angle (``rad``, ``deg``, ``rpm``, ``rad/s``…)."""
        return self._unit(unit).dims[_ANGLE] != 0

    def _add(self, name: str, unit: _UnitDef, line: str) -> None:
        self._units[name] = unit
        self._cache.clear()
        self._lookups.clear()

    def _parse_rhs(self, text: str) -> tuple[Fraction, NativeUnit]:
        head, _, tail = text.strip().partition(" ")
        try:
            factor = Fraction(head)
        except ValueError:
            return _ONE, self.parse_unit(text)
        return factor, self.parse_unit(tail.strip() or "1")

    def _lookup(self, name: str) -> tuple[Fraction, _UnitDef] | None:
        """Exact name first, then a prefix the unit takes + the unit (``mm``, ``kN``,
        ``MiB``)."""
        if name in self._lookups:
            return self._lookups[name]
        found: tuple[Fraction, _UnitDef] | None = None
        exact = self._units.get(name)
        if exact is not None:
            found = (_ONE, exact)
        else:
            for prefix in _PREFIXES_LONGEST_FIRST:
                if name.startswith(prefix) and len(name) > len(prefix):
                    base = self._units.get(name[len(prefix) :])
                    if base is not None and prefix in base.prefixes:
                        found = (_ALL_PREFIXES[prefix], base)
                        break
        self._lookups[name] = found
        return found

    # --- parsing ---------------------------------------------------------------------
    def parse_unit(self, text: str) -> NativeUnit:
        """Parse a unit expression such as ``"m/s**2"`` (REQ-UNI-004)."""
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
        unit, _ = self._build(terms, text)
        return unit

    def _build(
        self,
        raw: list[tuple[str, Fraction]],
        text: str = "",
        *,
        simplify: bool = False,
    ) -> tuple[NativeUnit, Fraction]:
        """Unit from raw terms and the factor the magnitude must be scaled by.

        With ``simplify`` (products and quotients) the terms are reduced by
        :meth:`_simplify`; the scale keeps the quantity's value unchanged.
        """
        merged: dict[str, Fraction] = {}
        for name, exp in raw:
            merged[name] = merged.get(name, _ZERO) + exp
        for name in merged:
            if self._lookup(name) is None:
                raise UnitError(self._unknown_unit(name, text))
        scale = _ONE
        if simplify:
            merged, scale = self._simplify(merged)
        terms = tuple((n, e) for n, e in merged.items() if e != 0)
        factor, dims, offset, level = _ONE, list(self._zero), _ZERO, None
        for name, exp in terms:
            prefix, definition = self._found(name)
            if definition.offset:
                if len(terms) != 1 or exp != 1:
                    raise UnitError(f"offset unit {name!r} must be used alone; use K instead")
                offset = definition.offset
            if definition.level is not None:
                if len(terms) != 1 or exp != 1:
                    raise UnitError(
                        f"the level {name!r} must be used alone (a density in dBm/Hz needs"
                        " its linear unit, mW/Hz); relative levels combine: dB/m"
                    )
                level = definition.level
            factor *= _power(prefix * definition.factor, exp)
            dims = [d + exp * u for d, u in zip(dims, definition.dims, strict=True)]
        return NativeUnit(terms, factor, tuple(dims), offset, level), scale

    def _found(self, name: str) -> tuple[Fraction, _UnitDef]:
        """Prefix and definition of a name already known to exist."""
        entry = self._lookup(name)
        assert entry is not None
        return entry

    def _simplify(self, merged: dict[str, Fraction]) -> tuple[dict[str, Fraction], Fraction]:
        """Readable terms for a computed unit (ADR-0004) and the scale of the magnitude.

        :meth:`_fold` merges related dimensions; then a compound non-prefixable unit
        (``rpm``) is expanded into its definition (``rev/min``) only if that leaves fewer
        terms: ``rpm*min`` gives ``rev``, ``rpm*N*m`` stays. SI derived units are
        prefixable and never expanded, so ``kW*h`` stays.
        """
        best, scale = self._fold(merged)
        improved = True
        while improved:
            improved = False
            for name, exp in best.items():
                definition = self._found(name)[1]
                if definition.expansion is None:
                    continue
                trial = {n: e for n, e in best.items() if n != name}
                for part, part_exp in definition.expansion:
                    trial[part] = trial.get(part, _ZERO) + part_exp * exp
                folded, trial_scale = self._fold(trial)
                if len(folded) < len(best):
                    scale *= _power(definition.number, exp) * trial_scale
                    best, improved = folded, True
                    break
        return self._reduce_ratios(best, scale)

    def _reduce_ratios(
        self, terms: dict[str, Fraction], scale: Fraction
    ) -> tuple[dict[str, Fraction], Fraction]:
        """``percent`` and ``ppm`` become their factor in a product or quotient: alone
        (one of them, to the power 1) they stay. ``10[m]*50[percent]`` is ``5 m``;
        ``50[percent]*50[percent]`` is ``0.25``. Angles have a dimension, so they stay."""
        ratios = [n for n in terms if self._found(n)[1].dims == self._zero]
        if not ratios or (len(terms) == 1 and terms[ratios[0]] == 1):
            return terms, scale
        for name in ratios:
            prefix, definition = self._found(name)
            scale *= _power(prefix * definition.factor, terms[name])
        return {n: e for n, e in terms.items() if n not in ratios}, scale

    def _fold(self, merged: dict[str, Fraction]) -> tuple[dict[str, Fraction], Fraction]:
        """Merge terms whose dimension is an integer power of another's into the lower
        power (``L`` into ``m``, as ``m**3``; equal dimensions into the first that
        appears). If the dimensions cancel out, no unit is left (``Hz*s``, ``N*m/J``).

        Offset units and dimensionless named units (``percent``) are kept as they are.
        """
        scale = _ONE
        kept: dict[str, Fraction] = {}
        for name, exp in merged.items():
            prefix, definition = self._found(name)
            if definition.offset or definition.level or definition.dims == self._zero:
                kept[name] = kept.get(name, _ZERO) + exp
                continue
            for other in kept:
                p0, d0 = self._found(other)
                if d0.offset or d0.level or d0.dims == self._zero:
                    continue
                if (k := _power_of(definition.dims, d0.dims)) is not None:
                    # name = ratio * other**k: fold it into the existing term.
                    ratio = prefix * definition.factor / _power(p0 * d0.factor, k)
                    scale *= _power(ratio, exp)
                    kept[other] += exp * k
                    break
                if (k := _power_of(d0.dims, definition.dims)) is not None:
                    # other = ratio * name**k: the new term takes its place.
                    ratio = p0 * d0.factor / _power(prefix * definition.factor, k)
                    scale *= _power(ratio, kept[other])
                    kept = {
                        (name if n == other else n): (exp + e * k if n == other else e)
                        for n, e in kept.items()
                    }
                    break
            else:
                kept[name] = kept.get(name, _ZERO) + exp
        kept = {n: e for n, e in kept.items() if e != 0}
        dims = list(self._zero)
        dimensional = False
        for name, exp in kept.items():
            definition = self._found(name)[1]
            if definition.offset or definition.level:
                return kept, scale
            dimensional = dimensional or definition.dims != self._zero
            dims = [d + exp * u for d, u in zip(dims, definition.dims, strict=True)]
        if dimensional and all(d == 0 for d in dims):
            for name, exp in kept.items():
                prefix, definition = self._found(name)
                scale *= _power(prefix * definition.factor, exp)
            kept = {}
        return kept, scale

    @staticmethod
    def _unknown_unit(name: str, text: str) -> str:
        message = f"unknown unit {name!r}" + (f" in {text!r}" if text else "")
        if name.startswith(tuple(_MICRO_SIGNS)):
            message += f"; micro is written 'u' ({'u' + name[1:]!r})"
        return message

    def _product(self, a: NativeUnit, b: NativeUnit, sign: int) -> tuple[NativeUnit, Fraction]:
        """Unit of ``a * b`` (``sign`` 1) or ``a / b`` (-1) and the scale of the magnitude."""
        key = (a, b, sign)
        found = self._products.get(key)
        if found is None:
            raw = list(a.terms) + [(n, e * sign) for n, e in b.terms]
            found = _remember(self._products, key, self._build(raw, simplify=True))
        return found

    def _relation(self, a: NativeUnit, b: NativeUnit) -> tuple[bool | None, Fraction]:
        """:func:`_angle_clash` of ``a`` and ``b`` and the ratio of their SI factors."""
        key = (a, b)
        found = self._relations.get(key)
        if found is None:
            value = (_angle_clash(a.dims, b.dims), a.factor / b.factor)
            found = _remember(self._relations, key, value)
        return found

    def format_unit(self, unit: Any) -> str:
        """Stable textual form of a unit; ``parse_unit(format_unit(u)) == u``."""
        return str(self._unit(unit))

    # --- quantities ------------------------------------------------------------------
    def _unit(self, unit: Any) -> NativeUnit:
        return unit if isinstance(unit, NativeUnit) else self.parse_unit(unit)

    def quantity(self, magnitude: float, unit: Any) -> NativeQuantity:
        """Build a quantity."""
        return NativeQuantity(float(magnitude), self._unit(unit), self)

    def _to_si(self, q: NativeQuantity) -> float:
        return (q.magnitude + float(q.unit.offset)) * float(q.unit.factor)

    def to(self, quantity: Any, unit: Any) -> NativeQuantity:
        """Convert, raising :class:`~cosmovars.errors.UnitError` if incompatible."""
        if not isinstance(quantity, NativeQuantity):
            raise UnitError(f"not a quantity of this unit system: {quantity!r}")
        target = self._unit(unit)
        source = quantity.unit
        if source.level is not None or target.level is not None:
            return self._level_to(quantity, source, target)
        clash, ratio = self._relation(source, target)
        if clash:
            raise _AngleClashError(source, target)
        if clash is not None:
            raise UnitError(
                f"cannot convert from {_name(source)} ({self._describe(source)})"
                f" to {_name(target)} ({self._describe(target)})"
            )
        if source.is_point and target.is_difference:
            raise UnitError(f"cannot convert the temperature {source} to the difference {target}")
        if source.is_difference and target.is_point:
            raise UnitError(f"cannot convert the difference {source} to the temperature {target}")
        if not source.is_point and not target.is_point:
            if source == target:
                return quantity
            magnitude = _scale(quantity.magnitude, ratio)
            return NativeQuantity(magnitude, target, self)
        magnitude = self._to_si(quantity) / float(target.factor) - float(target.offset)
        return NativeQuantity(magnitude, target, self)

    def _level_to(
        self, quantity: NativeQuantity, source: NativeUnit, target: NativeUnit
    ) -> NativeQuantity:
        """Conversions of levels: to another level of the same reference dimension (an
        offset in log space), to the linear quantity and from it (exponential)."""
        refused = UnitError(f"cannot convert from {_name(source)} to {_name(target)}")
        a, b = source.level, target.level
        if a is not None and b is not None:
            if _angle_clash(a.dims, b.dims) is not None:
                raise refused
            logs = quantity.magnitude / float(a.k) + math.log10(a.reference / b.reference)
            return NativeQuantity(float(b.k) * logs, target, self)
        if a is not None:  # level -> linear
            if target.is_point or _angle_clash(a.dims, target.dims) is not None:
                raise refused
            linear = float(a.reference) * 10 ** (quantity.magnitude / float(a.k))
            return NativeQuantity(linear / float(target.factor), target, self)
        assert b is not None  # linear -> level
        if source.is_point or _angle_clash(source.dims, b.dims) is not None:
            raise refused
        linear = quantity.magnitude * float(source.factor)
        if not linear > 0:
            raise UnitError(f"the level of {quantity.magnitude} {_name(source)} is not defined")
        return NativeQuantity(float(b.k) * math.log10(linear / b.reference), target, self)

    def is_compatible(self, a: Any, b: Any) -> bool:
        """True if one converts to the other (same dimension, angle as in option H)."""
        return self._relation(self._unit(a), self._unit(b))[0] is None

    def is_dimensionless(self, unit: Any) -> bool:
        """True for dimensionless units, including pure angles (``rad``, ``deg``)."""
        return self._unit(unit).dims[:_ANGLE] == self._zero[:_ANGLE]

    def constant(self, name: str) -> NativeQuantity:
        """Physical constant exposed as ``const.<name>`` (REQ-EXP-013)."""
        try:
            value, unit = CONSTANTS[name]
        except KeyError:
            raise UnitError(f"unknown constant const.{name}") from None
        return self.quantity(value, unit)

    def fingerprint(self) -> str:
        """Stable hash of the registry, recorded as semantics (ADR-0016)."""
        return registry_fingerprint()

    def _describe(self, unit: NativeUnit) -> str:
        parts = [(n, e) for n, e in zip(BASE_DIMENSIONS, unit.dims, strict=True) if e]
        return _format_terms(tuple((f"[{n}]", e) for n, e in parts)) or "dimensionless"


# --- grammar -------------------------------------------------------------------------
def _tokenize(text: str) -> list[str]:
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None or match.end() == pos:
            hint = "; micro is written 'u'" if any(c in _MICRO_SIGNS for c in text) else ""
            raise UnitError(f"invalid unit {text!r} at position {pos}{hint}")
        tokens.append(next(g for g in match.groups() if g is not None))
        pos = match.end()
    return tokens


def _parse_product(tokens: list[str], pos: int) -> tuple[list[tuple[str, Fraction]], int]:
    terms, pos = _parse_power(tokens, pos)
    while pos < len(tokens) and tokens[pos] in ("*", "/"):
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
        terms, pos = [(tok, _ONE)], pos + 1
    else:
        raise UnitError(f"invalid unit: unexpected {tok!r}")
    if pos < len(tokens) and tokens[pos] == "**":
        if pos + 1 >= len(tokens) or not _NUMBER.fullmatch(tokens[pos + 1]):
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


def registry_fingerprint() -> str:
    """Stable hash of the built-in units and constants, without building a registry (every
    native unit system has the same one, ADR-0016)."""
    definitions = [" ".join(line.split()) for line in DEFINITIONS.strip().splitlines()]
    prefixes = repr(sorted((n, str(f)) for n, f in _ALL_PREFIXES.items()))
    constants = repr(sorted(CONSTANTS.items()))
    payload = "\n".join([*BASE_DIMENSIONS, *definitions, prefixes, constants])
    return "native:" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def create() -> NativeUnitSystem:
    """Create the native unit system."""
    return NativeUnitSystem()
