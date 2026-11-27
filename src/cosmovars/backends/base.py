"""Persistence contract shared by every backend."""
# Design: ADR-0008, ADR-0009, ADR-0016.

from __future__ import annotations

import dataclasses
import enum
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from cosmovars.errors import ModelError
from cosmovars.model import Parameter, Ref, ResolvedValue, Table
from cosmovars.model import TableKey as TableKey  # re-exported for the backends
from cosmovars.semantics import Semantics, StoreHeader


class Entity(enum.StrEnum):
    """What a :class:`Change` is about, and what its ``key``, ``before`` and ``after`` hold.

    A table is keyed by ``(path, name)``: the tuple of its namespaces (``()`` for the
    root) and its name. ``OVERRIDE`` and ``MOUNT`` come from mounts and variants, and are
    as experimental as they are.
    """

    # Design: ADR-0008, ADR-0015, ADR-0016.

    #: A parameter: ``key`` is its :class:`~cosmovars.Ref`; ``before`` and ``after`` its
    #: :class:`~cosmovars.Parameter`.
    PARAMETER = "parameter"
    #: A table: ``key`` is ``(path, name)``; ``before`` and ``after`` its description.
    TABLE = "table"
    #: A setting of the store: ``key`` is its name, ``"default_units"`` (a tuple of units)
    #: or ``"semantics"`` (a :class:`~cosmovars.Semantics`); ``before`` and ``after`` its
    #: value.
    SETTING = "setting"
    #: An override of something the line does not own: on the main line, the host's
    #: override of a mounted parameter (``key``: a :class:`~cosmovars.Ref`); in a variant,
    #: the release of one of its changes (``key``: a :class:`~cosmovars.Ref` or a table,
    #: ``after``: ``None``). ``before`` and ``after`` as for a parameter or a table.
    OVERRIDE = "override"
    #: A mount: ``key`` is its name; ``before`` and ``after`` what it follows, ``None`` for
    #: none. The copy of its source changes as ``PARAMETER`` and ``TABLE`` changes.
    MOUNT = "mount"


@dataclass(frozen=True, slots=True)
class Change:
    """One entity of a revision, before and after.

    ``None`` means "does not exist": ``before=None`` is a creation and ``after=None`` a
    removal. The changes of a revision are its net difference of state, so applying them
    to the definitions of the parent gives those of the revision, without the engine, and
    swapping ``before`` and ``after`` undoes them.
    """

    # Design: ADR-0008.

    #: What changed, which says what ``key``, ``before`` and ``after`` hold.
    entity: Entity
    #: Which one: a :class:`~cosmovars.Ref`, a table ``(path, name)`` or a name.
    key: Ref | TableKey | str
    #: Its state in the parent revision; ``None`` if it did not exist.
    before: Any
    #: Its state in this revision; ``None`` if it was removed.
    after: Any


