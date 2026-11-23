"""Thread safety: published snapshots, lock-free reads, serialised writes (ADR-0006)."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor, wait

import pytest

from cosmovars import ConflictError, ModelError, Store
from tests.support import published

# Direct writes (M1) already publish snapshots atomically under one write lock, so the
# requirements that do not involve sessions hold from M1; the session ones stay in M3.
pytestmark = pytest.mark.milestone("M3")

TIMEOUT = 5.0


@pytest.mark.req("REQ-CON-001")
@pytest.mark.milestone("M1")
def test_readers_never_see_partial_states(store: Store) -> None:
    store.set("t.a", "0")
    store.set("t.b", "a * 2")
    stop = threading.Event()
    torn: list[tuple[object, object]] = []

    def reader() -> None:
        while not stop.is_set():
            snap = store.snapshot()
            a, b = snap["t.a"].value, snap["t.b"].value
            if b != a * 2:
                torn.append((a, b))

    readers = [threading.Thread(target=reader) for _ in range(4)]
    for r in readers:
        r.start()
    for i in range(1, 200):
        store.set("t.a", str(i))
    stop.set()
    for r in readers:
        r.join(TIMEOUT)
    assert not torn


@pytest.mark.req("REQ-CON-001", "REQ-VER-005")
@pytest.mark.milestone("M1")
def test_readers_see_nothing_of_an_open_transaction(store: Store) -> None:
    """Definitions and values are published together, when the revision is appended."""
    store.set("t.a", "1")
    before = published(store)
    seen: dict[str, object] = {}

    def reader() -> None:
        seen.update(published(store))

    with store.transaction():
        store.set("t.a", "2")
        store.set("t.b", "a + 1")
        store.create_table("u")
        store.set_default_units(["mm"])
        thread = threading.Thread(target=reader)  # lock-free: it does not wait for us
        thread.start()
        thread.join(TIMEOUT)
        assert seen == before
        # The writer reads the same published state, never a mix of old and new.
        assert published(store) == before
        with pytest.raises(ModelError):
            store.parameter("t.b")
    assert published(store) == {
        "expression": "2",
        "value": 2,
        "tables": ["t", "u"],
        "names": ["a", "b"],
        "head": before["head"] + 1,  # type: ignore[operator]
        "default_units": ("mm",),
    }
    assert store.value("t.b") == 3


@pytest.mark.req("REQ-CON-002")
@pytest.mark.milestone("M1")
def test_reads_do_not_wait_for_the_write_lock(store: Store) -> None:
    store.set("t.a", "1")
    with store._lock, ThreadPoolExecutor(1) as pool:  # a writer holds the lock
        assert pool.submit(lambda: store.value("t.a")).result(TIMEOUT) == 1


@pytest.mark.req("REQ-CON-004")
@pytest.mark.milestone("M3", step=1)
def test_session_evaluation_does_not_take_the_store_lock(store: Store) -> None:
    store.set("t.a", "1")
    session = store.session()
    session.set("t.a", "2")
    with store._lock, ThreadPoolExecutor(1) as pool:
        assert pool.submit(lambda: session.value("t.a")).result(TIMEOUT) == 2


@pytest.mark.req("REQ-CON-003")
@pytest.mark.milestone("M1")
def test_concurrent_writers_lose_no_updates(store: Store) -> None:
    def write(i: int) -> None:
        store.set(f"t.p{i}", str(i))

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(write, range(100)))
    assert sum(store.value(f"t.p{i}") for i in range(100)) == sum(range(100))


@pytest.mark.milestone("M3", step=2)
@pytest.mark.req("REQ-CON-003", "REQ-OVL-003")
def test_concurrent_commits_succeed_or_conflict(store: Store) -> None:
    store.set("t.n", "0")

    def bump(i: int) -> bool:
        with store.session() as s:
            s.set("t.n", str(i))
            try:
                s.commit()
            except ConflictError:
                return False
            return True

    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(bump, range(1, 33)))
    assert any(results)
    assert store.value("t.n") in range(1, 33)


# --- sessions (M3 step 4) ----------------------------------------------------------------
step4 = pytest.mark.milestone("M3", step=4)


@step4
@pytest.mark.req("REQ-CON-004")
def test_session_writes_do_not_take_the_store_lock(store: Store) -> None:
    store.set("t.a", "1")
    store.set("t.b", "a * 2")
    session = store.session()
    with store._lock, ThreadPoolExecutor(1) as pool:
        pool.submit(lambda: session.set("t.a", "2")).result(TIMEOUT)
    assert session.value("t.b") == 4


@step4
@pytest.mark.req("REQ-CON-001")
def test_readers_never_see_half_a_session_commit(store: Store) -> None:
    store.set("t.x", "0")
    store.set("t.y", "0")
    stop = threading.Event()
    torn: list[tuple[object, object]] = []

    def reader() -> None:
        while not stop.is_set():
            snap = store.snapshot()
            x, y = snap["t.x"].value, snap["t.y"].value
            if x != y:
                torn.append((x, y))

    readers = [threading.Thread(target=reader) for _ in range(4)]
    for r in readers:
        r.start()
    for i in range(1, 100):
        with store.session() as s:
            s.set("t.x", str(i))
            s.set("t.y", str(i))
            s.commit()
    stop.set()
    for r in readers:
        r.join(TIMEOUT)
    assert torn == []


@step4
@pytest.mark.req("REQ-CON-003")
def test_parallel_commits_of_different_parameters_all_land(store: Store) -> None:
    def write(i: int) -> None:
        with store.session() as s:
            s.set(f"t.p{i}", str(i))
            s.commit()

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(write, range(32)))
    assert [store.value(f"t.p{i}") for i in range(32)] == list(range(32))


@step4
@pytest.mark.req("REQ-CON-003")
def test_parallel_commits_with_ours_keep_the_last_one(store: Store) -> None:
    store.set("t.n", "0")

    def write(i: int) -> tuple[int, int]:
        with store.session() as s:
            s.set("t.n", str(i))
            report = s.commit(on_conflict="ours")
        assert report.revision is not None
        return report.revision, i

    with ThreadPoolExecutor(8) as pool:
        commits = list(pool.map(write, range(1, 33)))
    assert len({revision for revision, _ in commits}) == 32  # every one published
    assert store.value("t.n") == max(commits)[1]


@step4
@pytest.mark.req("REQ-CON-001")
def test_a_session_written_while_another_thread_commits_it_loses_nothing(
    store: Store,
) -> None:
    session = store.session()
    started = threading.Event()
    written: dict[str, int] = {}

    def writer() -> None:
        for i in range(10_000):
            ref = f"t.w{i % 20}"
            try:
                session.set(ref, str(i))
            except ModelError:  # closed by the commit
                return
            written[ref] = i
            started.set()

    thread = threading.Thread(target=writer)
    thread.start()
    assert started.wait(TIMEOUT)
    session.commit()
    thread.join(TIMEOUT)
    # Every write either happened before the commit, and is in it, or was refused.
    assert {ref: store.value(ref) for ref in written} == written
    assert sorted(store.find()) == sorted(written)


@step4
def test_opening_a_session_waits_for_a_transaction_of_another_thread(store: Store) -> None:
    store.set("t.a", "1")
    inside, release = threading.Event(), threading.Event()

    def transaction() -> None:
        with store.transaction():
            store.set("t.a", "5")
            inside.set()
            release.wait(TIMEOUT)

    thread = threading.Thread(target=transaction)
    thread.start()
    assert inside.wait(TIMEOUT)
    with ThreadPoolExecutor(1) as pool:
        opening = pool.submit(store.session)
        assert not wait([opening], timeout=0.2).done  # still waiting for the lock
        release.set()
        session = opening.result(TIMEOUT)
    thread.join(TIMEOUT)
    assert session.value("t.a") == 5
