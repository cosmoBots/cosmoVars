"""Budgets on a dense store: many tables, cross references, a hub and tolerance fields.

Run with ``uv run pytest -m perf``. Workload ``dense-design`` (21 tables, 3020 parameters,
~6800 references, more than half across tables) sits at the design limits of
docs/tradeoffs.md. Budgets are per parameter or per affected parameter, so they extend
REQ-NFR-006/007/008 to the whole store instead of adding new absolute figures. The
detailed figures (and their evolution) come from ``python -m tests.performance.report``.
Time budgets are marked ``timing`` (not run in CI); the memory ones are deterministic.
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from cosmovars import Store
from tests.performance.measure import kept_snapshot_bytes, traced
from tests.performance.workloads import WORKLOADS, Workload

pytestmark = [pytest.mark.perf, pytest.mark.milestone("M1")]

#: Building (one write per parameter) and evaluating. REQ-NFR-006 scaled would be 0.25 ms
#: per parameter, but every operation of this store converts units: 1 ms (2026-11-09).
BUILD_PER_PARAM_S = 1e-3
#: Incremental change: fixed cost (REQ-NFR-007) + REQ-NFR-006 rate per affected parameter.
CHANGE_BASE_S = 5e-3
CHANGE_PER_AFFECTED_S = 0.25e-3
#: REQ-NFR-008.
READ_S = 20e-6
#: Memory budgets (docs/tradeoffs.md).
RETAINED_BYTES_PER_PARAM = 8 * 1024
#: Memory each kept snapshot adds, amortised and divided by the store size. A full copy
#: of the values costs ~100 B per parameter, so this catches snapshots that stop sharing.
SNAPSHOT_BYTES_PER_PARAM = 64


@pytest.fixture(scope="module")
def workload() -> Workload:
    w: Workload = WORKLOADS["dense-design"]()
    return w


def built(w: Workload) -> Store:
    s = Store()
    w.build(s)
    s.snapshot()
    return s


def best_of(n: int, fn: Any) -> float:
    best = float("inf")
    for _ in range(n):
        start = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - start)
    return best


@pytest.mark.timing
@pytest.mark.req("REQ-NFR-006")
def test_build_and_evaluate_scales_linearly(workload: Workload) -> None:
    elapsed = best_of(2, lambda: built(workload))
    assert elapsed < BUILD_PER_PARAM_S * len(workload.params)


@pytest.mark.timing
@pytest.mark.req("REQ-NFR-007")
def test_leaf_change_does_not_depend_on_store_size(workload: Workload) -> None:
    store = built(workload)
    values = iter(range(10**6))

    def change() -> None:
        store.set(workload.leaf.ref, f"{next(values)}[mm]")
        store.snapshot()

    assert best_of(5, change) < CHANGE_BASE_S


@pytest.mark.timing
@pytest.mark.req("REQ-NFR-007")
def test_hub_change_scales_with_affected_parameters(workload: Workload) -> None:
    store = built(workload)
    affected = len(workload.downstream(workload.hub.ref)) + 1
    values = iter(range(10**6))

    def change() -> None:
        store.set(workload.hub.ref, f"{100 + next(values)}[mm]")
        store.snapshot()

    assert best_of(3, change) < CHANGE_BASE_S + CHANGE_PER_AFFECTED_S * affected


@pytest.mark.timing
@pytest.mark.req("REQ-NFR-008")
def test_reads_stay_constant_time_in_a_large_store(workload: Workload) -> None:
    snap = built(workload).snapshot()
    refs = [p.ref for p in workload.params]
    keys = [refs[(i * 7919) % len(refs)] for i in range(10_000)]

    def reads() -> None:
        for k in keys:
            snap[k]

    assert best_of(3, reads) / len(keys) < READ_S


def test_retained_memory_per_parameter(workload: Workload) -> None:
    with traced() as alloc:
        store = built(workload)
    assert store is not None
    assert alloc.retained / len(workload.params) < RETAINED_BYTES_PER_PARAM


def test_snapshots_after_small_changes_are_cheap(workload: Workload) -> None:
    """Memory kept per snapshot, amortised over several flattens (see ``kept_snapshots``)."""
    per_snapshot = kept_snapshot_bytes(built(workload), workload.leaf.ref)
    assert per_snapshot / len(workload.params) < SNAPSHOT_BYTES_PER_PARAM


#: A session may cost its opening (a copy of the definitions and the graph) on top of the
#: same writes in a transaction, but no more than this factor of them (ADR-0007).
SESSION_OVER_TRANSACTION = 1.5


@pytest.mark.timing
@pytest.mark.milestone("M3", step=5)
@pytest.mark.req("REQ-CON-004")
def test_many_writes_in_a_session_cost_like_a_transaction(workload: Workload) -> None:
    store = built(workload)
    sources = [p for p in workload.sources if p.unit == "mm"][:100]
    values = iter(range(10**6))

    def in_transaction() -> None:
        with store.transaction():
            for p in sources:
                store.set(p.ref, f"{next(values)}[mm]")
        store.snapshot()

    def in_session() -> None:
        with store.session() as s:
            for p in sources:
                s.set(p.ref, f"{next(values)}[mm]")
            s.snapshot()
            s.commit()

    transaction = best_of(3, in_transaction)
    assert best_of(3, in_session) < SESSION_OVER_TRANSACTION * transaction + CHANGE_BASE_S