class OperationKind(enum.StrEnum):
    """What was asked for, as recorded in :attr:`Revision.operations`.

    ``RESET``, ``MOUNT``, ``UPDATE_MOUNT`` and ``PROMOTE`` come from mounts and variants,
    and are as experimental as they are.
    """

    # Design: ADR-0008, ADR-0018.

    #: ``set()`` of the parameter ``target``.
    SET = "set"
    #: ``delete()`` of the parameter ``target``.
    DELETE = "delete"
    #: ``rename()`` of the parameter ``target``; ``detail``: ``{"to": new reference}``.
    RENAME = "rename"
    #: ``lock()`` of the parameter ``target``.
    LOCK = "lock"
    #: ``unlock()`` of the parameter ``target``.
    UNLOCK = "unlock"
    #: ``create_table()`` of the table ``target``.
    CREATE_TABLE = "create_table"
    #: ``delete_table()`` of the table ``target``.
    DELETE_TABLE = "delete_table"
    #: ``rename_table()`` of the table ``target``; ``detail``: ``{"to": new table}``.
    RENAME_TABLE = "rename_table"
    #: ``set_table_description()`` of the table ``target``.
    SET_TABLE_DESCRIPTION = "set_table_description"
    #: ``set_default_units()``; ``target``: the new units, separated by spaces.
    DEFAULT_UNITS = "default_units"
    #: ``mount()`` of the mount ``target``; ``detail`` as for ``UPDATE_MOUNT``.
    MOUNT = "mount"
    #: ``adopt_semantics()``.
    SEMANTICS = "semantics"
    #: ``revert()``; ``target``: the reverted revision, as ``"r42"``.
    REVERT = "revert"
    #: ``reset()``; ``target``: the parameter or table that follows its base again.
    RESET = "reset"
    #: ``update_mount()`` of the mount ``target``; ``detail``: ``{"track": what it
    #: follows now, "revision": the revision of the source}``.
    UPDATE_MOUNT = "update_mount"
    #: ``promote()`` of the variant ``target``; ``detail``: ``{"head": its revision
    #: promoted}``.
    PROMOTE = "promote"


@dataclass(frozen=True, slots=True)
class Operation:
    """An operation the user asked for, for the history (``log``, UI). Informative only:
    nothing rebuilds, undoes or compares revisions from it; :attr:`Revision.changes` does."""

    #: What was asked for.
    kind: OperationKind
    #: The parameter, table, mount or variant it was asked on.
    target: str = ""
    #: More about it, depending on ``kind`` (see :class:`OperationKind`).
    detail: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Revision:
    """An immutable entry of the append-only history, as :meth:`Store.log()
    <cosmovars.Store.log>` gives it."""

    #: Its number, from 1, increasing in each store (``r42`` on the command line).
    id: int
    #: The revision it was made on; ``None`` for the first one.
    parent: int | None
    #: Who wrote it, as given to the write (``""`` if nobody was).
    author: str
    #: When it was written, in UTC.
    timestamp: datetime
    #: The message given to the write.
    message: str
    #: The semantics that computed its values.
    semantics: Semantics
    #: What it changed: the net difference from ``parent``.
    changes: Sequence[Change]
    #: What was asked for, in order; informative only.
    operations: Sequence[Operation] = ()
    #: In a variant, the revision of the main line it was made over; ``None`` on the
    #: main line. Experimental, like variants.
    base: int | None = None


@dataclass(frozen=True, slots=True)
class Tag:
    """Immutable name for a revision, with frozen values.

    ``values`` are the resolved values when the tag was made, ``semantics`` and
    ``package_version`` what computed them. A frozen value keeps everything but
    its ``depends_on``, which the definitions give, and its ``origin``.

    A tag of a variant names a revision of the variant (``revision``, its own ids) over
    the revision of the main line it read then (``base``). Tags of the main line and of
    variants share one namespace; ``variant`` and ``base`` are as experimental as
    variants.
    """

    # Design: REQ-VER-007, ADR-0016.

    #: Its name, unique in the store ignoring case.
    name: str
    #: A revision of the main line, or of the variant ``variant``.
    revision: int
    #: The variant it tags; ``None`` for the main line.
    variant: str | None
    #: The resolved values of every parameter, frozen when it was made.
    values: Mapping[Ref, ResolvedValue]
    #: The semantics that computed ``values``.
    semantics: Semantics
    #: The version of cosmovars that computed ``values``.
    package_version: str
    #: When it was made, in UTC.
    created: datetime
    #: Who made it.
    author: str = ""
    #: The message given when it was made.
    message: str = ""
    #: In a tag of a variant, the revision of the main line the variant read; ``None`` on
    #: the main line (and for a variant over an empty main line).
    base: int | None = None


