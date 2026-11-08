"""Persistence contract shared by every backend (ADR-0008, ADR-0009, ADR-0016)."""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from cosmovars.model import Parameter, Ref, ResolvedValue, Table
from cosmovars.semantics import Semantics, StoreHeader


class ChangeKind(enum.StrEnum):
    """Kind of change recorded in a changeset."""

    SET = "set"
    DELETE = "delete"
    RENAME = "rename"
    LOCK = "lock"  # detail: {"locked": bool}
    CREATE_TABLE = "create_table"
    DELETE_TABLE = "delete_table"
    RENAME_TABLE = "rename_table"
    MOUNT = "mount"
    SEMANTICS = "semantics"
    DEFAULT_UNITS = "default_units"  # detail: {"before": (...), "after": (...)}, ADR-0018


@dataclass(frozen=True, slots=True)
class Change:
    """One change of a changeset: definitions before and after."""

    kind: ChangeKind
    ref: Ref | None = None
    before: Parameter | None = None
    after: Parameter | None = None
    detail: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Revision:
    """An immutable entry of the append-only history."""

    id: int
    parent: int | None
    author: str
    timestamp: datetime
    message: str
    semantics: Semantics
    changes: Sequence[Change]


@dataclass(frozen=True, slots=True)
class Tag:
    """Immutable name for a revision, with frozen values (REQ-VER-007)."""

    name: str
    revision: int
    variant: str | None
    values: Mapping[Ref, ResolvedValue]
    semantics: Semantics
    package_version: str


@dataclass(frozen=True, slots=True)
class StoreState:
    """Definitions of a store at one revision."""

    header: StoreHeader
    head: int | None
    tables: Mapping[tuple[str | None, str], Table]
    default_units: tuple[str, ...] = ()  # ADR-0018


class Backend(Protocol):
    """What the core needs from persistence. The DB is a durable log, not a
    concurrency coordinator: the core serialises commits (ADR-0006, ADR-0009)."""

    def load(self) -> StoreState:
        """Read the header and current definitions (migrating or refusing by format)."""
        ...

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Compare-and-swap: persist ``revision`` only if the persisted head is
        ``expected_head``; otherwise raise :class:`cosmovars.errors.HeadMovedError`."""
        ...

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        """History, oldest first (empty for backends without history)."""
        ...

    def read(self, revision: int) -> StoreState:
        """Definitions at ``revision`` (using periodic full states, REQ-VER-008)."""
        ...

    def save_tag(self, tag: Tag) -> None:
        """Persist an immutable tag."""
        ...

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name."""
        ...
