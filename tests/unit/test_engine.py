"""Evaluation engine and snapshots (ADR-0005, ADR-0006)."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from cosmovars import (
    CycleError,
    ErrorCode,
    ErrorInfo,
    EvaluationError,
    ParamType,
    Ref,
    ResolvedValue,
    Snapshot,
    Status,
    Store,
    UnitError,
    UnresolvedReferenceError,
    UpstreamError,
)
from tests.support import error_code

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
def test_errors_are_stored_as_data(store: Store) -> None:
    """A stored error is an immutable value: equal across evaluations, shared safely,
    and raised as a new exception each time (ADR-0005)."""
    store.set("t.a", "1 / 0")
    store.set("t.b", "a + 1")
    first = store.snapshot()["t.b"]
    store.set("t.other", "1")
    store.set("t.b", "a + 1", description="touched")  # evaluated again
    assert store.snapshot()["t.b"] == first
    assert first.error is not None
    assert first.error == ErrorInfo(ErrorCode.UPSTREAM, first.error.message, ref="t.a")
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.error.message = "changed"  # type: ignore[misc]

    raised = []
    for _ in range(2):
        with pytest.raises(UpstreamError) as caught:
            store.value("t.b")
        raised.append(caught.value)
    assert raised[0] is not raised[1]
    assert raised[0].cause == "t.a"
    assert str(raised[0]) == str(first.error)


@pytest.mark.req("REQ-DEP-006")
@pytest.mark.parametrize(
    ("expression", "kwargs", "kind"),
    [
        ("1[m] + 1", {}, UnitError),
        ("missing + 1", {}, UnresolvedReferenceError),
        ("p", {}, CycleError),
        ("1 / 0", {}, EvaluationError),
        ("1", {"max": "missing"}, UnresolvedReferenceError),
    ],
)
def test_value_raises_the_exception_of_the_stored_error(
    store: Store, expression: str, kwargs: dict[str, Any], kind: type[Exception]
) -> None:
    store.strict = False  # a cycle is refused by default
    store.set("t.p", expression, **kwargs)
    error = store.snapshot()["t.p"].error
    assert error is not None
    with pytest.raises(kind) as caught:
        store.value("t.p")
    assert type(caught.value) is kind
    assert str(caught.value) == error.message
    if error.field is None:  # the data survives the round trip
        assert ErrorInfo.of(caught.value) == error


@pytest.mark.req("REQ-PAR-008")
def test_integer_parameters_tolerate_conversion_noise(store: Store) -> None:
    store.set("t.n", "0.1[m] * 3", unit="mm", type=ParamType.INT)  # 300.00000000000006
    assert store.value("t.n") == 300
    assert isinstance(store.value("t.n"), int)
    for k in range(1, 2000, 7):
        store.set("t.n", f"{k / 1000}[m]", unit="mm", type=ParamType.INT)
        assert store.value("t.n") == k
    store.set("t.n", "300.001[mm]", unit="mm", type=ParamType.INT)
    assert error_code(store.snapshot()["t.n"]) is ErrorCode.EVALUATION


@pytest.mark.req("REQ-PAR-007")
def test_results_that_are_not_finite_are_errors(store: Store) -> None:
    """``inf`` and ``nan`` are not values, and JSON cannot store them."""
    store.set("t.big", "1e308 * 10")
    store.set("t.nan", "1e308 * 10 - 1e308 * 10")
    store.set("t.whole", "1e308 * 10", type=ParamType.INT)
    for ref in ("t.big", "t.nan", "t.whole"):
        resolved = store.snapshot()[ref]
        assert error_code(resolved) is ErrorCode.EVALUATION
        assert "not finite" in str(resolved.error)
        assert resolved.value is None
    store.set("t.fine", "1e308")
    assert store.value("t.fine") == 1e308


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-PAR-007")
def test_a_value_in_error_keeps_its_declared_unit() -> None:
    store = Store(strict=False)  # allows the cycle
    store.create_table("t")
    store.set("t.bad", "1[mm] / 0", unit="mm")
    store.set("t.a", "b", unit="m")
    store.set("t.b", "a", unit="m")
    store.set("t.plain", "1 / 0")
    snapshot = store.snapshot()
    assert (snapshot["t.bad"].status, snapshot["t.bad"].unit) == (Status.ERROR, "mm")
    assert snapshot["t.a"].unit == "m"  # a cycle too
    assert snapshot["t.plain"].unit is None
    with pytest.raises(EvaluationError):
        store.unit("t.bad")  # the accessor still raises
