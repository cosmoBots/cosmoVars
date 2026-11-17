"""What a revision records: the net difference of definitions, plus the operations asked
for (ADR-0008)."""

from __future__ import annotations

import pytest

from cosmovars import Ref, Store
from cosmovars.backends import Change, Entity, Operation, OperationKind, Revision
from tests.support import RecordingBackend

pytestmark = [pytest.mark.milestone("M1"), pytest.mark.req("REQ-VER-001")]


@pytest.fixture
def backend() -> RecordingBackend:
    return RecordingBackend()


@pytest.fixture
def store(backend: RecordingBackend) -> Store:
    return Store(backend)


def last(backend: RecordingBackend) -> Revision:
    return backend.received[-1]


def keys(revision: Revision) -> list[str]:
    return [f"{c.entity}:{c.key}" for c in revision.changes]


def test_a_table_keeps_its_description(store: Store, backend: RecordingBackend) -> None:
    store.create_table("geo", description="Geometry")
    assert last(backend).changes == (Change(Entity.TABLE, (None, "geo"), None, "Geometry"),)
    assert last(backend).operations == (Operation(OperationKind.CREATE_TABLE, "geo"),)


def test_rename_records_the_definitions(store: Store, backend: RecordingBackend) -> None:
    store.create_table("t")
    store.set("t.a", "1", min="a - 1")  # refers to itself in a field
    store.set("t.b", "a * 2")
    store.rename("t.a", "x")
    changes = {c.key: c for c in last(backend).changes}
    assert set(changes) == {Ref(None, "t", "a"), Ref(None, "t", "x"), Ref(None, "t", "b")}
    gone, new, referrer = (
        changes[Ref(None, "t", "a")],
        changes[Ref(None, "t", "x")],
        changes[Ref(None, "t", "b")],
    )
    assert gone.after is None
    assert gone.before.expression == "1"
    assert new.before is None
    assert (new.after.name, new.after.min) == ("x", "x - 1")
    assert (referrer.before.expression, referrer.after.expression) == ("a * 2", "x * 2")
    assert last(backend).operations == (Operation(OperationKind.RENAME, "t.a", {"to": "t.x"}),)


def test_rename_table_records_members_and_their_rewrites(
    store: Store, backend: RecordingBackend
) -> None:
    store.create_table("t", description="Geometry")
    store.set("t.x", "1")
    store.set("t.c", "t.x + 1")  # a qualified reference inside the table itself
    store.create_table("u")
    store.set("u.d", "t.x * 2")
    store.rename_table("t", "geo")
    revision = last(backend)
    assert keys(revision) == [
        "table:(None, 'geo')",
        "parameter:geo.c",
        "parameter:geo.x",
        "parameter:t.c",
        "parameter:t.x",
        "parameter:u.d",
        "table:(None, 't')",
    ]
    changes = {c.key: c for c in revision.changes}
    assert changes[(None, "geo")].after == "Geometry"
    assert changes[Ref(None, "geo", "c")].after.expression == "geo.x + 1"
    assert changes[Ref(None, "u", "d")].after.expression == "geo.x * 2"


def test_writes_that_change_nothing_make_no_revision(
    store: Store, backend: RecordingBackend
) -> None:
    store.create_table("t")
    store.set("t.a", "1")
    head = store.head
    store.set("t.a", "1")
    with store.transaction():
        store.set("t.tmp", "2")
        store.delete("t.tmp")
    with store.transaction():
        store.set("t.a", "5")
        store.set("t.a", "1")
    assert store.head == head
    assert len(backend.received) == 2


def test_a_revision_is_the_net_difference(store: Store, backend: RecordingBackend) -> None:
    store.create_table("t")
    with store.transaction():
        store.set("t.a", "1")
        store.set("t.a", "2")
        store.set("t.b", "a")
        store.delete("t.b")
    revision = last(backend)
    assert keys(revision) == ["parameter:t.a"]
    assert revision.changes[0].before is None
    assert revision.changes[0].after.expression == "2"
    assert [op.kind for op in revision.operations] == ["set", "set", "set", "delete"]


def test_default_units_are_a_setting(store: Store, backend: RecordingBackend) -> None:
    store.set_default_units(["mm"])
    assert last(backend).changes == (Change(Entity.SETTING, "default_units", (), ("mm",)),)


def test_lock_is_a_change_of_the_definition(store: Store, backend: RecordingBackend) -> None:
    store.create_table("t")
    store.set("t.a", "1")
    store.lock("t.a")
    (change,) = last(backend).changes
    assert (change.before.locked, change.after.locked) == (False, True)
    assert last(backend).operations == (Operation(OperationKind.LOCK, "t.a"),)