@dataclass(frozen=True, slots=True)
class VariantOverlay:
    """What a variant changed over its base: every entity it touched, with its version in
    the variant (``None``: deleted there). An override stays one even when it ends up equal
    to the base, so a base that moves never takes it back."""

    # Design: ADR-0007.

    params: Mapping[Ref, Parameter | None] = field(default_factory=dict)
    tables: Mapping[TableKey, str | None] = field(default_factory=dict)
    #: For each overridden parameter, the version of the base it replaced when the variant
    #: first wrote it (``None``: the variant created it). ``promote`` compares the head
    #: with it, three-way (ADR-0007); an override whose ancestor exists and the base no
    #: longer has is an orphan.
    ancestors: Mapping[Ref, Parameter | None] = field(default_factory=dict)
    #: The same for each overridden table: the description it replaced, or ``None``.
    table_ancestors: Mapping[TableKey, str | None] = field(default_factory=dict)

    def with_changes(self, changes: Sequence[Change]) -> VariantOverlay:
        """This overlay with a revision of the variant applied."""
        params, tables = dict(self.params), dict(self.tables)
        ancestors, table_ancestors = dict(self.ancestors), dict(self.table_ancestors)
        for change in changes:
            key = change.key
            if change.entity is Entity.PARAMETER:
                assert isinstance(key, Ref)
                ancestors.setdefault(key, change.before)
                params[key] = change.after
            elif change.entity is Entity.TABLE:
                assert isinstance(key, tuple)
                table_ancestors.setdefault(key, change.before)
                tables[key] = change.after
            elif change.entity is Entity.OVERRIDE:
                if isinstance(key, Ref):
                    params.pop(key, None)
                    ancestors.pop(key, None)
                else:
                    assert isinstance(key, tuple)
                    tables.pop(key, None)
                    table_ancestors.pop(key, None)
            else:
                raise ModelError(f"a variant cannot change the {change.entity} {key!r}")
        return VariantOverlay(params, tables, ancestors, table_ancestors)


@dataclass(frozen=True, slots=True)
class VariantRecord:
    """A persistent variant as a backend keeps it."""

    # Design: ADR-0007.

    name: str
    #: ``"head"``, a revision id or a tag name of the main line.
    track: str | int
    created: datetime
    author: str
    message: str
    #: Its last revision (its own ids: 1, 2, 3…); ``None`` while it has none.
    head: int | None
    overlay: VariantOverlay
    #: Archived: read-only, left out of ``Store.variants()``, its name still taken.
    archived: bool = False


def archived_error(name: str) -> ModelError:
    """The error of a write to an archived variant."""
    return ModelError(f"the variant {name!r} is archived: it takes no writes")


@dataclass(frozen=True, slots=True)
class MountRef:
    """What a mount follows: the source store (``source``, its path relative
    to the host when both are files, ``""`` when it has none; ``store_id``, its identity),
    ``track`` (a revision id, a tag name or ``"head"``) and the revision of the source its
    copy comes from."""

    # Design: ADR-0015.

    source: str
    store_id: str
    track: str | int
    revision: int


@dataclass(frozen=True, slots=True)
class MountState:
    """A mount in a :class:`StoreState`: what it follows and the host's overrides of its
    parameters (full references). Its copy of the source is in the state's tables, under
    the mount's namespace."""

    ref: MountRef
    overrides: Mapping[Ref, Parameter] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class StoreState:
    """Definitions of a store at one revision; ``header.semantics`` is the semantics of
    that revision. The tables of a mount hold its copy of the source; the
    host's overrides are in ``mounts``."""

    # Design: ADR-0016, ADR-0015.

    header: StoreHeader
    head: int | None
    tables: Mapping[TableKey, Table]
    default_units: tuple[str, ...] = ()  # ADR-0018
    mounts: Mapping[str, MountState] = field(default_factory=dict)


