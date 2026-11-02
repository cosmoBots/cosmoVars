"""Evaluation engine and snapshots (ADR-0005, ADR-0006)."""

from __future__ import annotations

import pytest

from cosmovars import Store

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-DEP-004")
def test_only_dependents_are_reevaluated(store: Store) -> None:
    store.set("t.a", "1")
    store.set("t.b", "a + 1")
    store.set("t.c", "10")
    before = store.snapshot()
    store.set("t.a", "2")
    after = store.snapshot()
    assert after["t.b"].value == 3
    assert after["t.c"] is before["t.c"]  # untouched values are reused, not recomputed


@pytest.mark.req("REQ-NFR-008")
def test_reads_do_not_evaluate(store: Store) -> None:
    store.set("t.a", "1")
    assert store.snapshot() is store.snapshot()


def test_snapshot_is_immutable(store: Store) -> None:
    store.set("t.a", "1")
    snap = store.snapshot()
    with pytest.raises(TypeError):
        snap["t.a"] = snap["t.a"]  # type: ignore[index]
    store.set("t.a", "2")
    assert snap["t.a"].value == 1


@pytest.mark.req("REQ-STO-001")
def test_stores_are_independent() -> None:
    one, two = Store(), Store()
    one.create_table("t")
    two.create_table("u")
    one.set("t.a", "1")
    two.set("u.b", "t.a + 1")
    assert two.snapshot()["u.b"].error is not None
