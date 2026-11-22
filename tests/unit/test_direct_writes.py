"""Direct writes without a session, one revision each or grouped (ADR-0007, ADR-0008)."""

from __future__ import annotations

import warnings

import pytest

from cosmovars import ModelError, ReferenceRetargetedWarning, Store
from tests.support import published

pytestmark = pytest.mark.milestone("M1")


@pytest.fixture
def base(store: Store) -> Store:
    store.set("t.a", "1")
    return store


@pytest.mark.req("REQ-OVL-007")
def test_direct_writes_are_implicit_commits(base: Store) -> None:
    head = base.head
    assert head is not None
    base.set("t.c", "6")
    assert base.head == head + 1


@pytest.mark.req("REQ-VER-005")
def test_grouped_writes_make_one_revision(base: Store) -> None:
    head = base.head
    assert head is not None
    assert base.update({"t.a": "2", "t.b": "a + 1"}, message="init") == head + 1
    with base.transaction("more"):
        base.set("t.c", "2")
        base.set("t.d", "c * 2")
    assert base.head == head + 2
    assert base.value("t.d") == 4


@pytest.mark.req("REQ-VER-005")
def test_a_failed_transaction_publishes_nothing(base: Store) -> None:
    before = published(base)

    def aborted() -> None:
        with base.transaction():
            base.set("t.a", "2")
            base.delete_table("t")
            raise RuntimeError("abort")

    with pytest.raises(RuntimeError):
        aborted()
    assert published(base) == before
    base.set("t.b", "a + 1")  # the working state was restored too
    assert base.value("t.b") == 2


@pytest.mark.req("REQ-OVL-007")
def test_every_kind_of_write_reaches_the_published_definitions(base: Store) -> None:
    base.set("t.b", "a * 2")
    base.rename("t.a", "c")
    assert base.parameter("t.b").expression == "c * 2"
    with pytest.raises(ModelError):
        base.parameter("t.a")
    base.lock("t.c")
    assert base.parameter("t.c").locked
    base.unlock("t.c")
    base.rename_table("t", "u")
    assert base.tables() == ["u"]
    assert base.parameter("u.b").expression == "c * 2"
    base.delete("u.b")
    with pytest.raises(ModelError):
        base.parameter("u.b")
    for i in range(100):  # across several flattens of the layers
        base.set("u.c", str(i))
        assert base.parameter("u.c").expression == str(i)
    base.delete_table("u")
    assert base.tables() == []
    with pytest.raises(ModelError):
        base.parameter("u.c")


@pytest.mark.req("REQ-TAB-007")
def test_retarget_warning_points_at_the_caller() -> None:
    store = Store()
    store.create_table("mat")
    store.create_table("ns.t")
    store.set("ns.t.a", "mat.rho")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        store.create_table("ns.mat")
    (warning,) = caught
    assert warning.category is ReferenceRetargetedWarning
    assert warning.filename == __file__
