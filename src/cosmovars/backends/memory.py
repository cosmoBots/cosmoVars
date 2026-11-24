"""In-memory backend with history (tests, scripts, undo within a script)."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence

from cosmovars._planned import planned
from cosmovars.backends.base import Revision, StoreState, Tag, apply_changes
from cosmovars.errors import HeadMovedError, ModelError
from cosmovars.semantics import StoreHeader


class MemoryBackend:
    """Keeps the whole history in memory. Default backend of ``Store()``.

    It keeps no full states: :meth:`read` replays the history from the start, which in
    memory costs far less than evaluating the revision read (a few milliseconds for
    thousands of revisions).
    """

    def __init__(self) -> None:
        self._header = StoreHeader()
        self._revisions: list[Revision] = []
        self._tags: dict[str, Tag] = {}  # by folded name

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
        self._header = dataclasses.replace(self._header, semantics=revision.semantics)

    def revisions(self, since: int | None = None, until: int | None = None) -> Sequence[Revision]:
        """History in ``(since, until]``, oldest first. Revision ids are 1, 2, 3…"""
        return tuple(self._revisions[since or 0 : until])

    def read(self, revision: int) -> StoreState:
        """Definitions at ``revision``: the history replayed from the start."""
        if not self._revisions or not 1 <= revision <= self._revisions[-1].id:
            raise ModelError(f"no revision r{revision}")
        changes = [c for entry in self._revisions[:revision] for c in entry.changes]
        semantics = self._revisions[revision - 1].semantics
        header = dataclasses.replace(self._header, semantics=semantics)
        return apply_changes(StoreState(header, None, {}), changes, revision)[0]

    def save_tag(self, tag: Tag) -> None:
        """Keep a new tag; one of the same name, ignoring case, raises ModelError."""
        existing = self._tags.setdefault(tag.name.casefold(), tag)
        if existing is not tag:
            raise ModelError(f"tag {existing.name!r} exists")

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name."""
        return {tag.name: tag for tag in self._tags.values()}