#: A backend that keeps full states of the definitions for :meth:`Backend.read`
#: (REQ-VER-008) writes one when the changes since the last one reach the number of
#: parameters of the store, and at least this many. A full state costs about as much as
#: that many changes, so each write pays a bounded share of it on average and the states
#: at most double the history, while a read replays at most about one state's worth of
#: changes. The floor spares small stores a state every few writes.
CHECKPOINT_MIN_CHANGES = 1000


def apply_changes(
    state: StoreState, changes: Sequence[Change], head: int | None, *, reverse: bool = False
) -> tuple[StoreState, set[TableKey]]:
    """``state`` with ``changes`` applied (undone with ``reverse``), now at ``head``, and
    the tables they touch. Needs no engine: changes are differences of state.
    """
    tables = {key: dict(table.parameters) for key, table in state.tables.items()}
    descriptions = {key: table.description for key, table in state.tables.items()}
    default_units = state.default_units
    header = state.header
    mounts = {name: (m.ref, dict(m.overrides)) for name, m in state.mounts.items()}
    touched: set[TableKey] = set()
    for change in reversed(changes) if reverse else changes:
        after = change.before if reverse else change.after
        if change.entity is Entity.PARAMETER:
            ref = change.key
            assert isinstance(ref, Ref)
            key = ref.table_key
            if after is None:
                tables[key].pop(ref.name, None)
            else:
                tables[key][ref.name] = after
            touched.add(key)
        elif change.entity is Entity.TABLE:
            key = change.key  # type: ignore[assignment]
            if after is None:
                tables.pop(key, None)
                descriptions.pop(key, None)
            else:
                tables.setdefault(key, {})
                descriptions[key] = after
            touched.add(key)
        elif change.entity is Entity.SETTING and change.key == "default_units":
            default_units = tuple(after or ())
        elif change.entity is Entity.SETTING and change.key == "semantics":
            header = dataclasses.replace(header, semantics=after)
        elif change.entity is Entity.MOUNT:
            name = change.key
            assert isinstance(name, str)
            if after is None:
                mounts.pop(name, None)
            else:
                mounts[name] = (after, mounts[name][1] if name in mounts else {})
        elif change.entity is Entity.OVERRIDE and isinstance(change.key, Ref):
            ref = change.key
            overrides = mounts[ref.path[0]][1]
            if after is None:
                overrides.pop(ref, None)
            else:
                overrides[ref] = after
        else:
            raise ModelError(f"cannot apply a change of {change.entity} {change.key!r}")
    new_tables = {
        key: Table(key[1], key[0], descriptions[key], params) for key, params in tables.items()
    }
    new_mounts = {name: MountState(ref, overrides) for name, (ref, overrides) in mounts.items()}
    return StoreState(header, head, new_tables, default_units, new_mounts), touched


def overlay_of(revisions: Sequence[Revision]) -> VariantOverlay:
    """The overlay of a variant after ``revisions``, its history from the first one."""
    overlay = VariantOverlay()
    for revision in revisions:
        overlay = overlay.with_changes(revision.changes)
    return overlay


def overlay_state(state: StoreState, overlay: VariantOverlay) -> StoreState:
    """The definitions a variant shows: ``state``, its base, with ``overlay`` over it, as
    the private store of a variant builds them. An override whose table the
    base does not have keeps that table in the variant."""
    tables = {key: dict(table.parameters) for key, table in state.tables.items()}
    descriptions = {key: table.description for key, table in state.tables.items()}
    for key, description in overlay.tables.items():
        if description is not None:
            tables.setdefault(key, {})
            descriptions[key] = description
    for ref, param in overlay.params.items():
        key = ref.table_key
        if param is None:
            tables.get(key, {}).pop(ref.name, None)
            continue
        if key not in tables:
            tables[key], descriptions[key] = {}, ""
        tables[key][ref.name] = param
    for key, description in overlay.tables.items():
        if description is None:
            tables.pop(key, None)
            descriptions.pop(key, None)
    new_tables = {
        key: Table(key[1], key[0], descriptions[key], params) for key, params in tables.items()
    }
    return dataclasses.replace(state, tables=new_tables)


