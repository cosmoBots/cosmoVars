"""Persistence contract shared by every backend (ADR-0008, ADR-0009, ADR-0016)."""

from __future__ import annotations

import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from cosmovars.model import Ref, ResolvedValue, Table
from cosmovars.semantics import Semantics, StoreHeader

#: A table: ``(namespace, name)``, ``None`` for the root namespace.
TableKey = tuple[str | None, str]


class Entity(enum.StrEnum):
    """What a :class:`Change` is about, and what its ``key``, ``before`` and ``after`` hold."""

    PARAMETER = "parameter"  # key: Ref; before/after: Parameter
    TABLE = "table"  # key: TableKey; before/after: the description (str)
    SETTING = "setting"  # key: the setting name ("default_units"); before/after: its value


@dataclass(frozen=True, slots=True)
class Change:
    """One entity of a revision, before and after (ADR-0008).

    ``None`` means "does not exist": ``before=None`` is a creation and ``after=None`` a
    removal. The changes of a revision are its net difference of state, so applying them
    to the definitions of the parent gives those of the revision, without the engine, and
    swapping ``before`` and ``after`` undoes them.
    """

    entity: Entity
    key: Ref | TableKey | str
    before: Any
    after: Any


class OperationKind(enum.StrEnum):
    """What was asked for, as recorded in :attr:`Revision.operations`."""

    SET = "set"
    DELETE = "delete"
    RENAME = "rename"  # detail: {"to": new reference}
    LOCK = "lock"
    UNLOCK = "unlock"
    CREATE_TABLE = "create_table"
    DELETE_TABLE = "delete_table"
    RENAME_TABLE = "rename_table"  # detail: {"to": new table}
    SET_TABLE_DESCRIPTION = "set_table_description"
    DEFAULT_UNITS = "default_units"  # ADR-0018
    MOUNT = "mount"
    SEMANTICS = "semantics"


@dataclass(frozen=True, slots=True)
class Operation:
    """An operation the user asked for, for the history (``log``, UI). Informative only:
    nothing rebuilds, undoes or compares revisions from it; :attr:`Revision.changes` does."""

    kind: OperationKind
    target: str = ""
    detail: Mapping[str, str] = field(default_factory=dict)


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
    operations: Sequence[Operation] = ()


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
