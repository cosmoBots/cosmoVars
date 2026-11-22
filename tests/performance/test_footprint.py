"""Footprint of ``import cosmovars`` and of a typical use (docs/tradeoffs.md): fresh
interpreter, no extras.

Run with ``uv run pytest -m perf``. A cold import is dominated by the stdlib modules it
pulls in, whose cost depends a lot on the machine (``import dataclasses`` alone: ~160 ms
on a slow Windows box, ~37 ms on Linux). So the budgets are:

- cosmovars' own code, with its stdlib dependencies already loaded: everywhere;
- how many stdlib modules it pulls in: everywhere (a new heavy import shows up here);
- how many a typical use pulls in (open a store of each backend, evaluate, search):
  everywhere, so a lazy import cannot hide its cost;
- the cold import: only on Linux, the reference platform
  (``docker compose run --build --rm perf pytest -m perf``).

The time budgets are marked ``timing``: CI runs only the module counts.
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

from tests.performance.measure import import_footprint, use_footprint

pytestmark = [pytest.mark.perf, pytest.mark.milestone("M0")]

OWN_IMPORT_S = 0.100
COLD_IMPORT_LINUX_S = 0.100
MAX_STDLIB_MODULES = 40
MAX_USE_STDLIB_MODULES = 55


@pytest.fixture(scope="module")
def footprint() -> dict[str, Any]:
    return import_footprint(repeats=5)


@pytest.mark.timing
def test_own_import_cost(footprint: dict[str, Any]) -> None:
    assert footprint["own_time_s"] < OWN_IMPORT_S


def test_stdlib_modules_pulled_in(footprint: dict[str, Any]) -> None:
    stdlib = [m for m in footprint["modules"] if not m.startswith("cosmovars")]
    assert len(stdlib) <= MAX_STDLIB_MODULES, stdlib


@pytest.mark.timing
@pytest.mark.skipif(sys.platform != "linux", reason="cold import is budgeted on Linux only")
def test_cold_import_on_linux(footprint: dict[str, Any]) -> None:
    assert footprint["time_s"] < COLD_IMPORT_LINUX_S


@pytest.mark.milestone("M2")
def test_stdlib_modules_pulled_in_by_typical_use() -> None:
    footprint = use_footprint()
    assert footprint["stdlib_modules"] <= MAX_USE_STDLIB_MODULES, footprint["modules"]