def variant_state(base: StoreState | None, revisions: Sequence[Revision]) -> StoreState:
    """The definitions of a variant at the last of ``revisions`` (its history from the
    first one) over ``base``, the main line at the revision it read (``None``: an empty
    main line). Its head is the base's and its semantics the one of that revision."""
    semantics = revisions[-1].semantics
    if base is None:
        base = StoreState(StoreHeader(semantics=semantics), None, {})
    state = overlay_state(base, overlay_of(revisions))
    return dataclasses.replace(state, header=dataclasses.replace(base.header, semantics=semantics))


def tag_state(backend: Backend, tag: Tag) -> StoreState:
    """The definitions of ``tag`` from a backend with history: its revision, or the
    revision of its variant over its base."""
    if tag.variant is None:
        return backend.read(tag.revision)
    base = None if tag.base is None else backend.read(tag.base)
    return variant_state(base, backend.variant_revisions(tag.variant, None, tag.revision))


class Backend(Protocol):
    """What the core needs from persistence. The DB is a durable log, not a
    concurrency coordinator: the core serialises commits."""

    # Design: ADR-0006, ADR-0009.

    #: Whether it keeps its revisions, so that any of them can be read by id and pinned
    #: to; without history (jsonfile), only the head and tags, by name.
    keeps_history: bool

    def load(self) -> StoreState:
        """Read the header and current definitions (migrating or refusing by format)."""
        ...

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Compare-and-swap: persist ``revision`` only if the persisted head is
        ``expected_head``; otherwise raise :class:`cosmovars.errors.HeadMovedError`."""
        ...

    def revisions(self, since: int | None = None, until: int | None = None) -> Sequence[Revision]:
        """History in ``(since, until]`` (from the start or to the head with ``None``),
        oldest first.

        A backend without history raises :class:`~cosmovars.errors.ModelError`.
        """
        ...

    def read(self, revision: int) -> StoreState:
        """Definitions at ``revision`` (using periodic full states).

        Raises :class:`~cosmovars.errors.ModelError` for a revision it cannot give.
        """
        ...

    def save_tag(self, tag: Tag) -> None:
        """Persist a new tag. Raises :class:`~cosmovars.errors.ModelError` if a tag of
        that name exists, ignoring case: tags are never replaced."""
        ...

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name."""
        ...

    def read_tag(self, name: str) -> StoreState:
        """Definitions of the tag ``name``: those of its revision, or, for a tag of a
        variant, those the variant showed (its revision over its base), with the base as
        head. Raises :class:`~cosmovars.errors.ModelError` if there is no such tag."""
        ...

    def create_variant(self, variant: VariantRecord, revision: Revision | None = None) -> None:
        """Persist a new variant, with its first ``revision`` if it has one (its head and
        overlay already include it), all at once. Raises
        :class:`~cosmovars.errors.ModelError` if one of that name exists, ignoring case, or
        if its pinned revision cannot be kept."""
        ...

    def variants(self) -> Mapping[str, VariantRecord]:
        """All variants by name."""
        ...

    def append_variant_revision(
        self, name: str, expected_head: int | None, revision: Revision
    ) -> None:
        """Compare-and-swap on the head of the variant ``name``: persist ``revision`` and
        apply its changes to the overlay, or raise
        :class:`~cosmovars.errors.HeadMovedError`. An archived variant raises
        :class:`~cosmovars.errors.ModelError`."""
        ...

    def archive_variant(self, name: str) -> None:
        """Mark the variant ``name`` archived (idempotent)."""
        ...

    def variant_revisions(
        self, name: str, since: int | None = None, until: int | None = None
    ) -> Sequence[Revision]:
        """History of a variant in ``(since, until]``, oldest first; a backend without
        history raises :class:`~cosmovars.errors.ModelError`."""
        ...
