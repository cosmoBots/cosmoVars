"""Sessions: isolated editing and deterministic commits (ADR-0007)."""

from __future__ import annotations

import pytest

from cosmovars import ConflictError, Store, StrictCommitError

pytestmark = pytest.mark.milestone("M3")


@pytest.fixture
def base(store: Store) -> Store:
    store.set("t.a", "1")
    store.set("t.b", "a * 10")
    store.set("t.c", "5")
    return store


@pytest.mark.req("REQ-OVL-001")
def test_session_is_isolated(base: Store) -> None:
    with base.session() as s:
        s.set("t.a", "2")
        assert s.value("t.b") == 20
        assert base.value("t.b") == 10


@pytest.mark.req("REQ-OVL-002")
def test_commit_publishes_and_discard_drops(base: Store) -> None:
    s = base.session()
    s.set("t.a", "3")
    s.commit("bump a")
    assert base.value("t.b") == 30
    with base.session() as s2:
        s2.set("t.a", "4")  # left without commit: discarded
    assert base.value("t.a") == 3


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


@pytest.mark.req("REQ-OVL-008")
@pytest.mark.parametrize(("policy", "expected"), [("ours", 3), ("theirs", 2)])
def test_on_conflict_policies(base: Store, policy: str, expected: int) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.a", "3")
    s1.commit()
    s2.commit(on_conflict=policy)  # type: ignore[arg-type]
    assert base.value("t.a") == expected


@pytest.mark.req("REQ-OVL-008")
def test_non_overlapping_changes_rebase_automatically(base: Store) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.c", "7")
    s1.commit()
    report = s2.commit()
    assert report.rebased
    assert (base.value("t.a"), base.value("t.c")) == (2, 7)


@pytest.mark.req("REQ-OVL-009")
def test_explicit_resolution_primitive(base: Store) -> None:
    s1, s2 = base.session(), base.session()
    s1.set("t.a", "2")
    s2.set("t.a", "3")
    s1.commit()
    s2.apply({"t.a": "theirs"})
    s2.commit()
    assert base.value("t.a") == 2


@pytest.mark.req("REQ-OVL-004", "REQ-OVL-006")
def test_diff_contains_only_touched_definitions_and_affected_values(base: Store) -> None:
    s = base.session()
    s.set("t.a", "2")
    diff = s.diff()
    assert set(diff.definitions) == {"t.a"}
    assert diff.values == {"t.a": (1, 2), "t.b": (10, 20)}


@pytest.mark.req("REQ-OVL-007")
def test_direct_writes_are_implicit_commits(base: Store) -> None:
    head = base.head
    assert head is not None
    base.set("t.c", "6")
    assert base.head == head + 1


@pytest.mark.req("REQ-DEP-009")
def test_strict_cycles_is_the_default(base: Store) -> None:
    s = base.session()
    s.set("t.a", "b")
    with pytest.raises(StrictCommitError):
        s.commit()
    s.commit(strict=False)
    assert base.snapshot()["t.a"].error is not None


@pytest.mark.req("REQ-DEP-009")
def test_commit_inherits_the_store_policy() -> None:
    lax = Store(strict=False)
    lax.create_table("t")
    lax.set("t.a", "1")
    s = lax.session()
    s.set("t.a", "b")
    s.set("t.b", "a")
    report = s.commit()  # store policy False: the cycle is accepted with a warning
    assert report.warnings


@pytest.mark.req("REQ-DEP-009")
def test_strict_true_rejects_any_new_error(base: Store) -> None:
    s = base.session()
    s.set("t.c", "1 / 0")
    with pytest.raises(StrictCommitError):
        s.commit(strict=True)
    report = s.commit()  # default policy only rejects cycles: warns
    assert report.warnings
