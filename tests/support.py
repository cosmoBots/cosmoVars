"""Constants shared by tests and conftest (importable as ``tests.support``)."""

from __future__ import annotations

import tomllib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from cosmovars import ErrorCode, ResolvedValue, Store
from cosmovars.backends import Change, Entity, Revision
from cosmovars.backends.memory import MemoryBackend

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT: dict[str, Any] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
MILESTONES = ("M0", "M1", "M2", "M3", "M4", "M5", "M6", "future")
CURRENT_MILESTONE: str = PYPROJECT["tool"]["cosmovars"]["current-milestone"]
#: Steps of the milestone after ``CURRENT_MILESTONE`` that are done (docs/testing.md).
CURRENT_STEP: int = PYPROJECT["tool"]["cosmovars"].get("current-step", 0)


def error_code(entry: ResolvedValue) -> ErrorCode | None:
    """The code of the error of a resolved value, ``None`` if it has none."""
    return None if entry.error is None else entry.error.code


def published(store: Store) -> dict[str, object]:
    """What a reader gets, with the definition and the value of ``t.a`` together."""
    return {
        "expression": store.parameter("t.a").expression,
        "value": store.value("t.a"),
        "tables": store.tables(),
        "names": store.table("t").names(),
        "head": store.head,
        "default_units": store.default_units(),
    }


class RecordingBackend(MemoryBackend):
    """An in-memory backend that keeps the revisions it receives, for tests to read."""

    def __init__(self) -> None:
        super().__init__()
        self.received: list[Revision] = []

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        super().append_revision(expected_head, revision)
        self.received.append(revision)


#: Definitions as the history sees them: entity -> key -> value (ADR-0008).
Definitions = dict[Entity, dict[Any, Any]]


def definitions(store: Store) -> Definitions:
    """The definitions of ``store`` as a revision describes them (descriptions left out:
    the store has no public reader for them, so tables map to ``""`` here)."""
    params = {key: store.parameter(str(key)) for key in store.snapshot().by_ref()}
    tables = {_table_key(name): "" for name in store.tables()}
    return {
        Entity.PARAMETER: params,
        Entity.TABLE: tables,
        Entity.SETTING: {"default_units": store.default_units()},
    }


def _table_key(name: str) -> tuple[str | None, str]:
    namespace, _, table = name.rpartition(".")
    return (namespace or None, table)


def apply_changes(state: Definitions, changes: Iterable[Change]) -> Definitions:
    """``state`` with ``changes`` applied, checking that each one starts from what it says."""
    result = {entity: dict(values) for entity, values in state.items()}
    for change in changes:
        values = result[change.entity]
        assert values.get(change.key) == change.before, f"{change} does not apply"
        if change.after is None:
            values.pop(change.key, None)
        else:
            values[change.key] = change.after
    return result


def inverse(changes: Sequence[Change]) -> list[Change]:
    """The changes that undo ``changes``: in reverse order, before and after swapped."""
    return [Change(c.entity, c.key, c.after, c.before) for c in reversed(changes)]
