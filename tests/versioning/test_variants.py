"""Persistent variants (ADR-0007)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

import cosmovars
from cosmovars import (
    ConflictError,
    HeadMovedError,
    LockedParameterError,
    ModelError,
    RevisionView,
    SemanticsUnavailableWarning,
    Store,
    StrictCommitError,
    Variant,
    current_semantics,
)
from cosmovars.backends import Entity, OperationKind
from cosmovars.model import Ref, split_table
from cosmovars.units import native

pytestmark = pytest.mark.milestone("M4")
STEP_4 = pytest.mark.milestone("M4", step=4)
STEP_5 = pytest.mark.milestone("M4", step=5)
STEP_6 = pytest.mark.milestone("M4", step=6)
STEP_7 = pytest.mark.milestone("M4", step=7)
PERSISTENT = ["p.sqlite3", "p.cvstore"]
ALL = ["memory", *PERSISTENT]
WITH_HISTORY = ["memory", "p.sqlite3"]


@pytest.fixture
def base(store: Store) -> Store:
    store.create_table("u")
    store.set("t.a", "1")
    store.set("t.b", "a * 10")
    store.set("u.x", "t.b + 1")
    return store


def opened(tmp_path: Path, name: str) -> Store:
    """A new store: in memory, or in the file ``name`` under ``tmp_path``."""
    return Store() if name == "memory" else Store.open(tmp_path / name)


def fill(store: Store) -> Store:
    """The tables and parameters of ``base`` in ``store`` (r1 to r5)."""
    store.create_table("t")
    store.create_table("u")
    store.set("t.a", "1")
    store.set("t.b", "a * 10")
    store.set("u.x", "t.b + 1")
    return store


# --- step 4: create, persist, follow or pin, read and write ----------------------------
@STEP_4
@pytest.mark.req("REQ-OVL-005")
def test_create_and_get_variants(base: Store) -> None:
    v = base.create_variant("ligero", message="try aluminium", author="ana")
    assert isinstance(v, Variant)
    assert base.variant("ligero") is v
    assert (v.name, v.track, v.message, v.author, v.head) == (
        "ligero", "head", "try aluminium", "ana", None
    )  # fmt: skip
    base.create_variant("pesado", track=2)
    assert base.variants() == ["ligero", "pesado"]
    for name in ("Ligero", "r3", "-x", ""):
        with pytest.raises(ModelError):
            base.create_variant(name)
    with pytest.raises(ModelError, match="no variant"):
        base.variant("medio")
    with pytest.raises(ModelError, match="no tag"):
        base.create_variant("v", track="v1")
    with pytest.raises(ModelError, match="no revision"):
        base.create_variant("v", track=99)


@STEP_4
def test_no_tag_is_named_head(base: Store) -> None:
    for name in ("head", "HEAD"):
        with pytest.raises(ModelError, match="head"):
            base.tag(name)
    base.create_variant("head")  # a variant may: track never names a variant


@STEP_4
@pytest.mark.req("REQ-OVL-005", "REQ-OVL-004")
def test_variant_writes_are_its_own_revisions(base: Store) -> None:
    v = base.create_variant("v")
    head = base.head
    v.set("t.a", "2")
    v.set("u.x", "t.b + 2")
    assert (v.value("u.x"), base.value("u.x")) == (22, 11)
    assert (v.value("t.b"), base.value("t.b")) == (20, 10)
    assert (v.head, base.head) == (2, head)
    assert v.snapshot().revision == v.base_revision == head
    assert base.backend.variant_revisions("v")[0].changes[0].after.expression == "2"
    v.set("t.a", "2")  # no change: no revision
    assert v.head == 2


@STEP_4
@pytest.mark.req("REQ-OVL-010", "REQ-CON-005")
def test_tracking_versus_pinned_variant(base: Store) -> None:
    base.tag("v1")
    tracking = base.create_variant("track")
    pinned = base.create_variant("pin", track=base.head or 0)
    by_tag = base.create_variant("tag", track="v1")
    for v in (tracking, pinned, by_tag):
        v.set("u.x", "t.b + 100")
    head = base.head
    base.set("t.a", "3")
    assert tracking.value("u.x") == 130  # re-evaluated lazily on read
    assert tracking.base_revision == base.head
    assert pinned.value("u.x") == by_tag.value("u.x") == 110
    assert pinned.base_revision == by_tag.base_revision == head


@STEP_4
@pytest.mark.req("REQ-OVL-006")
def test_variant_diff(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.a", "2")
    v.create_table("w", description="new")
    v.set("w.y", "t.a")
    v.delete("u.x")
    diff = v.diff()
    assert sorted(diff.definitions) == ["t.a", "u.x", "w.y"]
    assert diff.definitions["u.x"][1] is None
    assert diff.tables == {"w": (None, "new")}
    assert diff.values == {"t.a": (1, 2), "t.b": (10, 20), "u.x": (11, None), "w.y": (None, 2)}
    assert base.tables() == ["t", "u"]


@STEP_4
@pytest.mark.req("REQ-OVL-011")
def test_overrides_outlive_what_the_base_deletes(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "0")
    v.set("t.c", "5")
    base.delete("u.x")
    assert v.value("u.x") == 0
    base.delete_table("t")
    assert v.tables() == ["t", "u"]  # the variant keeps the table of its override
    assert v.value("t.c") == 5
    assert v.find(tags=()) == ["t.c", "u.x"]


@STEP_4
@pytest.mark.req("REQ-OVL-005", "REQ-IO-001")
@pytest.mark.parametrize("name", PERSISTENT)
def test_variants_persist(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    store = fill(Store.open(path))
    store.tag("v1")
    store.tag("v1-pin")
    # jsonfile pins only to tags: its revision ids are local to each working copy
    pinned_to = store.head or 0 if name == "p.sqlite3" else "v1-pin"
    store.create_variant("track", author="ana").set("t.a", "2")
    store.create_variant("pin", track=pinned_to).set("u.x", "t.b + 100")
    store.create_variant("tag", track="v1")
    store.set("t.a", "3")
    again = Store.open(path)
    assert again.variants() == ["pin", "tag", "track"]
    track, pin = again.variant("track"), again.variant("pin")
    assert (track.author, track.head, track.value("t.b")) == ("ana", 1, 20)
    assert (pin.track, pin.value("u.x"), pin.value("t.a")) == (pinned_to, 110, 1)
    assert again.variant("tag").value("t.a") == 1
    assert again.value("t.a") == 3
    pin.set("t.a", "4")
    assert Store.open(path).variant("pin").value("u.x") == 140


@STEP_4
def test_sqlite_keeps_the_history_of_a_variant(tmp_path: Path) -> None:
    store = fill(Store.open(tmp_path / "p.sqlite3"))
    v = store.create_variant("v")
    v.set("t.a", "2")
    v.create_table("w")
    revisions = Store.open(tmp_path / "p.sqlite3").backend.variant_revisions("v")
    assert [(r.id, r.parent) for r in revisions] == [(1, None), (2, 1)]
    assert [(c.entity, str(c.key)) for c in revisions[0].changes] == [(Entity.PARAMETER, "t.a")]
    assert revisions[1].changes[0].entity is Entity.TABLE


@STEP_7
def test_jsonfile_tags_a_variant_pinned_to_a_tag(tmp_path: Path) -> None:
    store = fill(Store.open(tmp_path / "p.cvstore"))
    store.tag("v1")
    store.set("t.a", "5")
    pinned = store.create_variant("pin", track="v1")
    pinned.set("u.x", "t.b + 100")
    pinned.tag("pin-1")
    store.set("t.a", "6")
    view = Store.open(tmp_path / "p.cvstore").at("pin-1")
    assert (view.variant, view.value("t.a"), view.value("u.x")) == ("pin", 1, 110)


@STEP_4
def test_jsonfile_pins_only_to_a_tag(tmp_path: Path) -> None:
    store = fill(Store.open(tmp_path / "p.cvstore"))
    for revision in (2, store.head or 0):  # an old revision, and even the head
        with pytest.raises(ModelError, match="local to each working copy"):
            store.create_variant("old", track=revision)
        with store.session() as s, pytest.raises(ModelError, match="local to each"):
            s.save_as_variant("old", track=revision)
    assert store.variants() == []


@STEP_4
@pytest.mark.parametrize("name", PERSISTENT)
def test_variant_writes_are_compare_and_swap(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    fill(Store.open(path)).create_variant("v")
    mine, theirs = Store.open(path).variant("v"), Store.open(path).variant("v")
    theirs.set("t.a", "2")
    with pytest.raises(HeadMovedError):
        mine.set("t.a", "3")
    assert Store.open(path).variant("v").value("t.a") == 2


@STEP_4
def test_a_variant_shared_by_threads_sees_every_write(base: Store) -> None:
    """Writing through a private store that another reader replaced is not lost."""
    v = base.create_variant("v")
    old = v._writer()  # type: ignore[attr-defined]
    base.set("t.a", "7")  # the next read rebuilds it
    assert v.value("t.b") == 70
    old.set("t.a", "8")  # a thread that still held the old one
    assert v.value("t.b") == 80
    assert v.head == 1


@STEP_4
@pytest.mark.req("REQ-OVL-010", "REQ-OVL-011")
def test_following_the_head_equals_building_anew(tmp_path: Path) -> None:
    """A variant that follows the head moves onto each new head incrementally; what it
    shows is what a variant opened afresh on that head shows."""
    path = tmp_path / "p.sqlite3"
    store = fill(Store.open(path))
    v = store.create_variant("v")
    v.set("t.a", "2")
    v.set("u.y", "x * 2")
    v.create_table("w", description="mine")
    v.set_table_description("u", "described")
    v.value("t.a")  # built on the current head
    steps: list[Callable[[], object]] = [
        lambda: store.set("t.b", "a * 100"),  # a dependent of an override
        lambda: store.set("t.a", "5"),  # overridden: the variant keeps its own
        lambda: store.create_table("z", description="new"),
        lambda: store.set("z.k", "t.b + 1"),
        lambda: store.set_table_description("u", "theirs"),  # overridden description
        lambda: store.rename("t.b", "bb"),
        lambda: store.delete_table("u"),  # u.y lives on in the variant
        lambda: store.delete_table("z"),
    ]
    for step in steps:
        step()
        fresh = Store.open(path).variant("v")
        assert v.tables() == fresh.tables()
        assert v.snapshot().by_ref() == fresh.snapshot().by_ref()
        assert v.base_revision == fresh.base_revision == store.head
        assert v.table_description("u") == "described"


@STEP_4
@pytest.mark.req("REQ-SEM-007")
def test_variant_takes_no_writes_while_the_semantics_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    fill(Store.open(path)).create_variant("v").set("t.a", "2")
    monkeypatch.setattr("cosmovars.semantics.ENGINE_SEMANTICS", 999)
    with pytest.warns(SemanticsUnavailableWarning):
        store = Store.open(path)
    v = store.variant("v")
    assert v.value("t.b") == 20
    with pytest.raises(ModelError, match="adopt_semantics"):
        v.set("t.a", "3")
    store.adopt_semantics(current_semantics())
    v.set("t.a", "3")
    assert store.backend.variant_revisions("v")[-1].semantics == current_semantics()


# --- step 5: sessions, save_as_variant, log, orphans, reset ----------------------------
@STEP_5
@pytest.mark.req("REQ-OVL-005")
def test_variant_spans_tables_and_sessions_can_be_saved(base: Store) -> None:
    v = base.create_variant("ligero")
    with v.session() as s:
        s.set("t.a", "2")
        s.set("u.x", "t.b + 2")
        s.commit()
    assert (v.value("u.x"), base.value("u.x")) == (22, 11)
    with base.session() as s:
        s.set("t.a", "5")
        saved = s.save_as_variant("pesado")
    assert saved.value("t.b") == 50
    assert sorted(base.variants()) == ["ligero", "pesado"]


@STEP_5
@pytest.mark.req("REQ-OVL-011")
def test_orphaned_overrides_are_kept(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "0")
    base.delete("u.x")
    assert v.orphans() == ["u.x"]
    assert v.value("u.x") == 0


@STEP_5
@pytest.mark.req("REQ-OVL-014")
def test_variant_has_its_own_history(base: Store) -> None:
    v = base.create_variant("v")
    for i in (2, 3):
        with v.session() as s:
            s.set("t.a", str(i))
            s.commit()
    assert len(v.log()) == 2


@STEP_5
@pytest.mark.req("REQ-OVL-008", "REQ-OVL-010")
def test_a_variant_session_rebases_on_the_head_it_follows(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.a", "2")
    with v.session() as s:
        s.set("u.x", "t.b + 5")
        assert (s.value("u.x"), v.value("u.x")) == (25, 21)
        base.set("t.b", "a * 100")  # the base moves meanwhile, elsewhere
        report = s.commit("mine")
    assert report.rebased
    assert (report.revision, v.head) == (2, 2)
    assert (v.value("u.x"), base.value("u.x")) == (205, 101)
    assert [(r.message, r.base) for r in v.log()] == [("mine", base.head), ("", 5)]


@STEP_5
@pytest.mark.req("REQ-OVL-008")
def test_a_variant_session_conflicts_with_the_base_and_the_variant(base: Store) -> None:
    v = base.create_variant("v")
    s = v.session()
    s.set("t.b", "a * 2")
    base.set("t.b", "a * 3")
    assert [c.ref for c in s.conflicts()] == ["t.b"]
    with pytest.raises(ConflictError):
        s.commit()
    s.commit(on_conflict="ours")
    assert v.value("t.b") == 2
    theirs = v.diff().definitions["t.b"][0]
    assert theirs is not None
    assert theirs.expression == "a * 3"
    s = v.session()
    s.set("t.a", "7")
    v.set("t.a", "8")  # a direct write to the variant
    with pytest.raises(ConflictError):
        s.commit()
    s.apply({"t.a": "theirs"})
    s.commit()
    assert v.value("t.a") == 8
    with v.session() as s, pytest.raises(ModelError, match="cannot be saved"):
        s.save_as_variant("w")


@STEP_5
def test_no_variant_session_inside_a_transaction(base: Store) -> None:
    v = base.create_variant("v")
    with base.transaction(), pytest.raises(ModelError, match="transaction"):
        v.session()


@STEP_5
@pytest.mark.req("REQ-OVL-005", "REQ-DEP-009")
@pytest.mark.parametrize("name", ALL)
def test_save_as_variant_is_all_or_nothing(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    store.create_variant("taken")
    s = store.session()
    s.set("t.a", "b")  # a cycle: rejected by the store's policy
    with pytest.raises(StrictCommitError):
        s.save_as_variant("v")
    with pytest.raises(ModelError, match="exists"):
        s.save_as_variant("Taken")
    assert store.variants() == ["taken"]
    s.set("t.a", "3")  # still open, with its changes
    s.create_table("w")
    s.set("w.y", "t.b")
    v = s.save_as_variant("v", message="three", author="ana")
    with pytest.raises(ModelError, match="closed"):
        s.set("t.a", "4")
    assert (v.head, v.author, v.message, v.value("w.y")) == (1, "ana", "three", 30)
    assert store.value("t.a") == 1
    assert store.variant("v") is v
    v.set("t.a", "4")  # it writes like any variant
    if name == "memory":
        return
    again = Store.open(tmp_path / name).variant("v")
    assert (again.head, again.value("w.y"), again.orphans()) == (2, 40, [])
    if name == "p.sqlite3":
        first = again.log()[-1]
        assert (first.id, first.base, first.message) == (1, 5, "three")


@STEP_5
@pytest.mark.req("REQ-OVL-005")
def test_save_as_variant_without_changes_or_over_a_pinned_base(base: Store) -> None:
    empty = base.session().save_as_variant("empty")
    assert (empty.head, empty.diff().definitions) == (None, {})
    s = base.session()
    s.set("t.b", "a * 2")
    old = s.save_as_variant("old", track=3)  # r3: tables t and u, and t.a
    assert (old.base_revision, old.value("t.b"), old.find(tags=())) == (3, 2, ["t.a", "t.b"])
    assert old.orphans() == []  # t.b did not exist in its base: the variant created it


@STEP_5
@pytest.mark.req("REQ-OVL-005")
def test_save_as_variant_respects_a_lock_taken_meanwhile(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.lock("t.a")
    with pytest.raises(LockedParameterError):
        s.save_as_variant("v")
    assert base.variants() == []
    s.discard()


@STEP_5
@pytest.mark.req("REQ-OVL-014")
@pytest.mark.parametrize("name", ["memory", "p.sqlite3"])
def test_variant_log_records_its_base(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    pinned = store.create_variant("pin", track=3)
    v = store.create_variant("v")
    v.set("t.a", "2")
    store.set("t.b", "a * 3")
    v.set("t.a", "3")
    pinned.set("t.a", "9")
    assert [(r.id, r.base) for r in v.log()] == [(2, 6), (1, 5)]
    assert [r.id for r in v.log(limit=1)] == [2]
    assert [(r.id, r.base) for r in pinned.log()] == [(1, 3)]
    assert store.log()[0].base is None


@STEP_5
def test_jsonfile_keeps_no_variant_history(tmp_path: Path) -> None:
    v = fill(Store.open(tmp_path / "p.cvstore")).create_variant("v")
    v.set("t.a", "2")
    with pytest.raises(ModelError):
        v.log()


@STEP_5
@pytest.mark.req("REQ-OVL-011", "REQ-OVL-006")
def test_orphans_after_a_rename_in_the_base(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.b", "a * 2")
    v.set("t.c", "1")  # created by the variant: never an orphan
    base.rename("t.b", "bb")
    assert v.orphans() == ["t.b"]
    assert v.diff().orphans == ("t.b",)
    assert (v.value("t.b"), v.value("u.x")) == (2, 11)  # u.x now reads t.bb
    v.reset("t.b")
    assert v.orphans() == []
    assert v.find(tags=()) == ["t.a", "t.bb", "t.c", "u.x"]


@STEP_5
@pytest.mark.req("REQ-OVL-005")
@pytest.mark.parametrize("name", ALL)
def test_reset_releases_overrides(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    v = store.create_variant("v")
    v.set("t.a", "2")
    v.set("t.c", "5")  # created by the variant
    v.set_table_description("u", "mine")
    v.set("u.x", "0")
    v.create_table("w")
    v.set("w.y", "1")
    with pytest.raises(ModelError, match="does not override"):
        v.reset("t.b")
    v.reset("t.a")
    v.reset("t.c")
    assert (v.value("t.b"), "t.c" in v.find(tags=())) == (10, False)
    v.reset_table("u")
    assert (v.table_description("u"), v.value("u.x")) == ("", 11)
    v.reset_table("w")
    with pytest.raises(ModelError, match="overrides nothing"):
        v.reset_table("t")
    assert v.head == 10
    assert v.tables() == store.tables()
    assert v.diff().definitions == v.diff().tables == v.diff().values == {}
    if name == "memory":
        again = v
    else:
        again = Store.open(tmp_path / name).variant("v")
        assert again.tables() == ["t", "u"]
        assert again.find(tags=()) == store.find(tags=())
        assert again.diff().definitions == {}
    if name != "p.cvstore":
        last = again.log()[1]  # reset_table("u")
        assert [(c.entity, c.key, c.after) for c in last.changes] == [
            (Entity.OVERRIDE, split_table("u"), None),
            (Entity.OVERRIDE, Ref.parse("u.x"), None),
        ]
        assert last.changes[0].before == "mine"
        assert last.changes[1].before.expression == "0"
        assert [(o.kind, o.target) for o in last.operations] == [(OperationKind.RESET, "u")]


@STEP_5
@pytest.mark.req("REQ-OVL-011")
def test_a_table_the_variant_deletes_stays_deleted(base: Store) -> None:
    v = base.create_variant("v")
    v.delete_table("u")
    v.value("t.a")
    base.set("u.z", "1")  # the base adds to it
    assert v.tables() == ["t"]
    assert v.find(tags=()) == ["t.a", "t.b"]
    with pytest.raises(ModelError, match="reset_table"):
        v.reset("u.x")
    v.reset_table("u")
    assert (v.value("u.x"), v.value("u.z")) == (11, 1)


# --- step 6: promote, archive, materialize ---------------------------------------------
@STEP_6
@pytest.mark.req("REQ-OVL-012")
def test_promote(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.a", "4")
    v.promote(message="adopt v")
    assert base.value("t.b") == 40


@STEP_6
@pytest.mark.req("REQ-OVL-013")
def test_materialize_into_namespace(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.a", "4")
    v.materialize("alt")
    v.set("t.a", "9")
    assert base.value("alt.t.b") == 40  # independent from the variant
    assert base.value("t.b") == 10


@STEP_6
@pytest.mark.req("REQ-OVL-012")
@pytest.mark.parametrize("name", ALL)
def test_promote_compares_the_head_with_what_each_override_replaced(
    tmp_path: Path, name: str
) -> None:
    store = fill(opened(tmp_path, name))
    v = store.create_variant("v")
    v.set("t.a", "2")
    v.set("u.x", "t.b + 5")
    store.set("u.x", "t.b + 7")  # the head changes an override after the variant
    store.set("t.b", "a * 100")  # and something the variant does not touch
    if name != "memory":
        store = Store.open(tmp_path / name)  # the ancestors persist
        v = store.variant("v")
    assert [(c.ref, c.base.expression, c.ours.expression) for c in v.conflicts()] == [
        ("u.x", "t.b + 1", "t.b + 5")
    ]
    head = store.head or 0
    with pytest.raises(ConflictError):
        v.promote()
    assert store.head == head
    report = v.promote("adopt v", on_conflict="theirs", author="ana")
    assert (report.revision, report.rebased) == (head + 1, False)
    assert (store.value("t.a"), store.value("u.x")) == (2, 207)
    if name != "p.cvstore":
        last = store.log()[0]
        assert (last.author, last.message) == ("ana", "adopt v")
        assert [(o.kind, o.target, dict(o.detail)) for o in last.operations] == [
            (OperationKind.PROMOTE, "v", {"head": "2"})
        ]
    assert (v.head, v.value("u.x")) == (2, 205)  # the variant does not change


@STEP_6
@pytest.mark.req("REQ-OVL-012")
def test_promote_ours_and_what_it_cannot_override(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "t.b + 5")
    base.set("u.x", "t.b + 7")
    v.promote(on_conflict="ours")
    assert base.value("u.x") == 15
    assert v.conflicts() == []  # the head now holds what the variant has
    w = base.create_variant("w")
    w.set("t.a", "3")
    base.lock("t.a")  # a lock taken in the head since
    with pytest.raises(LockedParameterError):
        w.promote(on_conflict="ours")
    cyclic = base.create_variant("cyclic")
    with cyclic.session() as s:  # a cycle (u.x reads t.b), let into the variant
        s.set("t.b", "u.x")
        s.commit(strict=False)
    head = base.head
    with pytest.raises(StrictCommitError):
        cyclic.promote()
    assert base.head == head


@STEP_6
@pytest.mark.req("REQ-OVL-012", "REQ-OVL-010")
def test_promoting_a_pinned_variant_keeps_what_the_head_did_since(base: Store) -> None:
    v = base.create_variant("v", track=base.head or 0)
    v.create_table("w", description="new")
    v.set("w.y", "t.a + 1")
    base.set("t.b", "a * 100")  # after the pinned revision; the variant shows a * 10
    assert v.value("t.b") == 10
    v.promote()
    assert (base.value("t.b"), base.value("w.y"), base.table_description("w")) == (
        100, 2, "new"
    )  # fmt: skip


@STEP_6
@pytest.mark.req("REQ-OVL-012", "REQ-OVL-011")
def test_promoting_an_orphan_is_a_conflict(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "0")
    base.delete("u.x")
    assert [(c.ref, c.theirs) for c in v.conflicts()] == [("u.x", None)]
    v.promote(on_conflict="ours")
    assert base.value("u.x") == 0


@STEP_6
def test_promoting_nothing_publishes_nothing(base: Store) -> None:
    head = base.head
    assert base.create_variant("v").promote().revision == head
    assert base.head == head


@STEP_6
@pytest.mark.req("REQ-OVL-005")
@pytest.mark.parametrize("name", ALL)
def test_archived_variants_are_read_only(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    v = store.create_variant("v")
    v.set("t.a", "2")
    store.create_variant("w")
    v.archive()
    v.archive()  # idempotent
    if name != "memory":
        store = Store.open(tmp_path / name)
        v = store.variant("v")
    assert v.archived
    assert (store.variants(), store.variants(archived=True)) == (["w"], ["v", "w"])
    assert v.value("t.b") == 20
    for write in (lambda: v.set("t.a", "3"), lambda: v.reset("t.a"), v.session):
        with pytest.raises(ModelError, match="archived"):
            write()
    with pytest.raises(ModelError, match="exists"):
        store.create_variant("V")
    v.promote()  # it still promotes: that writes the main line
    assert store.value("t.b") == 20


@STEP_6
@pytest.mark.req("REQ-OVL-005")
def test_a_variant_archived_elsewhere_takes_no_writes(tmp_path: Path) -> None:
    path = tmp_path / "p.sqlite3"
    fill(Store.open(path)).create_variant("v")
    mine = Store.open(path).variant("v")
    Store.open(path).variant("v").archive()
    with pytest.raises(ModelError, match="archived"):
        mine.set("t.a", "2")


@STEP_6
@pytest.mark.req("REQ-OVL-013")
def test_materialize_copies_the_affected_tables_and_rewrites_references(base: Store) -> None:
    base.create_table("w")
    base.set("w.k", "5")
    base.set("u.y", "w.k + t.a")
    base.create_table("aero.alas")
    base.set("aero.alas.m", "root.t.a * 2")
    base.create_table("libre")
    base.set("libre.z", "w.k")
    v = base.create_variant("v")
    v.set("t.a", "2")
    v.delete_table("libre")  # deleted in the variant: not copied
    report = v.materialize("trial.ligero", message="copy", author="ana")
    assert report.revision == base.head
    copied = [t for t in base.tables() if t.startswith("trial.")]
    assert copied == ["trial.ligero.aero.alas", "trial.ligero.t", "trial.ligero.u"]
    expressions = {
        ref: base.parameter(ref).expression
        for ref in (
            "trial.ligero.t.b",
            "trial.ligero.u.x",
            "trial.ligero.u.y",
            "trial.ligero.aero.alas.m",
        )
    }
    assert expressions == {
        "trial.ligero.t.b": "a * 10",  # same table
        "trial.ligero.u.x": "t.b + 1",  # same namespace, copied
        "trial.ligero.u.y": "root.w.k + t.a",  # w is not copied: absolute to the original
        "trial.ligero.aero.alas.m": "root.trial.ligero.t.a * 2",  # absolute, to the copy
    }
    assert (base.value("trial.ligero.u.y"), base.value("trial.ligero.aero.alas.m")) == (7, 4)
    assert (base.value("t.a"), v.value("t.a")) == (1, 2)  # neither original nor variant
    base.set("w.k", "6")  # what was not copied stays common
    assert base.value("trial.ligero.u.y") == 8
    op = base.log()[1].operations[0]
    assert (op.kind, op.target, dict(op.detail)) == (
        OperationKind.MATERIALIZE, "trial.ligero", {"variant": "v", "head": "2"}
    )  # fmt: skip


@STEP_6
@pytest.mark.req("REQ-OVL-013", "REQ-OVL-011")
def test_materialize_copies_what_the_variant_keeps_of_a_deleted_table(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "0")
    base.delete_table("u")
    v.materialize("alt")
    assert base.value("alt.u.x") == 0


@STEP_6
@pytest.mark.req("REQ-OVL-013")
def test_materialize_needs_a_new_namespace(base: Store) -> None:
    v = base.create_variant("v")
    v.set("t.a", "2")
    v.materialize("alt")
    head = base.head
    for namespace in ("alt", "t", "root", "const"):
        with pytest.raises(ModelError):
            v.materialize(namespace)
    assert base.head == head
    with base.transaction(), pytest.raises(ModelError, match="transaction"):
        v.materialize("other")


# --- step 7: history of variants (at, tags) --------------------------------------------
@STEP_7
@pytest.mark.req("REQ-OVL-014")
@pytest.mark.parametrize("name", WITH_HISTORY)
def test_variant_at_reads_its_old_revisions(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    v = store.create_variant("v")
    v.set("t.a", "2")
    v.set("t.a", "3")
    v.create_table("w")
    v.set("w.k", "t.b + 1")
    first = v.at(1)
    assert isinstance(first, RevisionView)
    assert (first.revision, first.variant, first.base_revision) == (1, "v", store.head)
    assert first.snapshot().revision == store.head
    assert (first.value("t.b"), first.tables()) == (20, ["t", "u"])
    assert v.at(4).value("w.k") == 31  # the variant as it is
    with pytest.raises(ModelError, match="read-only"):
        first.set("t.a", "9")
    for wrong in (0, 5):
        with pytest.raises(ModelError, match="no revision"):
            v.at(wrong)
    with pytest.raises(ModelError, match=r"Store\.at"):
        v.at("v1")  # type: ignore[arg-type]


@STEP_7
@pytest.mark.req("REQ-OVL-014", "REQ-OVL-010")
def test_variant_at_reads_over_the_base_it_was_made_over(base: Store) -> None:
    v = base.create_variant("v")
    v.set("u.x", "t.b + 100")
    made = base.head
    pinned = base.create_variant("pinned", track=made or 0)
    pinned.set("t.a", "2")
    base.set("t.a", "3")
    assert v.value("u.x") == 130  # it follows the head
    old = v.at(1)
    assert (old.base_revision, old.value("u.x")) == (made, 110)
    v.set("t.a", "5")
    assert v.at(2).base_revision == v.log()[0].base == base.head
    assert pinned.at(1).base_revision == made
    assert pinned.at(1).value("t.b") == 20


@STEP_7
@pytest.mark.req("REQ-OVL-014", "REQ-OVL-011")
def test_variant_at_shows_what_the_variant_showed(tmp_path: Path) -> None:
    """Each revision, rebuilt from the history of a store opened afresh, shows what the
    variant showed when it was made: overrides set, released and deleted."""
    path = tmp_path / "p.sqlite3"
    v = fill(Store.open(path)).create_variant("v")
    steps: list[Callable[[], object]] = [
        lambda: v.set("t.a", "2"),
        lambda: v.set("u.y", "x * 2"),
        lambda: v.create_table("w", description="mine"),
        lambda: v.set_table_description("u", "described"),
        lambda: v.reset("t.a"),
        lambda: v.delete_table("u"),
        lambda: v.reset_table("u"),
        lambda: v.delete("t.b"),
    ]
    shown = []
    for step in steps:
        step()
        shown.append((v.tables(), v.snapshot().by_ref()))
    fresh = Store.open(path).variant("v")
    assert fresh.head == len(steps)
    for n, (tables, values) in enumerate(shown, start=1):
        old = fresh.at(n)
        assert (old.tables(), old.snapshot().by_ref()) == (tables, values)


@STEP_7
@pytest.mark.req("REQ-OVL-014")
def test_jsonfile_keeps_no_old_revision_of_a_variant(tmp_path: Path) -> None:
    v = fill(Store.open(tmp_path / "p.cvstore")).create_variant("v")
    v.set("t.a", "2")
    with pytest.raises(ModelError, match="no history"):
        v.at(1)


@STEP_7
@pytest.mark.req("REQ-SEM-007")
def test_variant_at_warns_when_its_semantics_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    fill(Store.open(path)).create_variant("v").set("t.a", "2")
    monkeypatch.setattr("cosmovars.semantics.ENGINE_SEMANTICS", 999)
    with pytest.warns(SemanticsUnavailableWarning):
        store = Store.open(path)
    with pytest.warns(SemanticsUnavailableWarning, match="r1 of the variant 'v'"):
        assert store.variant("v").at(1).value("t.b") == 20


@STEP_7
@pytest.mark.req("REQ-VER-003", "REQ-VER-007")
@pytest.mark.parametrize("name", ALL)
def test_tag_a_variant(tmp_path: Path, name: str) -> None:
    store = fill(opened(tmp_path, name))
    v = store.create_variant("light")
    v.set("t.a", "2")
    head = store.head
    tag = v.tag("light-v1", message="PDR", author="ana")
    assert (tag.variant, tag.revision, tag.base) == ("light", 1, head)
    assert (tag.message, tag.author) == ("PDR", "ana")
    assert tag.values[Ref.parse("t.b")].value == 20
    assert (tag.semantics, tag.package_version) == (current_semantics(), cosmovars.__version__)
    assert (store.head, v.head) == (head, 1)  # a tag is no revision
    v.set("t.a", "3")
    store.set("t.a", "5")
    again = store if name == "memory" else Store.open(tmp_path / name)
    assert again.tags()["light-v1"] == tag
    view = again.at("light-v1")
    assert (view.tag, view.variant, view.revision, view.base_revision) == (
        "light-v1",
        "light",
        1,
        head,
    )
    assert view.snapshot().revision == head
    assert (view.value("t.b"), view.parameter("t.a").expression) == (20, "2")
    assert (again.value("t.b"), again.variant("light").value("t.b")) == (50, 30)


@STEP_7
@pytest.mark.req("REQ-VER-003")
def test_jsonfile_keeps_the_definitions_of_a_tag_of_a_variant(tmp_path: Path) -> None:
    path = tmp_path / "p.cvstore"
    store = fill(Store.open(path))
    v = store.create_variant("light")
    v.set("t.a", "2")
    v.tag("light-v1")
    data = json.loads((path / "tags" / "light-v1.json").read_text(encoding="utf-8"))
    assert (data["variant"], data["revision"], data["base"]) == ("light", 1, store.head)
    assert data["definitions"]["tables"]["t"]["parameters"]["a"]["expression"] == "2"
    with pytest.raises(ModelError, match="not available"):
        store.at(1)  # r1 of the main line, not the revision of the variant


@STEP_7
@pytest.mark.req("REQ-VER-003")
def test_tags_of_variants_share_the_namespace(base: Store) -> None:
    v = base.create_variant("light")
    v.set("t.a", "2")
    base.tag("v1")
    with pytest.raises(ModelError, match="exists"):
        v.tag("V1")
    v.tag("light-v1")
    with pytest.raises(ModelError, match="exists"):
        base.tag("Light-V1")
    for wrong in ("head", "r3", "a b"):
        with pytest.raises(ModelError, match="invalid"):
            v.tag(wrong)
    assert list(base.tags()) == ["light-v1", "v1"]
    assert [t.variant for t in base.tags().values()] == ["light", None]


@STEP_7
@pytest.mark.req("REQ-VER-003", "REQ-VER-004")
def test_diff_between_scenarios(base: Store) -> None:
    base.tag("v1")
    v = base.create_variant("light")
    v.set("t.a", "2")
    v.tag("light-v1")
    diff = base.diff("v1", "light-v1")
    assert set(diff.definitions) == {"t.a"}
    assert diff.values["t.b"] == (10, 20)


@STEP_7
@pytest.mark.req("REQ-VER-007")
def test_a_tag_freezes_what_the_variant_reads_now(base: Store) -> None:
    v = base.create_variant("light")
    v.set("u.x", "t.b + 100")
    base.set("t.a", "3")
    tag = v.tag("now")
    assert (tag.revision, tag.base) == (1, base.head)
    assert base.at("now").value("u.x") == 130
    assert v.at(1).value("u.x") == 110  # the revision, over the base it was made over


@STEP_7
@pytest.mark.req("REQ-OVL-010")
def test_no_variant_is_pinned_to_a_tag_of_a_variant(base: Store) -> None:
    v = base.create_variant("light")
    v.set("t.a", "2")
    v.tag("light-v1")
    with pytest.raises(ModelError, match="main line"):
        base.create_variant("other", track="light-v1")
    assert base.variants() == ["light"]


@STEP_7
@pytest.mark.req("REQ-VER-003", "REQ-OVL-014")
def test_archived_variants_can_be_read_and_tagged_but_not_empty_ones(base: Store) -> None:
    v = base.create_variant("light")
    v.set("t.a", "2")
    v.archive()
    assert v.at(1).value("t.b") == 20
    assert v.tag("final").variant == "light"
    with pytest.raises(ModelError, match="no revision to tag"):
        base.create_variant("empty").tag("e1")
    with base.transaction(), pytest.raises(ModelError, match="transaction"):
        base.create_variant("other").tag("t1")


@STEP_7
@pytest.mark.req("REQ-SEM-007")
def test_adopting_a_semantics_checks_the_tags_of_variants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    store = fill(Store.open(path))
    v = store.create_variant("light")
    v.set("t.g", "const.g0")
    v.tag("light-v1")
    g0 = native.CONSTANTS["g0"]
    monkeypatch.setitem(native.CONSTANTS, "g0", (10.0, g0[1]))
    with pytest.warns(SemanticsUnavailableWarning):
        again = Store.open(path)
    report = again.adopt_semantics(current_semantics())
    assert report.tags == {"light-v1": {"t.g": (g0[0], 10.0)}}
