"""Store-wide dependency graph (ADR-0005)."""

from __future__ import annotations

import warnings

import pytest

from cosmovars import (
    ErrorCode,
    Ref,
    Status,
    Store,
    StrictCommitError,
)
from cosmovars.graph import DependencyGraph
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")

A, B, C, D = (Ref(None, "t", n) for n in "abcd")
X = Ref(None, "u", "x")


def graph(edges: dict[Ref, set[Ref]]) -> DependencyGraph:
    g = DependencyGraph()
    for ref, deps in edges.items():
        g.set_dependencies(ref, deps)
    return g


@pytest.mark.req("REQ-DEP-001")
def test_self_reference_is_a_cycle() -> None:
    assert [list(c) for c in graph({A: {A}}).cycles()] == [[A]]


@pytest.mark.req("REQ-DEP-001")
def test_cycle_across_tables_reports_full_path() -> None:
    (cycle,) = graph({A: {B}, B: {X}, X: {A}, C: {A}}).cycles()
    assert set(cycle) == {A, B, X}
    assert C not in cycle


@pytest.mark.req("REQ-DEP-003")
def test_topological_order() -> None:
    order = graph({C: {A, B}, B: {A}, A: set()}).topological_order()
    assert order.index(A) < order.index(B) < order.index(C)


@pytest.mark.req("REQ-DEP-003")
@pytest.mark.milestone("M2")
@pytest.mark.parametrize("given", ["all", "dependents first"])
def test_plan_orders_dependencies_first_and_leaves_cycles_out(given: str) -> None:
    """Order and cycles from one pass; a dependent of a cycle is still evaluated."""
    y = Ref(None, "u", "y")
    g = graph({A: set(), B: {A}, C: {A, B}, X: {y}, y: {X}, D: {C, X}})
    order, cycles = g.plan(None if given == "all" else [D, C, B, A, X, y])
    assert order.index(A) < order.index(B) < order.index(C) < order.index(D)
    assert not {X, y} & set(order)
    assert [set(c) for c in cycles] == [{X, y}]


@pytest.mark.req("REQ-DEP-008")
def test_dependencies_and_dependents() -> None:
    g = graph({B: {A}, C: {B}, D: {A}})
    assert g.dependencies(C) == {B}
    assert g.dependents(A) == {B, D}
    assert g.dependents(A, transitive=True) == {B, C, D}
    g.remove(B)
    assert g.dependents(A, transitive=True) == {D}


@pytest.mark.req("REQ-DEP-002")
def test_cycle_does_not_block_the_rest() -> None:
    store = Store(strict=False)  # cycles are rejected by default (REQ-DEP-012)
    store.create_table("t")
    store.set("t.a", "b + 1")
    store.set("t.b", "a + 1")
    store.set("t.c", "2")
    snap = store.snapshot()
    for name in ("t.a", "t.b"):
        assert snap[name].status is Status.ERROR
        assert error_code(snap[name]) is ErrorCode.CYCLE
    assert snap["t.c"].value == 2


@pytest.mark.req("REQ-DEP-012")
def test_direct_write_creating_a_cycle_is_rejected(store: Store) -> None:
    store.set("t.a", "b + 1")  # b does not exist yet: accepted
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # ... and without any warning
        store.set("t.c", "missing * 2")
    with pytest.raises(StrictCommitError):
        store.set("t.b", "a + 1")
    assert error_code(store.snapshot()["t.a"]) is ErrorCode.UNRESOLVED_REFERENCE


@pytest.mark.req("REQ-DEP-012")
def test_strict_true_store_rejects_any_new_error() -> None:
    store = Store(strict=True)
    store.create_table("t")
    with pytest.raises(StrictCommitError):
        store.set("t.a", "1 / 0")


@pytest.mark.req("REQ-DEP-006")
def test_errors_propagate_with_cause(store: Store) -> None:
    store.set("t.a", "1 / 0")
    store.set("t.b", "a + 1")
    error = store.snapshot()["t.b"].error
    assert error is not None
    assert error.code is ErrorCode.UPSTREAM
    assert error.ref == "t.a"


@pytest.mark.req("REQ-DEP-007")
def test_unresolved_reference_is_an_error_of_the_referrer(store: Store) -> None:
    store.set("t.a", "missing + 1")
    error = store.snapshot()["t.a"].error
    assert error is not None
    assert error.code is ErrorCode.UNRESOLVED_REFERENCE


@pytest.mark.req("REQ-DEP-008")
def test_store_exposes_the_graph(store: Store) -> None:
    store.set("t.a", "1")
    store.set("t.b", "a * 2")
    assert store.snapshot()["t.b"].depends_on == {Ref(None, "t", "a")}
