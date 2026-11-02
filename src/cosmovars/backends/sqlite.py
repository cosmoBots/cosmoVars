"""SQLite backend with full history (default for the service, ADR-0009).

WAL mode; compare-and-swap via ``BEGIN IMMEDIATE`` → read head → compare → insert →
update head → ``COMMIT``. Tables: ``meta``, ``revisions``, ``changes``, ``checkpoints``,
``tags``. Keep the file on a local volume, never on NFS/SMB.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from cosmovars._planned import planned
from cosmovars.backends.base import Revision, StoreState, Tag


class SQLiteBackend:
    """SQLite-based backend."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> StoreState:
        planned("M2", "SQLiteBackend.load")

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        planned("M2", "SQLiteBackend.append_revision")

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        planned("M4", "SQLiteBackend.revisions")

    def read(self, revision: int) -> StoreState:
        planned("M4", "SQLiteBackend.read")

    def save_tag(self, tag: Tag) -> None:
        planned("M4", "SQLiteBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "SQLiteBackend.tags")
