"""In-memory backend with history (tests, scripts, undo within a script)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from cosmovars._planned import planned
from cosmovars.backends.base import (
    CHECKPOINT_INTERVAL,
    Revision,
    StoreState,
    Tag,
    apply_changes,
)
from cosmovars.errors import HeadMovedError, ModelError
from cosmovars.semantics import StoreHeader


class MemoryBackend:
    """Keeps the whole history in memory. Default backend of ``Store()``.

    Every :data:`~cosmovars.backends.base.CHECKPOINT_INTERVAL` revisions it also keeps the
    full definitions, so :meth:`read` applies at most that many revisions. They share the
    immutable :class:`~cosmovars.model.Parameter` objects with the store: a checkpoint
    costs the dictionaries, not the definitions.
    """

    def __init__(self) -> None:
        self._header = StoreHeader()
        self._revisions: list[Revision] = []
        self._checkpoints: dict[int, StoreState] = {}

    def load(self) -> StoreState:
        """The state to start from: an in-memory store always starts empty."""
        head = self._revisions[-1].id if self._revisions else None
        if head is not None:
            planned("M4", "MemoryBackend.load of a store with history")
        return StoreState(header=self._header, head=head, tables={})

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Append to the log if the head is the expected one (compare-and-swap)."""
        actual = self._revisions[-1].id if self._revisions else None
        if actual != expected_head:
            raise HeadMovedError(expected_head, actual)
        self._revisions.append(revision)
        if revision.id % CHECKPOINT_INTERVAL == 0:
            self._checkpoints[revision.id] = self.read(revision.id)

    def revisions(self, since: int | None = None, until: int | None = None) -> Sequence[Revision]:
        """History in ``(since, until]``, oldest first. Revision ids are 1, 2, 3…"""
        return tuple(self._revisions[since or 0 : until])

    def read(self, revision: int) -> StoreState:
        """Definitions at ``revision``: the closest full state before it, moved forward."""
        if not self._revisions or not 1 <= revision <= self._revisions[-1].id:
            raise ModelError(f"no revision r{revision}")
        start = max((c for c in self._checkpoints if c <= revision), default=0)
        state = self._checkpoints[start] if start else StoreState(self._header, None, {})
        changes = [c for entry in self._revisions[start:revision] for c in entry.changes]
        return apply_changes(state, changes, revision)[0]

    def save_tag(self, tag: Tag) -> None:
        planned("M4", "MemoryBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "MemoryBackend.tags")
