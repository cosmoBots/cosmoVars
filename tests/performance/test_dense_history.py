"""Budgets of the history on a dense store (ADR-0008, REQ-VER-008).

Run with ``uv run pytest -m perf``. Reading a revision rebuilds its definitions from the
closest full state and evaluates them: the rebuild is bounded by changes, which is
deterministic, and the evaluation by time per parameter, like building the store.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from cosmovars import Store
from cosmovars.backends import sqlite as sqlite_backend
from cosmovars.backends.base import Change, StoreState, apply_changes
from tests.performance.workloads import WORKLOADS, Workload

pytestmark = [pytest.mark.perf, pytest.mark.milestone("M4", step=1)]

#: Reading a revision is a full evaluation: the REQ-NFR-006 rate (0.25 ms per parameter),
#: doubled for the rebuild and the units this store converts.
AT_PER_PARAM_S = 0.5e-3


def build(w: Workload, path: Path) -> Store:
    store = Store.open(path)
    with store.transaction():
        w.build(store)
    return store


def write(store: Store, w: Workload, i: int) -> None:
    leaf = w.leaf
    expression = leaf.expression if i % 2 else f"({leaf.expression}) * 1"
    store.set(leaf.ref, expression, unit=leaf.unit, tolerance=leaf.tolerance)


@pytest.mark.req("REQ-VER-008")
def test_reading_a_revision_replays_about_one_state_of_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Small revisions over a store: checkpoints come every ``params`` changes, and a read
    replays at most that many, from the checkpoint before or from the head."""
    w: Workload = WORKLOADS["dense-small"]()
    params = len(w.params)
    monkeypatch.setattr(sqlite_backend, "CHECKPOINT_MIN_CHANGES", 0)  # threshold = params
    store = build(w, tmp_path / "s.sqlite3")
    last = w.params[-5:]
    for i in range((2 * params + params // 2) // len(last)):
        with store.transaction():  # one revision, five changes
            for p in last:
                expression = p.expression if i % 2 else f"({p.expression}) * 1"
                store.set(p.ref, expression, unit=p.unit, tolerance=p.tolerance)
    replayed: list[int] = []

    def spy(state: StoreState, changes: Sequence[Change], *args: Any, **kw: Any) -> Any:
        replayed.append(len(changes))
        return apply_changes(state, changes, *args, **kw)

    monkeypatch.setattr("cosmovars.backends.sqlite.apply_changes", spy)
    head = store.head or 0
    for revision in range(2, head, 5):
        store.backend.read(revision)
    assert max(replayed) <= params
    with sqlite3.connect(tmp_path / "s.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0] == 3


@pytest.mark.req("REQ-VER-008")
def test_checkpoints_at_most_double_the_history(tmp_path: Path) -> None:
    """A checkpoint holds the whole store, and comes only after as many changes as the
    store has parameters, each holding at least one definition: about as many bytes."""
    w: Workload = WORKLOADS["dense-design"]()
    store = build(w, tmp_path / "s.sqlite3")  # one revision, a checkpoint
    for i in range(20):
        write(store, w, i)
    with sqlite3.connect(tmp_path / "s.sqlite3") as db:
        count, states, history = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(LENGTH(state)), 0), "
            "(SELECT SUM(COALESCE(LENGTH(before), 0) + COALESCE(LENGTH(after), 0)) "
            "FROM changes) FROM checkpoints"
        ).fetchone()
    assert count == 1
    assert states <= 1.25 * history  # 1.10 on 2026-11-23: JSON of the tables around them


@pytest.mark.timing
@pytest.mark.req("REQ-VER-002", "REQ-NFR-006")
def test_reading_a_revision_costs_an_evaluation(tmp_path: Path) -> None:
    w: Workload = WORKLOADS["dense-design"]()
    store = build(w, tmp_path / "s.sqlite3")
    first = store.head or 0
    for i in range(20):
        write(store, w, i)
    best = float("inf")
    for revision in (first, (store.head or 0) - 1):
        start = time.perf_counter()
        store.at(revision).snapshot()
        best = min(best, time.perf_counter() - start)
    assert best < AT_PER_PARAM_S * len(w.params)
