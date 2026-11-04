"""Measure third-party import times inside pyodide (see run.sh)."""

from __future__ import annotations

import importlib
import time

for name in ("numpy", "astropy.units", "pint"):
    start = time.perf_counter()
    importlib.import_module(name)
    print(f"import {name}: {(time.perf_counter() - start) * 1e3:.0f} ms")

import pint  # noqa: E402

start = time.perf_counter()
pint.UnitRegistry()
print(f"pint.UnitRegistry(): {(time.perf_counter() - start) * 1e3:.0f} ms")
