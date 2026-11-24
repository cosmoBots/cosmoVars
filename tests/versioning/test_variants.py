"""Persistent variants (ADR-0007)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from cosmovars import (
    ConflictError,
    HeadMovedError,
    LockedParameterError,
    ModelError,
    SemanticsUnavailableWarning,
    Store,
    StrictCommitError,
    Variant,
    current_semantics,
)
from cosmovars.backends import Entity, OperationKind
from cosmovars.model import Ref, split_table

pytestmark = pytest.mark.milestone("M4")
STEP_4 = pytest.mark.milestone("M4", step=4)
STEP_5 = pytest.mark.milestone("M4", step=5)
STEP_6 = pytest.mark.milestone("M4", step=6)
PERSISTENT = ["p.sqlite3", "p.cvstore"]
ALL = ["memory", *PERSISTENT]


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
    store.create_variant("track", author="ana").set("t.a", "2")
    store.create_variant("pin", track=store.head or 0).set("u.x", "t.b + 100")
    store.create_variant("tag", track="v1")
    store.set("t.a", "3")
    again = Store.open(path)
    assert again.variants() == ["pin", "tag", "track"]
    track, pin = again.variant("track"), again.variant("pin")
    assert (track.author, track.head, track.value("t.b")) == ("ana", 1, 20)
    assert (pin.track, pin.value("u.x"), pin.value("t.a")) == (5, 110, 1)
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


@STEP_4
def test_jsonfile_pins_only_the_head_or_a_tagged_revision(tmp_path: Path) -> None:
    store = fill(Store.open(tmp_path / "p.cvstore"))
    with pytest.raises(ModelError, match="not available"):
        store.create_variant("old", track=2)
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


# --- later steps ------------------------------------------------------------------------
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
