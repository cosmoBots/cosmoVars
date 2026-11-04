"""Spike bench: semantics probes, timings and sizes for both backends.

uv run python -m spikes.units.bench
"""

from __future__ import annotations

import math
import subprocess
import sys
import timeit
from pathlib import Path
from typing import Any

from cosmovars.errors import UnitError

PROBES = [
    ("1 m + 1 mm", lambda u: u.quantity(1, "m") + u.quantity(1, "mm")),
    ("2 m * 3 mm", lambda u: u.quantity(2, "m") * u.quantity(3, "mm")),
    ("(1 mm / 1 m) -> ''", lambda u: u.to(u.quantity(1, "mm") / u.quantity(1, "m"), "")),
    ("1 N*m == 1 J", lambda u: u.quantity(1, "N*m") == u.quantity(1, "J")),
    ("20 degC -> K", lambda u: u.to(u.quantity(20, "degC"), "K")),
    ("300 K -> degC", lambda u: u.to(u.quantity(300, "K"), "degC")),
    ("212 degF -> degC", lambda u: u.to(u.quantity(212, "degF"), "degC")),
    ("20 degC + 10 degC", lambda u: u.quantity(20, "degC") + u.quantity(10, "degC")),
    ("20 degC - 10 degC", lambda u: u.quantity(20, "degC") - u.quantity(10, "degC")),
    ("20 degC * 2", lambda u: u.quantity(20, "degC") * 2),
    ("20 degC < 300 K", lambda u: u.quantity(20, "degC") < u.quantity(300, "K")),
    ("90 deg + 1", lambda u: u.quantity(90, "deg") + 1),
    ("1 m + 1", lambda u: u.quantity(1, "m") + 1),
    ("1 m ** 0.5", lambda u: u.quantity(1, "m") ** 0.5),
    ("1000 rpm -> Hz", lambda u: u.to(u.quantity(1000, "rpm"), "Hz")),
    ("1 m -> s", lambda u: u.to(u.quantity(1, "m"), "s")),
    ("unit 'mmm'", lambda u: u.parse_unit("mmm")),
    ("unit 'm^2'", lambda u: u.parse_unit("m^2")),
    ("unit 'um' / 'µm'", lambda u: (u.format_unit("um"), u.format_unit("µm"))),
    ("unit 'kg/(m*s**2)'", lambda u: u.format_unit("kg/(m*s**2)")),
    ("unit 'degC/min'", lambda u: u.format_unit("degC/min")),
    ("unit '' / '1/s'", lambda u: (u.format_unit(""), u.format_unit("1/s"))),
    ("const g0", lambda u: u.constant("g0")),
    ("redefine furlong", lambda u: (u.define("furlong = 201.168 m"), u.define("furlong = 2 m"))),
]


def probe(u: Any) -> None:
    print(f"\n## {u.name}")
    for label, fn in PROBES:
        try:
            out: Any = fn(u)
        except UnitError as exc:
            out = f"UnitError: {exc}"
        except Exception as exc:
            out = f"{type(exc).__name__}: {exc}"
        print(f"- {label:22} -> {out}")


def chain(u: Any, n: int = 200) -> float:
    """Evaluation shape of tests/performance: p_i = p_{i-1} * 1.001 + sqrt(i) * 1[mm]."""
    p = u.quantity(1, "mm")
    for i in range(1, n):
        p = p * 1.001 + u.quantity(math.sqrt(i), "mm")
    return u.to(p, "mm").magnitude


def timings(u: Any) -> None:
    runs = 20
    total = timeit.timeit(lambda: chain(u), number=runs) / runs
    parse = timeit.timeit(lambda: u.quantity(1, "kg*m/s**2"), number=2000) / 2000
    conv = timeit.timeit(lambda: u.to(u.quantity(1, "km"), "mm"), number=2000) / 2000
    print(f"- chain 200 params: {total * 1e3:.2f} ms ({total / 200 * 1e6:.1f} µs/param)")
    print(f"- quantity(1, 'kg*m/s**2'): {parse * 1e6:.1f} µs")
    print(f"- to(1 km, 'mm'): {conv * 1e6:.1f} µs")


STARTUP = """
import time; t0 = time.perf_counter()
import {module} as m; t1 = time.perf_counter()
u = m.create(); t2 = time.perf_counter()
print(f"import {{(t1 - t0) * 1e3:.0f}} ms, create {{(t2 - t1) * 1e3:.0f}} ms")
"""


def startup(module: str) -> str:
    code = STARTUP.format(module=module)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def main() -> None:
    from spikes.units import native, pint_backend

    # pint formats units as `°C`/`Δ°C`/`μm`. On Windows, redirected stdout (pipe or file, e.g.
    # Git Bash or CI) uses the ANSI code page (cp1252), which can't encode them.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    systems = [native.create(), native.create(angles_as_dimension=True), pint_backend.create()]
    systems[1].name = "native (angles_as_dimension)"
    for u in systems:
        probe(u)
    for u in (systems[0], systems[2]):
        print(f"\n## timings {u.name}")
        timings(u)
    print("\n## startup (fresh process, best of 3)")
    for module in ("spikes.units.native", "spikes.units.pint_backend"):
        print(f"- {module}: " + min((startup(module) for _ in range(3)), key=len))
    lines = len(Path(native.__file__).read_text(encoding="utf-8").splitlines())
    print(f"\nnative.py: {lines} lines")


if __name__ == "__main__":
    main()
