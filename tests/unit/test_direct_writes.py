"""Direct writes without a session, one revision each or grouped (ADR-0007, ADR-0008)."""

from __future__ import annotations

import pytest

from cosmovars import Store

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
