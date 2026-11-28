"""Sessions: isolated editing and deterministic commits (ADR-0007)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ConflictError,
    LockedParameterError,
    ModelError,
    Session,
    Store,
    StrictCommitError,
)
from cosmovars.backends.base import Entity
from cosmovars.model import Ref
from cosmovars.overlay import Diff

pytestmark = pytest.mark.milestone("M3")


@pytest.fixture
def base(store: Store) -> Store:
    store.set("t.a", "1")
    store.set("t.b", "a * 10")
    store.set("t.c", "5")
    return store


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-OVL-001")
def test_session_is_isolated(base: Store) -> None:
    with base.session() as s:
        s.set("t.a", "2")
        assert s.value("t.b") == 20
        assert base.value("t.b") == 10


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-OVL-002")
def test_commit_publishes_and_discard_drops(base: Store) -> None:
    s = base.session()
    s.set("t.a", "3")
    s.commit("bump a")
    assert base.value("t.b") == 30
    with base.session() as s2:
        s2.set("t.a", "4")  # left without commit: discarded
    assert base.value("t.a") == 3


@pytest.mark.milestone("M3", step=2)
@pytest.mark.req("REQ-OVL-003", "REQ-OVL-008")
def test_conflict_is_detected_and_fails_by_default(base: Store) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.a", "3")
    s1.commit()
    assert [c.ref for c in s2.conflicts()] == ["t.a"]
    with pytest.raises(ConflictError):
        s2.commit()
    assert base.value("t.a") == 2


@pytest.mark.milestone("M3", step=2)
@pytest.mark.req("REQ-OVL-008")
@pytest.mark.parametrize(("policy", "expected"), [("ours", 3), ("theirs", 2)])
def test_on_conflict_policies(base: Store, policy: str, expected: int) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.a", "3")
    s1.commit()
    s2.commit(on_conflict=policy)  # type: ignore[arg-type]
    assert base.value("t.a") == expected


@pytest.mark.milestone("M3", step=2)
@pytest.mark.req("REQ-OVL-008")
def test_non_overlapping_changes_rebase_automatically(base: Store) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.c", "7")
    s1.commit()
    report = s2.commit()
    assert report.rebased
    assert (base.value("t.a"), base.value("t.c")) == (2, 7)


@pytest.mark.milestone("M3", step=2)
@pytest.mark.req("REQ-OVL-009")
def test_explicit_resolution_primitive(base: Store) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.a", "3")
    s1.commit()
    s2.apply({"t.a": "theirs"})
    s2.commit()
    assert base.value("t.a") == 2


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-OVL-004", "REQ-OVL-006")
def test_diff_contains_only_touched_definitions_and_affected_values(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    diff = s.diff()
    assert set(diff.definitions) == {"t.a"}
    assert diff.values == {"t.a": (1, 2), "t.b": (10, 20)}


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-DEP-009")
def test_strict_cycles_is_the_default(base: Store) -> None:
    s = base.session()
    s.set("t.a", "b")
    with pytest.raises(StrictCommitError):
        s.commit()
    s.commit(strict=False)
    assert base.snapshot()["t.a"].error is not None


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-DEP-009")
def test_commit_inherits_the_store_policy() -> None:
    lax = Store(strict=False)
    lax.create_table("t")
    lax.set("t.a", "1")
    s = lax.session()
    s.set("t.a", "b")
    s.set("t.b", "a")
    report = s.commit()  # store policy False: the cycle is accepted and reported
    assert set(report.new_errors) == {"t.a", "t.b"}


@pytest.mark.milestone("M3", step=1)
@pytest.mark.req("REQ-DEP-009")
def test_strict_true_rejects_any_new_error(base: Store) -> None:
    s = base.session()
    s.set("t.c", "1 / 0")
    with pytest.raises(StrictCommitError):
        s.commit(strict=True)
    report = s.commit()  # default policy only rejects cycles: reports it
    assert set(report.new_errors) == {"t.c"}


# --- step 1: a session over an unchanged head ---------------------------------------------
step1 = pytest.mark.milestone("M3", step=1)


@step1
@pytest.mark.req("REQ-OVL-001")
def test_writes_to_the_store_do_not_reach_an_open_session(base: Store) -> None:
    s = base.session()
    base.set("t.a", "2")
    assert s.value("t.b") == 10


@step1
@pytest.mark.req("REQ-OVL-002")
def test_commit_is_one_revision_with_message_author_and_operations(base: Store) -> None:
    head = base.head
    with base.session() as s:
        s.set("t.a", "2")
        s.set("t.c", "6")
        report = s.commit("two changes", author="alice")
    assert report.revision == base.head == head + 1  # type: ignore[operator]
    revision = base.backend._revisions[-1]  # type: ignore[attr-defined]
    assert (revision.message, revision.author) == ("two changes", "alice")
    assert [op.target for op in revision.operations] == ["t.a", "t.c"]
    assert [change.key for change in revision.changes] == [Ref.parse("t.a"), Ref.parse("t.c")]


@step1
@pytest.mark.req("REQ-OVL-002")
def test_changes_undone_in_the_session_publish_nothing(base: Store) -> None:
    head = base.head
    s = base.session()
    s.set("t.a", "2")
    s.set("t.a", "1")
    assert s.diff() == Diff()
    assert s.commit().revision == base.head == head


@step1
@pytest.mark.req("REQ-OVL-001")
def test_session_creates_renames_and_deletes_tables(base: Store) -> None:
    with base.session() as s:
        s.create_table("motor").set("par", "t.a * 2")
        s.rename_table("t", "u")
        assert s.value("motor.par") == 2
        assert base.tables() == ["t"]
        s.commit()
    assert base.tables() == ["motor", "u"]
    assert base.parameter("motor.par").expression == "u.a * 2"
    with base.session() as s:
        s.delete_table("motor")
        s.commit()
    assert base.tables() == ["u"]


@step1
@pytest.mark.req("REQ-OVL-002")
def test_a_rejected_commit_keeps_the_session_open(base: Store) -> None:
    s = base.session()
    s.set("t.a", "b")
    with pytest.raises(StrictCommitError):
        s.commit()
    assert s.diff().definitions.keys() == {"t.a"}
    assert base.value("t.a") == 1  # nothing of the rejected commit stayed in the store


@step1
def test_a_committed_or_discarded_session_is_closed(base: Store) -> None:
    s = base.session()
    s.commit()
    with pytest.raises(ModelError, match="closed"):
        s.value("t.a")
    s.discard()  # idempotent
    s2 = base.session()
    s2.discard()
    with pytest.raises(ModelError, match="closed"):
        s2.set("t.a", "2")


@step1
def test_session_values_belong_to_no_revision(base: Store) -> None:
    s = base.session()
    assert s.snapshot().revision == base.head
    s.set("t.a", "2")
    assert s.snapshot().revision is None
    assert base.snapshot().revision == base.head


@step1
def test_no_session_inside_a_transaction(base: Store) -> None:
    with base.transaction(), pytest.raises(ModelError, match="transaction"):
        base.session()


# --- step 2: commits after the head moved ------------------------------------------------
step2 = pytest.mark.milestone("M3", step=2)


@step2
@pytest.mark.req("REQ-OVL-008")
def test_the_rebased_commit_is_evaluated_on_the_head(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.set("t.b", "a * 100")  # another writer, after the session began
    assert s.conflicts() == []
    report = s.commit()
    assert report.rebased
    assert base.value("t.b") == 200


@step2
@pytest.mark.req("REQ-OVL-003")
def test_conflicts_are_computed_against_the_current_head(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    assert s.conflicts() == []
    base.set("t.a", "3")
    (conflict,) = s.conflicts()
    assert conflict.entity is Entity.PARAMETER
    assert (conflict.base.expression, conflict.ours.expression, conflict.theirs.expression) == (
        "1",
        "2",
        "3",
    )


@step2
@pytest.mark.req("REQ-OVL-003")
def test_the_same_change_on_both_sides_is_no_conflict(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.set("t.a", "2")
    head = base.head
    assert s.conflicts() == []
    report = s.commit()
    assert (report.rebased, report.revision, base.head) == (True, head, head)


@step2
@pytest.mark.req("REQ-OVL-009")
def test_resolving_as_ours_lasts_until_the_head_changes_again(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.set("t.a", "3")
    s.apply({"t.a": "ours"})
    assert s.conflicts() == []
    base.set("t.a", "4")
    assert [c.ref for c in s.conflicts()] == ["t.a"]
    s.apply({"t.a": "ours"})
    s.commit()
    assert base.value("t.a") == 2


@step2
@pytest.mark.req("REQ-OVL-009")
def test_resolving_as_theirs_shows_the_head_in_the_session(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.set("t.a", "3")
    s.apply({"t.a": "theirs"})
    assert s.value("t.b") == 30
    with pytest.raises(ModelError, match="no conflict"):
        s.apply({"t.c": "ours"})


@step2
@pytest.mark.req("REQ-OVL-003")
def test_deleting_a_table_the_head_changed_is_a_table_conflict(base: Store) -> None:
    def session_deleting_t() -> Session:
        s = base.session()
        s.delete_table("t")
        return s

    s = session_deleting_t()
    base.set("t.f", "4")
    (conflict,) = s.conflicts()
    assert (conflict.entity, conflict.ref, conflict.ours) == (Entity.TABLE, "t", None)
    with pytest.raises(ConflictError):
        s.commit()
    s.commit(on_conflict="theirs")
    assert base.find() == ["t.a", "t.b", "t.c", "t.f"]  # the table stays, untouched
    s = session_deleting_t()
    base.set("t.g", "5")
    s.commit(on_conflict="ours")
    assert base.tables() == []
    assert base.find() == []  # also what the head added


@step2
@pytest.mark.req("REQ-OVL-003")
def test_using_a_table_the_head_deleted_is_a_table_conflict(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.delete_table("t")
    (conflict,) = s.conflicts()  # covers t.a: not listed on its own
    assert (conflict.entity, conflict.ref, conflict.theirs) == (Entity.TABLE, "t", None)
    s.commit(on_conflict="ours")
    assert base.tables() == ["t"]
    assert base.find() == ["t.a"]  # the session's changes, not what it left untouched


@step2
def test_a_description_conflict_keeps_the_sessions_parameters(base: Store) -> None:
    s = base.session()
    s.set_table_description("t", "ours")
    s.set("t.a", "2")
    base.set_table_description("t", "theirs")
    assert [(c.entity, c.ref) for c in s.conflicts()] == [(Entity.TABLE, "t")]
    s.commit(on_conflict="theirs")
    assert (base.table_description("t"), base.value("t.a")) == ("theirs", 2)


@step2
def test_a_lock_placed_in_the_head_wins_over_ours(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    s.set("t.c", "6")
    base.lock("t.a")
    head = base.head
    with pytest.raises(LockedParameterError):
        s.commit(on_conflict="ours")
    assert (base.head, base.value("t.c")) == (head, 5)  # nothing was applied


@step2
@pytest.mark.req("REQ-OVL-008")
def test_a_rename_does_not_reach_references_added_in_the_head(base: Store) -> None:
    s = base.session()
    s.rename("t.c", "x")
    base.set("t.d", "c + 1")
    report = s.commit()
    assert set(report.new_errors) == {"t.d"}
    assert base.parameter("t.d").expression == "c + 1"


# --- step 3: what the commit report says ---------------------------------------------------
step3 = pytest.mark.milestone("M3", step=3)


@step3
@pytest.mark.req("REQ-OVL-008")
def test_the_report_lists_what_the_rebase_changed_from_what_the_session_saw(
    base: Store,
) -> None:
    s = base.session()
    s.set("t.a", "2")  # the session sees t.b = 20
    base.set("t.b", "a * 100")
    base.set("t.d", "7")  # unrelated to the session, but new to it
    report = s.commit()
    assert report.changed_values == {"t.b": (20, 200), "t.d": (None, 7)}


@step3
@pytest.mark.req("REQ-OVL-008")
def test_without_a_rebase_nothing_changed_from_what_the_session_saw(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    assert s.commit().changed_values == {}


@step3
@pytest.mark.req("REQ-OVL-008")
def test_the_report_shows_what_theirs_dropped(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    base.set("t.a", "3")
    report = s.commit(on_conflict="theirs")
    assert report.changed_values == {"t.a": (2, 3), "t.b": (20, 30)}


# --- step 5: a session evaluates lazily ----------------------------------------------------
step5 = pytest.mark.milestone("M3", step=5)


@step5
def test_session_writes_are_evaluated_together_on_the_next_read(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    s.set("t.c", "6")
    pending = s._writer()._overlay.pending  # type: ignore[attr-defined]
    assert set(map(str, pending)) == {"t.a", "t.c"}
    assert s.value("t.b") == 20  # what is read is always up to date
    assert not pending


@step5
def test_completing_literals_sees_definitions_not_evaluated_yet() -> None:
    store = Store(default_units=["mm"])
    store.create_table("t")
    store.set("t.a", "1[mm]")
    with store.session() as s:
        s.set("t.a", "2[m]")
        s.set("t.b", "a + 3")  # probes t.a, written but not evaluated
        assert s.parameter("t.b").expression == "a + 3[mm]"
        assert (s.value("t.b"), s.unit("t.b")) == (2.003, "m")
