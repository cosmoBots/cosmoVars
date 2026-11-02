"""Canonical file backend: one directory per store, one JSON file per table (ADR-0009).

```text
proyA.cvstore/
├── store.json            header (ADR-0016)
├── tables/<table>.json   and tables/<namespace>/<table>.json
├── mounts/<name>.json    pinned reference + copied definitions + overrides
├── variants/<name>.json  variant overlay
└── tags/<name>.json      revision + frozen values + semantics
```

No internal history: users version these files with git. The compare-and-swap head is
a fingerprint of the content loaded; writes use a lock file and atomic renames.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from cosmovars._planned import planned
from cosmovars.backends.base import Revision, StoreState, Tag


class JsonFileBackend:
    """Directory-based JSON backend."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> StoreState:
        planned("M2", "JsonFileBackend.load")

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        planned("M2", "JsonFileBackend.append_revision")

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        return ()  # history lives in the user's git repository

    def read(self, revision: int) -> StoreState:
        planned("M2", "JsonFileBackend.read")

    def save_tag(self, tag: Tag) -> None:
        planned("M4", "JsonFileBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "JsonFileBackend.tags")
