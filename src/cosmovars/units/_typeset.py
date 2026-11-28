"""Units as they are printed: ``kg/m³``, ``N·m``, ``µm``, ``Ω``, ``°C``.

Reads the canonical text of a unit (``num*num/den/den**2``, the serialised terms of
the engine) and writes it with superscript exponents, ``·`` between factors, ``µ`` for
the micro prefix and symbols for the units whose name is not their symbol. A unit that
does not read as that grammar, or has an exponent that is not an integer, stays as
written.
"""
# Design: ADR-0022, REQ-EXP-012.

from __future__ import annotations

import html
import re
from collections.abc import Callable

#: Units whose name is not their symbol.
SYMBOLS: dict[str, str] = {
    "ohm": "Ω",
    "deg": "°",
    "arcmin": "′",
    "arcsec": "″",
    "degC": "°C",
    "degF": "°F",
    "delta_degC": "Δ°C",
    "delta_degF": "Δ°F",
    "percent": "%",
    "angstrom": "Å",
    "inch": "in",
    "dBuV": "dBµV",
}
#: SI prefixes that may precede a unit of ``SYMBOLS`` (``kohm``, ``mdeg``).
_PREFIXES = (
    "Q", "R", "Y", "Z", "E", "P", "T", "G", "M", "k", "h", "da", "d", "c", "m", "u", "n",
    "p", "f", "a", "z", "y", "r", "q",
)  # fmt: skip
#: An exponent in HTML; ``line-height:0`` keeps it from making the row taller.
SUP = '<sup style="line-height:0">'
_SUPERSCRIPTS = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
_FACTOR = re.compile(r"([A-Za-z_]\w*)(?:\*\*(-?\d+))?")

#: A factor: its symbol and its integer exponent.
type _Factor = tuple[str, int]


def to_text(unit: str) -> str:
    """``unit`` with Unicode superscripts: ``kg/m³``, ``W/(m²·K)``."""
    parsed = _parse(unit)
    if parsed is None:
        return unit
    return _compose(*parsed, lambda e: str(e).translate(_SUPERSCRIPTS), str)


def to_html(unit: str) -> str:
    """``unit`` as HTML with the exponents in ``<sup>``; text is escaped."""
    parsed = _parse(unit)
    if parsed is None:
        return html.escape(unit)
    return _compose(
        *parsed,
        lambda e: SUP + str(e).replace("-", "−") + "</sup>",
        html.escape,
    )


def _parse(unit: str) -> tuple[list[_Factor], list[_Factor]] | None:
    """Numerator and denominators of ``unit``, or ``None`` if it is not canonical."""
    if not unit:
        return None
    numerator, *denominators = unit.split("/")
    num = [] if numerator == "1" and denominators else _factors(numerator)
    den = [_factors(part) for part in denominators]
    if num is None:
        return None
    single = [part[0] for part in den if part is not None and len(part) == 1]
    if len(single) != len(den):
        return None
    return num, single


def _factors(text: str) -> list[_Factor] | None:
    """``a*b**2`` as factors, or ``None`` if it is not that grammar."""
    factors: list[_Factor] = []
    pos = 0
    while pos < len(text):
        if factors:
            if text[pos] != "*":
                return None
            pos += 1
        match = _FACTOR.match(text, pos)
        if match is None:
            return None
        factors.append((_symbol(match[1]), int(match[2] or 1)))
        pos = match.end()
    return factors or None


def _symbol(name: str) -> str:
    if name in SYMBOLS:
        return SYMBOLS[name]
    for prefix in _PREFIXES:
        base = name.removeprefix(prefix)
        if base != name and base in SYMBOLS:
            return ("µ" if prefix == "u" else prefix) + SYMBOLS[base]
    if name.startswith("u") and len(name) > 1:
        return "µ" + name[1:]
    return name


def _compose(
    num: list[_Factor],
    den: list[_Factor],
    power: Callable[[int], str],
    escape: Callable[[str], str],
) -> str:
    def product(factors: list[_Factor]) -> str:
        return "·".join(escape(s) + ("" if e == 1 else power(e)) for s, e in factors)

    top = product(num) or "1"
    if not den:
        return top
    bottom = product(den)
    return f"{top}/({bottom})" if len(den) > 1 else f"{top}/{bottom}"
