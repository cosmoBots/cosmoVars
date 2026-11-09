"""Performance budgets of docs/tradeoffs.md. Run with ``uv run pytest -m perf``."""

from __future__ import annotations

import time

import pytest

from cosmovars import Store

pytestmark = [pytest.mark.perf, pytest.mark.timing, pytest.mark.milestone("M1")]

N = 200


def synthetic_store() -> Store:
    """200 parameters in chains with units and functions."""
    s = Store()
    s.create_table("t")
    s.set("t.p0", "1[mm]", unit="mm")
    for i in range(1, N):
        s.set(f"t.p{i}", f"p{i - 1} * 1.001 + sqrt({i}) * 1[mm]", unit="mm")
    return s


@pytest.mark.req("REQ-NFR-006")
def test_full_evaluation_under_50ms() -> None:
    store = synthetic_store()
    start = time.perf_counter()
    store.set("t.p0", "2[mm]")  # invalidates the whole chain
    store.snapshot()
    assert time.perf_counter() - start < 0.050


@pytest.mark.req("REQ-NFR-007")
def test_incremental_change_under_5ms() -> None:
    store = synthetic_store()
    store.snapshot()
    start = time.perf_counter()
    store.set(f"t.p{N - 1}", "3[mm]")
    store.snapshot()
    assert time.perf_counter() - start < 0.005


@pytest.mark.req("REQ-NFR-008")
def test_reads_are_constant_time() -> None:
    store = synthetic_store()
    snap = store.snapshot()
    start = time.perf_counter()
    for _ in range(10_000):
        snap["t.p199"]
    assert (time.perf_counter() - start) / 10_000 < 20e-6
