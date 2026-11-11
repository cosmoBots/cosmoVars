"""Evaluation engine and snapshots (ADR-0005, ADR-0006)."""

from __future__ import annotations

from typing import Any

import pytest

from cosmovars import EvaluationError, ParamType, Ref, ResolvedValue, Snapshot, Store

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


@pytest.mark.req("REQ-CON-001")
def test_lookup_survives_a_concurrent_flatten(store: Store) -> None:
    """A reader in the middle of a lookup while another flattens the same snapshot.

    The switch between threads is forced at the worst point: after the reader took the
    layer and before it looks into it.
    """
    store.set("t.a", "1")
    base = store.snapshot()
    key = Ref.parse("t.a")
    layers: list[Snapshot] = []

    class Switching(dict[Ref, ResolvedValue]):
        def get(self, ref: Ref, default: Any = None) -> Any:
            len(layers[0])  # the other reader: flattens the layer
            return super().get(ref, default)

    layers.append(Snapshot._layer(base, Switching(), frozenset(), frozenset()))
    assert layers[0].by_ref()[key].value == 1
    assert layers[0]["t.a"].value == 1
    assert len(layers[0]) == 1


@pytest.mark.req("REQ-DEP-006")
def test_stored_errors_keep_no_traceback(store: Store) -> None:
    """A traceback would keep the evaluation and the previous snapshot alive."""
    store.set("t.a", "1 / 0")
    store.set("t.b", "a + nope", max="nope")
    for ref in ("t.a", "t.b"):
        error: BaseException | None = store.snapshot()[ref].error
        assert error is not None
        while error is not None:
            assert error.__traceback__ is None
            error = error.__cause__ or error.__context__

    def frames() -> int:
        try:
            store.value("t.a")
        except EvaluationError as raised:
            count, tb = 0, raised.__traceback__
            while tb is not None:
                count, tb = count + 1, tb.tb_next
            return count
        raise AssertionError("t.a is in error")

    assert frames() == frames()  # raising it again does not grow the traceback


@pytest.mark.req("REQ-PAR-008")
def test_integer_parameters_tolerate_conversion_noise(store: Store) -> None:
    store.set("t.n", "0.1[m] * 3", unit="mm", type=ParamType.INT)  # 300.00000000000006
    assert store.value("t.n") == 300
    assert isinstance(store.value("t.n"), int)
    for k in range(1, 2000, 7):
        store.set("t.n", f"{k / 1000}[m]", unit="mm", type=ParamType.INT)
        assert store.value("t.n") == k
    store.set("t.n", "300.001[mm]", unit="mm", type=ParamType.INT)
    assert isinstance(store.snapshot()["t.n"].error, EvaluationError)


@pytest.mark.req("REQ-PAR-007")
def test_results_that_are_not_finite_are_errors(store: Store) -> None:
    """``inf`` and ``nan`` are not values, and JSON cannot store them."""
    store.set("t.big", "1e308 * 10")
    store.set("t.nan", "1e308 * 10 - 1e308 * 10")
    store.set("t.whole", "1e308 * 10", type=ParamType.INT)
    for ref in ("t.big", "t.nan", "t.whole"):
        resolved = store.snapshot()[ref]
        assert isinstance(resolved.error, EvaluationError)
        assert "not finite" in str(resolved.error)
        assert resolved.value is None
    store.set("t.fine", "1e308")
    assert store.value("t.fine") == 1e308
