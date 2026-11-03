"""History, revisions and tags (ADR-0008)."""

from __future__ import annotations

import pytest

from cosmovars import ModelError, Store
from cosmovars._version import __version__
from cosmovars.semantics import Semantics

pytestmark = pytest.mark.milestone("M4")


@pytest.fixture
def history(store: Store) -> tuple[Store, list[int]]:
    revs = []
    for i in range(1, 4):
        store.set("t.a", str(i))
        assert store.head is not None
        revs.append(store.head)
    store.set("t.b", "a * 10")
    return store, revs


@pytest.mark.req("REQ-VER-001")
def test_revision_metadata(history: tuple[Store, list[int]]) -> None:
    store, _ = history
    latest = store.log()[0]
    assert latest.author
    assert latest.timestamp is not None
    assert [str(c.ref) for c in latest.changes] == ["t.b"]


@pytest.mark.req("REQ-VER-002")
def test_read_any_revision(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    assert store.at(revs[0]).value("t.a") == 1
    assert store.value("t.a") == 3


@pytest.mark.req("REQ-VER-003", "REQ-VER-007", "REQ-SEM-003")
def test_tags_freeze_values_semantics_and_version(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    tag = store.tag("v1", revision=revs[1])
    assert store.at("v1").value("t.a") == 2
    assert {str(k): v.value for k, v in tag.values.items()}["t.a"] == 2
    assert tag.semantics == Semantics()
    assert tag.package_version == __version__
    with pytest.raises(ModelError, match="exists"):
        store.tag("v1")


@pytest.mark.req("REQ-VER-004")
def test_diff_between_revisions(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    diff = store.diff(revs[0], revs[2])
    assert diff.values["t.a"] == (1, 3)


@pytest.mark.req("REQ-VER-005")
def test_grouped_writes_make_one_revision(store: Store) -> None:
    before = len(store.log())
    store.update({"t.a": "1", "t.b": "a + 1"}, message="init")
    with store.transaction("more"):
        store.set("t.c", "2")
        store.set("t.d", "c * 2")
    assert len(store.log()) == before + 2


@pytest.mark.req("REQ-VER-006")
def test_revert_adds_a_revision(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    n = len(store.log())
    store.revert(revs[2])
    assert store.value("t.a") == 2
    assert len(store.log()) == n + 1


@pytest.mark.req("REQ-VER-008", "REQ-SEM-002")
def test_old_revisions_are_reconstructed_from_checkpoints(store: Store) -> None:
    for i in range(300):
        store.set("t.a", str(i))
    first = store.log()[-1]
    assert first.semantics == Semantics()
    assert store.at(first.id).value("t.a") == 0
    assert store.backend.read(first.id).head == first.id
