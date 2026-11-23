"""History, revisions and tags (ADR-0008)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from cosmovars import (
    ConflictError,
    LockedParameterError,
    ModelError,
    RevisionView,
    Store,
)
from cosmovars._version import __version__
from cosmovars.backends import sqlite as sqlite_backend
from cosmovars.backends.base import OperationKind
from cosmovars.backends.sqlite import SQLiteBackend
from cosmovars.semantics import Semantics
from cosmovars.units import get_unit_system

pytestmark = pytest.mark.milestone("M4")
step1 = pytest.mark.milestone("M4", step=1)


@pytest.fixture
def history(store: Store) -> tuple[Store, list[int]]:
    revs = []
    for i in range(1, 4):
        store.set("t.a", str(i))
        assert store.head is not None
        revs.append(store.head)
    store.set("t.b", "a * 10")
    return store, revs


@pytest.fixture(params=["memory", "sqlite"])
def any_store(request: pytest.FixtureRequest, tmp_path: Path) -> Store:
    """A store with history, on each backend that keeps one."""
    store = Store() if request.param == "memory" else Store.open(tmp_path / "s.sqlite3")
    store.create_table("t")
    return store


# --- log -----------------------------------------------------------------------------------
@step1
@pytest.mark.req("REQ-VER-001")
def test_revision_metadata(history: tuple[Store, list[int]]) -> None:
    store, _ = history
    latest = store.log()[0]
    assert latest.timestamp is not None
    assert [str(c.key) for c in latest.changes] == ["t.b"]
    with store.session() as s:
        s.set("t.a", "7")
        s.commit("seven", author="ana")
    committed = store.log()[0]
    assert (committed.author, committed.message) == ("ana", "seven")


@step1
@pytest.mark.req("REQ-VER-001")
def test_log_is_newest_first_and_can_be_limited(any_store: Store) -> None:
    for i in range(5):
        any_store.set("t.a", str(i))
    ids = [r.id for r in any_store.log()]
    assert ids == sorted(ids, reverse=True)
    assert ids[0] == any_store.head
    assert [r.id for r in any_store.log(limit=2)] == ids[:2]
    assert any_store.log()[0].parent == ids[1]


@step1
@pytest.mark.req("REQ-VER-001")
def test_sqlite_log_survives_reopening(tmp_path: Path) -> None:
    store = Store.open(tmp_path / "s.sqlite3")
    store.create_table("t")
    store.set("t.a", "1", unit="mm")
    store.set_default_units(["mm"])
    again = Store.open(tmp_path / "s.sqlite3")
    assert [r.id for r in again.log()] == [r.id for r in store.log()]
    assert again.log()[0].changes == store.log()[0].changes


@step1
@pytest.mark.req("REQ-VER-002")
def test_jsonfile_history_is_in_git(tmp_path: Path) -> None:
    store = Store.open(tmp_path / "s.cvstore")
    store.create_table("t")
    store.set("t.a", "1")
    with pytest.raises(ModelError, match="git"):
        store.log()
    assert store.at(store.head or 0).value("t.a") == 1  # the head is there
    with pytest.raises(ModelError):
        store.at(1)


# --- at ------------------------------------------------------------------------------------
@step1
@pytest.mark.req("REQ-VER-002")
def test_read_any_revision(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    assert store.at(revs[0]).value("t.a") == 1
    assert store.value("t.a") == 3


@step1
@pytest.mark.req("REQ-VER-002")
def test_a_revision_is_read_only(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    for revision in (revs[0], store.head or 0):
        view = store.at(revision)
        assert isinstance(view, RevisionView)
        assert view.revision == revision
        with pytest.raises(ModelError, match="read-only"):
            view.set("t.a", "9")
        with pytest.raises(ModelError, match="read-only"):
            view.create_table("u")
    assert store.value("t.a") == 3


@step1
@pytest.mark.req("REQ-VER-002")
def test_unknown_revisions_raise(history: tuple[Store, list[int]]) -> None:
    store, _ = history
    for revision in (0, (store.head or 0) + 1):
        with pytest.raises(ModelError, match="no revision"):
            store.at(revision)


# --- tags (step 2) -----------------------------------------------------------------------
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


@pytest.mark.req("REQ-VER-003")
def test_tag_names_cannot_look_like_revision_ids(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    with pytest.raises(ModelError):
        store.tag(f"r{revs[0]}")
    store.tag("rc1")
    assert store.at("rc1").value("t.b") == 30


# --- diff ----------------------------------------------------------------------------------
@step1
@pytest.mark.req("REQ-VER-004")
def test_diff_between_revisions(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    diff = store.diff(revs[0], revs[2])
    assert diff.values["t.a"] == (1, 3)
    assert set(diff.definitions) == {"t.a"}
    assert diff.tables == {}
    backwards = store.diff(store.head or 0, revs[0])
    assert backwards.values["t.a"] == (3, 1)
    assert backwards.definitions["t.b"][1] is None


@step1
@pytest.mark.req("REQ-VER-004")
def test_diff_lists_tables(store: Store) -> None:
    start = store.head or 0
    store.create_table("u", description="new")
    store.set_table_description("t", "described")
    diff = store.diff(start, store.head or 0)
    assert diff.tables == {"t": ("", "described"), "u": (None, "new")}


@step1
@pytest.mark.req("REQ-OVL-006")
def test_session_diff_lists_tables(store: Store) -> None:
    with store.session() as s:
        s.create_table("u")
        s.delete_table("t")
        assert s.diff().tables == {"t": ("", None), "u": (None, "")}


# --- revert --------------------------------------------------------------------------------
@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_adds_a_revision(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    n = len(store.log())
    report = store.revert(revs[2], message="undo", author="ana")
    assert store.value("t.a") == 2
    assert len(store.log()) == n + 1
    latest = store.log()[0]
    assert report.revision == latest.id
    assert (latest.message, latest.author) == ("undo", "ana")
    assert [(op.kind, op.target) for op in latest.operations] == [
        (OperationKind.REVERT, f"r{revs[2]}")
    ]
    assert report.changed_values == {"t.a": (3, 2), "t.b": (30, 20)}


@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_of_a_creation_deletes(history: tuple[Store, list[int]]) -> None:
    store, _ = history
    store.revert(store.head or 0)
    assert store.find("t.b") == []


@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_conflicts_with_later_changes(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    with pytest.raises(ConflictError) as raised:
        store.revert(revs[1])  # r3 changed t.a again since
    assert raised.value.conflicts == ("t.a",)
    head = store.head
    report = store.revert(revs[1], on_conflict="theirs")  # nothing left to undo
    assert store.value("t.a") == 3
    assert store.head == head == report.revision  # no revision
    store.revert(revs[1], on_conflict="ours")
    assert store.value("t.a") == 1


@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_keeps_a_table_used_since(store: Store) -> None:
    store.create_table("u")
    created = store.head or 0
    store.set("u.x", "1")
    with pytest.raises(ConflictError):
        store.revert(created)
    store.revert(created, on_conflict="theirs")
    assert store.value("u.x") == 1


@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_of_default_units(store: Store) -> None:
    store.set_default_units(["mm"])
    first = store.head or 0
    store.revert(first)
    assert store.default_units() == ()
    store.set_default_units(["m"])
    with pytest.raises(ConflictError, match="default_units"):
        store.revert(first)


@step1
@pytest.mark.req("REQ-VER-006", "REQ-PAR-006")
def test_a_later_lock_wins_over_a_revert(history: tuple[Store, list[int]]) -> None:
    store, _ = history
    target = store.head or 0  # created t.b
    store.lock("t.b")
    with pytest.raises((ConflictError, LockedParameterError)):
        store.revert(target)
    assert store.value("t.b") == 30


@step1
@pytest.mark.req("REQ-VER-006")
def test_revert_refused_inside_a_transaction(history: tuple[Store, list[int]]) -> None:
    store, revs = history
    with store.transaction(), pytest.raises(ModelError, match="transaction"):
        store.revert(revs[2])


# --- checkpoints ---------------------------------------------------------------------------
def sqlite_checkpoints(store: Store) -> list[int]:
    assert isinstance(store.backend, SQLiteBackend)
    with sqlite3.connect(store.backend.path) as db:
        return [r for (r,) in db.execute("SELECT revision FROM checkpoints ORDER BY revision")]


@step1
@pytest.mark.req("REQ-VER-008")
def test_any_revision_reads_the_same_from_any_starting_point(
    any_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite_backend, "CHECKPOINT_MIN_CHANGES", 5)
    for i in range(40):
        any_store.set("t.a", str(i))
    first = any_store.log()[-1].id  # created t
    if isinstance(any_store.backend, SQLiteBackend):
        assert len(sqlite_checkpoints(any_store)) == 8  # every 5 changes
    for revision in range(first + 1, (any_store.head or 0) + 1):
        assert any_store.at(revision).value("t.a") == revision - first - 1
    assert any_store.backend.read(first).head == first
    assert any_store.at(first).find("t.a") == []


@step1
@pytest.mark.req("REQ-VER-008")
def test_sqlite_checkpoints_follow_the_volume_of_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sqlite_backend, "CHECKPOINT_MIN_CHANGES", 5)
    store = Store.open(tmp_path / "s.sqlite3")
    store.create_table("t")
    with store.transaction():
        for i in range(20):
            store.set(f"t.p{i}", str(i))
    assert sqlite_checkpoints(store) == [store.head]  # 21 changes >= 20 parameters
    for i in range(19):
        store.set("t.p0", str(100 + i))
    assert len(sqlite_checkpoints(store)) == 1  # fewer changes than parameters
    store.set("t.p0", "0")
    assert sqlite_checkpoints(store)[-1] == store.head


@step1
@pytest.mark.req("REQ-SEM-002")
def test_revisions_record_their_semantics(store: Store) -> None:
    store.set("t.a", "1")
    semantics = store.log()[0].semantics
    assert "unset" not in (semantics.engine, semantics.constants, semantics.units)
    assert semantics.units == get_unit_system().fingerprint()
    assert {r.semantics for r in store.log()} == {semantics}
