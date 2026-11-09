"""In-memory backend with history (tests, scripts, undo within a script)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from cosmovars._planned import planned
from cosmovars.backends.base import Revision, StoreState, Tag
from cosmovars.errors import HeadMovedError
from cosmovars.semantics import StoreHeader


class MemoryBackend:
    """Keeps the whole history in memory. Default backend of ``Store()``."""

    def __init__(self) -> None:
        self._header = StoreHeader()
        self._revisions: list[Revision] = []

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

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        planned("M4", "MemoryBackend.revisions")

    def read(self, revision: int) -> StoreState:
        planned("M4", "MemoryBackend.read")

    def save_tag(self, tag: Tag) -> None:
        planned("M4", "MemoryBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "MemoryBackend.tags")
