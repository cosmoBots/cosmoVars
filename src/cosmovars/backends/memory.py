"""In-memory backend with history (tests, scripts, undo within a script)."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence

from cosmovars._planned import planned
from cosmovars.backends.base import (
    Revision,
    StoreState,
    Tag,
    VariantRecord,
    apply_changes,
    archived_error,
    tag_state,
)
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
        self._variants: dict[str, VariantRecord] = {}  # by folded name
        self._variant_log: dict[str, list[Revision]] = {}  # by folded name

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

    def read_tag(self, name: str) -> StoreState:
        """Definitions of the tag ``name``, rebuilt from the history."""
        tag = self._tags.get(name.casefold())
        if tag is None or tag.name != name:
            raise ModelError(f"no tag {name!r}")
        return tag_state(self, tag)

    def create_variant(self, variant: VariantRecord, revision: Revision | None = None) -> None:
        """Keep a new variant with its first ``revision``, if any; one of the same name,
        ignoring case, raises ModelError."""
        existing = self._variants.setdefault(variant.name.casefold(), variant)
        if existing is not variant:
            raise ModelError(f"variant {existing.name!r} exists")
        self._variant_log[variant.name.casefold()] = [] if revision is None else [revision]

    def variants(self) -> Mapping[str, VariantRecord]:
        """All variants by name."""
        return {v.name: v for v in self._variants.values()}

    def append_variant_revision(
        self, name: str, expected_head: int | None, revision: Revision
    ) -> None:
        """Append to the variant's log if its head is the expected one."""
        key = name.casefold()
        variant = self._variants.get(key)
        if variant is None or variant.name != name:
            raise ModelError(f"no variant {name!r}")
        if variant.archived:
            raise archived_error(name)
        if variant.head != expected_head:
            raise HeadMovedError(expected_head, variant.head)
        overlay = variant.overlay.with_changes(revision.changes)
        self._variant_log[key].append(revision)
        self._variants[key] = dataclasses.replace(variant, head=revision.id, overlay=overlay)

    def archive_variant(self, name: str) -> None:
        """Mark the variant ``name`` archived."""
        key = name.casefold()
        variant = self._variants.get(key)
        if variant is None or variant.name != name:
            raise ModelError(f"no variant {name!r}")
        self._variants[key] = dataclasses.replace(variant, archived=True)

    def variant_revisions(
        self, name: str, since: int | None = None, until: int | None = None
    ) -> Sequence[Revision]:
        """History of the variant ``name`` in ``(since, until]``, oldest first."""
        if name not in self.variants():
            raise ModelError(f"no variant {name!r}")
        return tuple(self._variant_log[name.casefold()][since or 0 : until])
