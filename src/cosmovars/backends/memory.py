"""In-memory backend with history (tests, scripts, undo within a script)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from cosmovars._planned import planned
from cosmovars.backends.base import Revision, StoreState, Tag


class MemoryBackend:
    """Keeps the whole history in memory. Default backend of ``Store()``."""

    def load(self) -> StoreState:
        planned("M1", "MemoryBackend.load")

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        planned("M1", "MemoryBackend.append_revision")

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        planned("M4", "MemoryBackend.revisions")

    def read(self, revision: int) -> StoreState:
        planned("M4", "MemoryBackend.read")

    def save_tag(self, tag: Tag) -> None:
        planned("M4", "MemoryBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "MemoryBackend.tags")
