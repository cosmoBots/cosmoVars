"""The store: tables, history, sessions, variants, tags and mounts."""

from __future__ import annotations

import builtins
import dataclasses
import functools
import os
import re
import threading
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Concatenate, Literal

from cosmovars._layered import Layered
from cosmovars._names import MAX_NAMESPACE_DEPTH, ROOT
from cosmovars._version import __version__
from cosmovars.backends.base import (
    Backend,
    Change,
    Entity,
    MountRef,
    Operation,
    OperationKind,
    Revision,
    StoreState,
    TableKey,
    Tag,
    VariantOverlay,
    VariantRecord,
    apply_changes,
    archived_error,
    variant_state,
)
from cosmovars.backends.jsonfile import JsonFileBackend, pin_error
from cosmovars.backends.memory import MemoryBackend
from cosmovars.backends.sqlite import SQLiteBackend
from cosmovars.engine import FIELDS, Snapshot, evaluate_incremental
from cosmovars.errors import (
    ConflictError,
    CosmovarsError,
    CycleError,
    LockedParameterError,
    ModelError,
    SemanticsUnavailableWarning,
    StrictCommitError,
    UnitError,
    UnresolvedReferenceError,
)
from cosmovars.expr import evaluate, parse
from cosmovars.expr.literals import LiteralSlot, insert_units, literal_slots
from cosmovars.expr.parser import ReferenceSpan, rewrite_references
from cosmovars.graph import DependencyGraph, Field, FieldRef, Node
from cosmovars.model import (
    ErrorCode,
    ErrorInfo,
    NamespacePath,
    Origin,
    Parameter,
    ParamType,
    Ref,
    ResolvedValue,
    Table,
    ToleranceSpec,
    is_constant,
    qualified_table,
    resolve_reference,
    split_table,
    tolerance_pair,
    validate_mount_name,
    validate_table_name,
    validate_tag_name,
    validate_variant_name,
)
from cosmovars.mounts import Mount
from cosmovars.overlay import (
    CommitReport,
    Conflict,
    Diff,
    OnConflict,
    Overlay,
    ParameterSpace,
    RevisionView,
    Session,
    Strict,
    TableView,
    Track,
    Variant,
)
from cosmovars.semantics import Semantics, StoreHeader, current_semantics, semantics_of
from cosmovars.units import get_unit_system, to_astropy
from cosmovars.units.base import UnitSystem

Edges = dict[Node, frozenset[Ref] | None]

#: A bare number: completed with the declared unit when saved (REQ-PAR-008).
_BARE_NUMBER = re.compile(r"\s*[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*")
#: What a probe of an operand may raise while completing literals (ADR-0018).
_PROBE_ERRORS = (CosmovarsError, ArithmeticError, TypeError, ValueError)


@dataclass
class _Work:
    """One unit of work: every effect is undoable until it is published as a revision."""

    #: What was asked for, for the history; the changes are computed when publishing.
    operations: list[Operation] = field(default_factory=list)
    undo: list[Callable[[], None]] = field(default_factory=list)
    changed: dict[Ref, None] = field(default_factory=dict)
    #: Parameters whose definition was installed or removed (to publish them).
    defined: dict[Ref, None] = field(default_factory=dict)
    tables_changed: bool = False
    #: In a variant: the overrides it releases (``Entity.OVERRIDE`` changes). When there
    #: are any, they are the revision's changes: the entities follow the base again.
    released: list[Change] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Published:
    """What readers see: the state of one revision, replaced in a single assignment.

    Definitions and values of the same revision travel together (ADR-0006), so no reader
    ever sees a write half done, from this thread or from another.
    """

    params: Layered[Ref, Parameter]
    tables: Mapping[TableKey, str]
    snapshot: Snapshot
    default_units: tuple[str, ...]
    head: int | None
    mounts: Mapping[str, _Mounted] = field(default_factory=dict)


class _Mounted:
    """A mount of a store (ADR-0015): what it follows and its copy of the source, with
    full references and table keys. The store's definitions of its parameters are the
    copy except where the host overrides them: an override equal to the copy is none.

    Immutable by convention. A plain class, not a dataclass: creating a dataclass costs
    about 2 ms of ``import cosmovars`` (docs/tradeoffs.md).
    """

    __slots__ = ("params", "ref", "tables")

    def __init__(
        self, ref: MountRef, params: Mapping[Ref, Parameter], tables: Mapping[TableKey, str]
    ) -> None:
        self.ref = ref
        self.params = params
        self.tables = tables


class _Source:
    """The source of a mount: its backend, its path as the host keeps it (relative to
    the host when both are files, absolute otherwise, ``""`` without one), its identity
    and its head. A plain class, like :class:`_Mounted`."""

    __slots__ = ("backend", "head", "store_id", "text")

    def __init__(self, backend: Backend, text: str, store_id: str, head: int | None) -> None:
        self.backend = backend
        self.text = text
        self.store_id = store_id
        self.head = head

    @property
    def where(self) -> str:
        """How messages name it."""
        return self.text or "the source"


@dataclass
class _OverlayLog:
    """What a session's private store has done since it was forked (ADR-0007).

    Its writes publish no revision: they are recorded here and applied to the store as one
    revision when the session commits.
    """

    #: The published state the session started from; it never changes.
    base: _Published
    #: Parameters whose definition the session installed or removed, maybe back to the
    #: base one (the commit compares them with the base).
    defined: dict[Ref, None] = field(default_factory=dict)
    operations: list[Operation] = field(default_factory=list)
    #: Conflicts resolved as "ours": (entity, ref) -> the head's version seen then. If the
    #: head changes that version again, the conflict is back.
    resolved: dict[tuple[Entity, str], Any] = field(default_factory=dict)
    #: Parameters written but not evaluated yet: the session evaluates on its next read.
    pending: dict[Ref, None] = field(default_factory=dict)
    #: Parameters evaluated since the fork, for the ``strict`` check of a commit that
    #: reuses the session's values.
    evaluated: builtins.set[Ref] = field(default_factory=builtins.set)
    #: Set under the private store's lock when the session commits or is discarded: a
    #: write arriving later raises instead of being lost.
    closed: bool = False


def _locked[**P, R](
    method: Callable[Concatenate[Store, P], R],
) -> Callable[Concatenate[Store, P], R]:
    """Run a writing method under the store lock: it reads the working state."""

    @functools.wraps(method)
    def wrapper(self: Store, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


def _fold(text: str) -> str:
    """``text`` without case or accents, for searching: ``"Presión"`` → ``"presion"``."""
    import unicodedata  # only when searching

    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _trimmed[T](text: T) -> T:
    """``text`` without surrounding whitespace; anything that is not text, as it is."""
    return text.strip() if isinstance(text, str) else text  # type: ignore[return-value]


def _field_texts(param: Parameter, name: Field) -> list[str]:
    """The expression texts of one field of a parameter."""
    if name == "tolerance":
        return list(param.tolerance) if param.tolerance is not None else []
    text = getattr(param, name)
    return [text] if text is not None else []


def _edit(param: Parameter, edit: Callable[[str], str]) -> Parameter:
    """``param`` with ``edit`` applied to its expression and to every field expression."""
    return dataclasses.replace(
        param,
        expression=edit(param.expression),
        tolerance=None
        if param.tolerance is None
        else (edit(param.tolerance[0]), edit(param.tolerance[1])),
        uncertainty=None if param.uncertainty is None else edit(param.uncertainty),
        min=None if param.min is None else edit(param.min),
        max=None if param.max is None else edit(param.max),
    )


class Store(ParameterSpace):
    """A set of tables sharing one dependency graph and one history (ADR-0008).

    Direct writes (:meth:`set`, :meth:`delete`…) are implicit commits, one revision each;
    use :meth:`update`/:meth:`transaction` to group them, or a :meth:`session` to isolate
    them.

    Readers never take the lock: they read the published state, which a write replaces
    as a whole when its revision is appended. Inside :meth:`transaction` reads still
    return that last published state, definitions and values alike; the writes of the
    block are seen all at once when it ends (use a :meth:`session` to read your own
    uncommitted changes).

    ``strict`` is the store's consistency policy (ADR-0005): it applies to direct writes
    and is the default of every commit. With ``"cycles"`` a direct write that creates a
    cycle raises :class:`~cosmovars.errors.StrictCommitError`; other new errors (e.g. a
    reference to a parameter not defined yet) are accepted silently and stay visible as
    values.
    """

    def __init__(
        self,
        backend: Backend | None = None,
        *,
        units: UnitSystem | None = None,
        strict: Strict = "cycles",
        default_units: Iterable[str] = (),
    ) -> None:
        self.backend: Backend = backend if backend is not None else MemoryBackend()
        self.strict: Strict = strict
        self._units = units
        self._lock = threading.RLock()
        # Working state: only the writer touches it, under the lock, and it may be ahead
        # of the published one while a write is in progress.
        self._tables: dict[TableKey, str] = {}
        self._params: dict[Ref, Parameter] = {}
        self._graph = DependencyGraph()
        self._work: _Work | None = None
        self._overlay: _OverlayLog | None = None  # set only in a session's private store
        # Set only in a variant's private store: the base state it was built on.
        self._variant_of: _Published | None = None
        self._variants: dict[str, _StoreVariant] = {}
        self._mounts: dict[str, _Mounted] = {}
        self._semantics: Semantics | None = None
        state = self.backend.load()
        # The header in work (adopt_semantics changes it) and the semantics published.
        self._header = state.header
        self._pinned = state.header.semantics
        self._head: int | None = state.head
        self._snapshot = Snapshot({}, state.head)
        self._default_units: tuple[str, ...] = tuple(state.default_units)
        frozen = None
        if isinstance(self.backend, _StateBackend):
            frozen = self.backend.frozen  # Store.at warns, as it reads a revision
        elif self._pinned != self._current_semantics():
            warnings.warn(_unavailable("the store", self._pinned), SemanticsUnavailableWarning, 2)
        self._load(state, frozen)
        self._published = _Published(
            Layered(self._params),
            dict(self._tables),
            self._snapshot,
            self._default_units,
            self._head,
            dict(self._mounts),
        )
        initial = tuple(default_units)
        if initial:
            if self._head is not None:
                raise ModelError(
                    "default_units only applies to a new store; use set_default_units()"
                )
            self.set_default_units(initial)

    def _load(self, state: StoreState, frozen: Snapshot | None = None) -> None:
        """Start from the definitions a backend holds (none for an in-memory store),
        evaluated, or with the ``frozen`` values of a tag. Mounts start from their copy
        with the host's overrides over it (ADR-0015)."""
        if frozen is not None:
            self._snapshot = frozen
        self._mounts = _mounted_of(state)
        if not state.tables and not state.mounts:
            return
        tables, params = _effective(state)
        work = _Work()
        self._tables.update(tables)
        for ref, param in params.items():
            try:
                self._put(work, ref, param)
            except CosmovarsError as exc:  # e.g. a hand-edited expression
                raise ModelError(f"{ref}: {exc}") from exc
        if frozen is not None:
            return
        snapshot = self._evaluate(self._snapshot, work.changed)
        self._snapshot = self._labelled(snapshot, work.changed)
        self._snapshot.revision = self._head

    def _evaluate(self, previous: Snapshot, changed: Iterable[Ref]) -> Snapshot:
        """Evaluate ``changed`` and their dependents over ``previous``."""
        return evaluate_incremental(
            previous, self._params, self._graph, changed, self._unit_system(), self._mounts
        )

    def _labelled(self, snapshot: Snapshot, refs: Iterable[Ref]) -> Snapshot:
        """``snapshot`` with the provenance of the mounted values among ``refs`` set
        (:class:`~cosmovars.Origin`, REQ-STO-007); nothing is evaluated."""
        mounts = self._mounts
        if not mounts:
            return snapshot
        found = snapshot.by_ref()
        delta: dict[Ref, ResolvedValue] = {}
        for ref in refs:
            if not ref.path or ref.path[0] not in mounts:
                continue
            entry = found.get(ref)
            if entry is None:
                continue
            origin = self._origin(ref)
            if entry.origin != origin:
                delta[ref] = dataclasses.replace(entry, origin=origin)
        return snapshot.with_values(delta)

    def _origin(self, ref: Ref) -> Origin:
        """The provenance of the mounted parameter ``ref``."""
        mounted = self._mounts[ref.path[0]]
        track = mounted.ref.track
        at = track if isinstance(track, str) and track != "head" else f"r{mounted.ref.revision}"
        return Origin(ref.path[0], at, self._params.get(ref) != mounted.params.get(ref))

    def _unit_system(self) -> UnitSystem:
        if self._units is None:
            self._units = get_unit_system()
        return self._units

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        units: UnitSystem | None = None,
        strict: Strict = "cycles",
    ) -> Store:
        """Open a store by path: ``*.cvstore`` directory (JSON) or ``*.sqlite3`` file.

        ``units`` and ``strict`` as in the constructor; the default units are read from
        the store (ADR-0018).
        """
        path = Path(path)
        backend: Backend = (
            SQLiteBackend(path) if path.suffix == ".sqlite3" else JsonFileBackend(path)
        )
        return cls(backend, units=units, strict=strict)

    # --- metadata -----------------------------------------------------------------------
    @property
    def header(self) -> StoreHeader:
        """Format and semantics header (ADR-0016): ``semantics`` is the one the store is
        pinned to, which only :meth:`adopt_semantics` changes."""
        header = self._header
        if header.semantics != self._pinned:  # an adoption in progress
            header = dataclasses.replace(header, semantics=self._pinned)
        return header

    @property
    def head(self) -> int | None:
        """Current revision id of the main line (``None`` while the store is empty)."""
        return self._published.head

    # --- default units (ADR-0018) -------------------------------------------------------
    def default_units(self) -> tuple[str, ...]:
        """Units that complete bare literals when expressions are saved (ADR-0018)."""
        return self._published.default_units

    @_locked
    def set_default_units(self, units: Iterable[str]) -> None:
        """Replace the default units: one per dimension, no temperatures, no plain numbers.

        A write like any other (one revision, or part of the open transaction). Saved
        expressions are not rewritten; only later writes use the new units. Presets:
        :data:`cosmovars.units.SI_DEFAULTS`, :data:`cosmovars.units.ENGINEERING_DEFAULTS`.
        """
        new = tuple(units)
        self._check_default_units(new)
        before = self._default_units
        if new == before:
            return

        def action(work: _Work) -> None:
            self._default_units = new
            work.undo.append(lambda: setattr(self, "_default_units", before))
            work.operations.append(Operation(OperationKind.DEFAULT_UNITS, " ".join(new)))

        self._write(action)

    def _check_default_units(self, units: tuple[str, ...]) -> None:
        system = self._unit_system()
        for i, unit in enumerate(units):
            system.parse_unit(unit)  # UnitError for unknown units
            if system.is_compatible(unit, "K"):
                raise ModelError(f"temperatures have no default unit ({unit!r}): REQ-UNI-006")
            if system.is_dimensionless(unit) and not system.is_angle(unit):
                raise ModelError(f"{unit!r} is not a unit of any dimension")
            for other in units[:i]:
                if system.is_compatible(unit, other):
                    raise ModelError(
                        f"{other!r} and {unit!r} have the same dimension: keep only one"
                    )

    def _default_for(self, unit: Any) -> str | None:
        """The default unit with the dimension of ``unit``, if any."""
        system = self._unit_system()
        return next((d for d in self._default_units if system.is_compatible(d, unit)), None)

    def _complete(self, text: str, origin: Ref, unit: str | None = None) -> str:
        """``text`` with its bare literals completed (REQ-PAR-008, ADR-0018).

        A bare number takes ``unit`` (the declared unit); otherwise literal operands of
        ``+``, ``-`` and comparisons take the default unit of the other operand's
        dimension, and literal arguments of ``sin``/``cos``/``tan`` the default angle.
        """
        if unit and _BARE_NUMBER.fullmatch(text):
            return f"{text.strip()}[{unit}]"
        if not self._default_units:
            return text
        while True:  # inner operands first: ``a + 5 + 3`` needs ``a + 5[mm]`` to probe
            insertions = {
                slot.offset: found
                for slot in literal_slots(parse(text))
                if (found := self._slot_unit(slot, origin)) is not None
            }
            if not insertions:
                return text
            text = insert_units(text, insertions)

    def _slot_unit(self, slot: LiteralSlot, origin: Ref) -> str | None:
        system = self._unit_system()
        if slot.operand is None:  # argument of sin/cos/tan
            return self._default_for("rad")
        try:
            value = evaluate(parse(slot.operand), self._probe_resolver(origin, set()), system)
        except _PROBE_ERRORS:
            return None  # the evaluation will report it
        if not (hasattr(value, "magnitude") and hasattr(value, "unit")):
            return None
        return self._default_for(value.unit)

    def _probe_resolver(self, origin: Ref, visiting: builtins.set[Ref]) -> Callable[[str], Any]:
        """Resolve references for a probe: current values, or the pending definitions of
        parameters changed in the open transaction (not evaluated yet)."""
        system = self._unit_system()

        def resolve(text: str) -> Any:
            target = resolve_reference(text, origin, self._mounts)
            if is_constant(target):
                return system.constant(target.name)
            param = self._params.get(target)
            if param is None:
                raise UnresolvedReferenceError(str(target))
            pending = (self._work is not None and target in self._work.changed) or (
                self._overlay is not None and target in self._overlay.pending
            )
            entry = None if pending else self._snapshot.get(str(target))
            if entry is not None and entry.value is not None:
                return system.quantity(entry.value, entry.unit) if entry.unit else entry.value
            if target in visiting:
                raise CycleError([str(target)])
            inner = self._probe_resolver(target, visiting | {target})
            value = evaluate(parse(param.expression), inner, system)
            if param.unit and hasattr(value, "unit"):
                return system.to(value, param.unit)
            return value

        return resolve

    # --- grouped writes (REQ-VER-005) ----------------------------------------------------
    def update(self, changes: Mapping[str, str], *, message: str = "") -> int:
        """Set several parameters in a single revision; returns the head after it (the
        same as before if nothing changed)."""
        if not changes:
            raise ModelError("nothing to update")
        with self.transaction(message):
            for ref, expression in changes.items():
                self.set(ref, expression)
        assert self._head is not None
        return self._head

    def transaction(self, message: str = "") -> AbstractContextManager[Store]:
        """Context manager grouping every write inside the block into a single revision."""
        return self._transaction(message)

    @contextmanager
    def _transaction(self, message: str) -> Iterator[Store]:
        with self._lock:
            if self._work is not None:
                raise ModelError("transactions cannot be nested")
            work = self._work = _Work()
            try:
                yield self
                self._work = None
                self._publish(work, message)
            except BaseException:
                self._work = None
                self._rollback(work)
                raise

    def _write(self, action: Callable[[_Work], None]) -> None:
        """Run ``action`` as an implicit commit, or inside the open transaction."""
        with self._lock:
            if self._overlay is not None and self._overlay.closed:
                raise ModelError(_CLOSED)
            if self._work is not None:
                action(self._work)
                return
            work = _Work()
            try:
                action(work)
                self._publish(work, "")
            except BaseException:
                self._rollback(work)
                raise

    @staticmethod
    def _rollback(work: _Work) -> None:
        for undo in reversed(work.undo):
            undo()
        work.undo.clear()

    def _publish(
        self,
        work: _Work,
        message: str,
        *,
        strict: Strict | None = None,
        author: str = "",
        evaluated: tuple[Snapshot, Iterable[Ref]] | None = None,
    ) -> dict[str, ErrorInfo]:
        """Evaluate, apply the ``strict`` policy (the store's if ``None``) and append the
        revision. In a session's private store, record the write instead, and leave the
        evaluation for its next read (:meth:`_settle`).

        ``evaluated`` gives the values already evaluated for this exact state, with the
        parameters that evaluation touched (a session committed over its own base).

        Returns the new errors the policy accepted. A write that leaves the definitions as
        they were publishes nothing: no revision.
        """
        changes = tuple(work.released) or self._changes(work)
        if not changes:
            return {}
        new_errors: dict[str, ErrorInfo] = {}
        previous = self._snapshot
        snapshot = previous
        if self._overlay is not None:
            self._overlay.defined.update(work.defined)
            self._overlay.operations.extend(work.operations)
            self._overlay.pending.update(work.changed)
        else:
            semantics = self._header.semantics
            if semantics != self._current_semantics():
                raise ModelError(
                    f"{_unavailable('the store', semantics)}: it takes no writes until it "
                    "adopts the current one with adopt_semantics(current_semantics())"
                )
            if work.changed:
                if evaluated is not None:
                    snapshot, touched = evaluated
                else:
                    snapshot = self._evaluate(previous, work.changed)
                    touched = snapshot.touched
                new_errors = self._check_strict(
                    previous, snapshot, self.strict if strict is None else strict, touched
                )
            revision_id = 1 if self._head is None else self._head + 1
            revision = Revision(
                id=revision_id,
                parent=self._head,
                author=author,
                timestamp=datetime.now(UTC),
                message=message,
                semantics=semantics,
                changes=changes,
                operations=tuple(work.operations),
                base=None if self._variant_of is None else self._variant_of.head,
            )
            self.backend.append_revision(self._head, revision)
            # A variant's values are those of its base revision with its overlay (ADR-0007).
            label = revision_id if self._variant_of is None else self._variant_of.head
            if snapshot is previous or evaluated is not None:  # never relabel a shared one
                snapshot = snapshot.with_revision(label)
            snapshot.revision = label
            self._head = revision_id
            self._pinned = semantics
        self._install(work, snapshot)
        return new_errors

    def _install(self, work: _Work, snapshot: Snapshot) -> None:
        """Publish the state ``work`` left, with the values of ``snapshot`` and the
        provenance of the mounted ones."""
        before = self._published
        mounts = before.mounts
        if self._mounts or mounts:
            moved = [n for n in self._mounts if mounts.get(n) is not self._mounts[n]]
            refs: builtins.set[Ref] = {*snapshot.touched, *work.defined}
            if moved:
                refs.update(r for r in self._params if r.path and r.path[0] in moved)
            snapshot = self._labelled(snapshot, refs)
            if moved or len(mounts) != len(self._mounts):
                mounts = dict(self._mounts)
        self._snapshot = snapshot
        params = before.params
        if work.defined:
            params = params.child(
                {ref: self._params[ref] for ref in work.defined if ref in self._params},
                frozenset(ref for ref in work.defined if ref not in self._params),
            )
        self._published = _Published(
            params,
            dict(self._tables) if work.tables_changed else before.tables,
            snapshot,
            self._default_units,
            self._head,
            mounts,
        )

    def _settle(self) -> None:
        """In a session's private store: evaluate the writes not evaluated yet, all at
        once (ADR-0007). Its values belong to no revision of the store."""
        with self._lock:
            log = self._overlay
            if log is None or not log.pending:
                return
            snapshot = self._evaluate(self._snapshot, log.pending)
            snapshot = self._labelled(snapshot, snapshot.touched)
            snapshot.revision = None
            log.evaluated.update(snapshot.touched)
            log.pending.clear()
            self._snapshot = snapshot
            self._published = dataclasses.replace(self._published, snapshot=snapshot)

    def _changes(self, work: _Work) -> tuple[Change, ...]:
        """The net difference between the published definitions and the working ones.

        Computed here, from the state, instead of by each writing method: whatever a write
        did, the revision records all of it, and nothing it undid itself (ADR-0008).
        Order: tables that appear or change, parameters, tables that go, settings; so that
        applying them in order never leaves a parameter without its table.
        """
        published = self._published
        # On the main line a mount changes as its reference, its copy of the source and
        # the host's overrides (ADR-0015); a variant overrides mounted parameters as any.
        names = {*published.mounts, *self._mounts} if self._variant_of is None else set()

        def mounted(path: NamespacePath) -> bool:
            return bool(path) and path[0] in names

        params = [
            Change(Entity.PARAMETER, ref, published.params.get(ref), self._params.get(ref))
            for ref in sorted(work.defined)
            if not mounted(ref.path) and published.params.get(ref) != self._params.get(ref)
        ]
        tables: list[Change] = []
        if work.tables_changed:
            for key in sorted({*published.tables, *self._tables}):
                before, after = published.tables.get(key), self._tables.get(key)
                if before != after and not mounted(key[0]):
                    tables.append(Change(Entity.TABLE, key, before, after))
        mounts, copies, overrides = self._mount_changes(work, names)
        tables.extend(copies)
        settings = []
        if published.default_units != self._default_units:
            settings.append(
                Change(
                    Entity.SETTING, "default_units", published.default_units, self._default_units
                )
            )
        if self._pinned != self._header.semantics:
            settings.append(
                Change(Entity.SETTING, "semantics", self._pinned, self._header.semantics)
            )
        return (
            *mounts,
            *(change for change in tables if change.after is not None),
            *params,
            *overrides,
            *(change for change in tables if change.after is None),
            *settings,
        )

    def _mount_changes(
        self, work: _Work, names: Iterable[str]
    ) -> tuple[list[Change], list[Change], list[Change]]:
        """The changes of mounts (ADR-0015): their references (``MOUNT``), their copies of
        the source (``TABLE`` and ``PARAMETER``, appended to the tables), and the host's
        overrides (``OVERRIDE``: an effective definition that differs from the copy)."""
        published = self._published
        references: list[Change] = []
        copies: list[Change] = []
        candidates = {ref for ref in work.defined if ref.path and ref.path[0] in names}
        for name in sorted(names):
            old, new = published.mounts.get(name), self._mounts.get(name)
            if old is new:
                continue
            old_ref, new_ref = (None if m is None else m.ref for m in (old, new))
            if old_ref != new_ref:
                references.append(Change(Entity.MOUNT, name, old_ref, new_ref))
            old_tables, new_tables = (({} if m is None else m.tables) for m in (old, new))
            for key in sorted({*old_tables, *new_tables}):
                if old_tables.get(key) != new_tables.get(key):
                    copies.append(
                        Change(Entity.TABLE, key, old_tables.get(key), new_tables.get(key))
                    )
            old_params, new_params = (({} if m is None else m.params) for m in (old, new))
            for ref in sorted({*old_params, *new_params}):
                if old_params.get(ref) != new_params.get(ref):
                    copies.append(
                        Change(Entity.PARAMETER, ref, old_params.get(ref), new_params.get(ref))
                    )
                    candidates.add(ref)
        overrides = []
        for ref in sorted(candidates):
            old, new = published.mounts.get(ref.path[0]), self._mounts.get(ref.path[0])
            before = _override(ref, published.params.get(ref), old)
            after = _override(ref, self._params.get(ref), new)
            if before != after:
                overrides.append(Change(Entity.OVERRIDE, ref, before, after))
        tables = [c for c in copies if c.entity is Entity.TABLE]
        params = [c for c in copies if c.entity is Entity.PARAMETER]
        return references, tables, params + overrides

    @staticmethod
    def _check_strict(
        before: Snapshot, after: Snapshot, strict: Strict, touched: Iterable[Ref]
    ) -> dict[str, ErrorInfo]:
        """Reject the errors the ``strict`` policy forbids (ADR-0005) among the ``touched``
        parameters; return the new ones it accepts (errors of parameters that had none
        before)."""
        old, new = before.by_ref(), after.by_ref()
        rejected: list[str] = []
        accepted: dict[str, ErrorInfo] = {}
        for ref in sorted(touched):
            entry = new.get(ref)
            if entry is None or entry.error is None:
                continue
            was = old.get(ref)
            if was is None or was.error is None:
                accepted[str(ref)] = entry.error
            if strict is False:
                continue
            if strict == "cycles":
                if entry.error.code is ErrorCode.CYCLE and not (
                    was is not None and was.error is not None and was.error.code is ErrorCode.CYCLE
                ):
                    rejected.append(f"{ref}: {entry.error}")
            elif was is None or was.error is None:
                rejected.append(f"{ref}: {entry.error}")
        if rejected:
            raise StrictCommitError(
                f"the write would introduce errors (strict={strict!r}): " + "; ".join(rejected)
            )
        return accepted

    def _current_semantics(self) -> Semantics:
        """The semantics this store evaluates with: the only one available (ADR-0016)."""
        if self._semantics is None:
            units = self._units
            self._semantics = current_semantics() if units is None else semantics_of(units)
        return self._semantics

    # --- definitions: the single place that touches parameters and graph -----------------
    def _edges(self, ref: Ref) -> Edges:
        nodes: list[Node] = [ref, *(FieldRef(ref, name) for name in FIELDS)]
        return {n: (self._graph.dependencies(n) if n in self._graph else None) for n in nodes}

    def _restore_edges(self, edges: Edges) -> None:
        for node, deps in edges.items():
            if deps is None:
                self._graph.remove(node)
            else:
                self._graph.set_dependencies(node, deps)

    def _put(
        self, work: _Work, ref: Ref, param: Parameter | None, *, evaluate: bool = True
    ) -> None:
        """Install (or remove, with ``None``) a definition, with its graph edges."""
        old = self._params.get(ref)
        old_edges = self._edges(ref)

        def restore() -> None:
            if old is None:
                self._params.pop(ref, None)
            else:
                self._params[ref] = old
            self._restore_edges(old_edges)

        work.undo.append(restore)
        work.defined[ref] = None
        if param is None:
            self._params.pop(ref, None)
            for node in old_edges:
                self._graph.remove(node)
        else:
            self._params[ref] = param
            self._link(ref, param)
        if evaluate:
            work.changed[ref] = None

    def _link(self, ref: Ref, param: Parameter) -> None:
        """Compute and store the graph edges of one parameter (nominal and fields)."""
        self._graph.set_dependencies(ref, self._references(ref, [param.expression]))
        for name in FIELDS:
            node = FieldRef(ref, name)
            texts = _field_texts(param, name)
            if texts:
                self._graph.set_dependencies(node, self._references(ref, texts))
            else:
                self._graph.remove(node)

    def _references(self, origin: Ref, texts: Iterable[str]) -> builtins.set[Ref]:
        found: builtins.set[Ref] = builtins.set()
        for text in texts:
            for span in parse(text).references:
                target = resolve_reference(span.text, origin, self._mounts)
                if not is_constant(target):
                    found.add(target)
        return found

    # --- reading -------------------------------------------------------------------------
    def snapshot(self) -> Snapshot:
        """Current immutable snapshot of resolved values."""
        return self._published.snapshot

    def value(self, ref: str) -> Any:
        """Resolved value of ``ref``; raises the exception of its error if it is in error."""
        entry = self._published.snapshot.by_ref().get(Ref.parse(ref))
        if entry is None:
            raise ModelError(f"no parameter {ref!r}")
        if entry.error is not None:
            raise entry.error.exception()
        return entry.value

    def unit(self, ref: str) -> str:
        """Unit the value of ``ref`` is expressed in (``""`` if it has none); raises the
        exception of its error if it is in error, like :meth:`value`."""
        entry = self._published.snapshot.by_ref().get(Ref.parse(ref))
        if entry is None:
            raise ModelError(f"no parameter {ref!r}")
        if entry.error is not None:
            raise entry.error.exception()
        return entry.unit or ""

    def quantity(self, ref: str) -> Any:
        """The value as an ``astropy.units.Quantity`` (extra ``astropy``, ADR-0004).

        Raises :class:`~cosmovars.errors.UnitError` for text and boolean parameters.
        """
        value = self.value(ref)
        if isinstance(value, bool | str):
            raise UnitError(f"{ref} is not numeric: it has no quantity")
        return to_astropy(value, self.unit(ref))

    def parameter(self, ref: str) -> Parameter:
        """Definition of a parameter."""
        found = self._published.params.get(Ref.parse(ref))
        if found is None:
            raise ModelError(f"no parameter {ref!r}")
        return found

    def tables(self) -> list[str]:
        """Qualified names of all tables (REQ-TAB-004)."""
        return sorted(qualified_table(key) for key in self._published.tables)

    def table_description(self, name: str) -> str:
        """Description of the table ``name`` (``table`` or ``ns.table``)."""
        found = self._published.tables.get(split_table(name))
        if found is None:
            raise ModelError(f"no table {name!r}")
        return found

    def find(self, text: str | None = None, *, tags: Iterable[str] = ()) -> list[str]:
        """Qualified references of the parameters that match every criterion (REQ-TAB-004).

        ``text`` is split into words, and each word must appear in the qualified reference
        or in the description, ignoring case and accents (``"presion"`` finds
        ``"presión"``). Every tag of ``tags`` must be one of the parameter's, exactly.
        Without criteria, every parameter. Sorted like references (root first).
        """
        if isinstance(tags, str):
            raise TypeError(f"tags must be a collection of tags, not the text {tags!r}")
        wanted = frozenset(tags)
        words = _fold(text).split() if text else []
        found = []
        for ref, param in self._published.params.flat().items():
            if not wanted <= param.tags:
                continue
            if words:
                haystack = _fold(f"{ref} {param.description}")
                if not all(word in haystack for word in words):
                    continue
            found.append(ref)
        return [str(ref) for ref in sorted(found)]

    # --- tables --------------------------------------------------------------------------
    @_locked
    def create_table(self, name: str, *, description: str = "") -> TableView:
        """Create the table ``name`` (``table`` or ``ns1.ns2.table``) and return its view."""
        key = split_table(name)
        validate_table_name(key)
        self._check_table_slot(key)

        def action(work: _Work) -> None:
            self._tables[key] = description
            work.tables_changed = True
            work.undo.append(lambda: self._tables.__delitem__(key))
            work.operations.append(Operation(OperationKind.CREATE_TABLE, name))

        self._write(action)
        return TableView(self, name)

    def _check_table_slot(self, key: TableKey) -> None:
        """A new table must not clash with a table, a namespace (REQ-TAB-007) or a mount
        (ADR-0015)."""
        self._check_unmounted(key[0], "create a table")
        if not key[0] and key[1] in self._mounts:
            raise ModelError(f"{key[1]!r} is a mount")
        if key in self._tables:
            raise ModelError(f"table {qualified_table(key)!r} already exists")
        path, name = key
        for depth in range(len(path)):
            if (path[:depth], path[depth]) in self._tables:
                clash = qualified_table((path[:depth], path[depth]))
                raise ModelError(f"{clash!r} is a table, not a namespace")
        inner = (*path, name)
        if any(other[: len(inner)] == inner for other, _ in self._tables):
            raise ModelError(f"{qualified_table(key)!r} is a namespace")

    @_locked
    def delete_table(self, name: str) -> None:
        """Delete a table with its parameters; their dependents end up in error (REQ-TAB-002)."""
        key = split_table(name)
        if key not in self._tables:
            raise ModelError(f"no table {name!r}")
        self._check_unmounted(key[0], "delete a table")
        members = [ref for ref in self._params if ref.table_key == key]
        locked = [str(ref) for ref in members if self._params[ref].locked]
        if locked:
            raise LockedParameterError("locked parameters: " + ", ".join(sorted(locked)))

        def action(work: _Work) -> None:
            for ref in members:
                self._put(work, ref, None)
            description = self._tables.pop(key)
            work.tables_changed = True
            work.undo.append(lambda: self._tables.__setitem__(key, description))
            work.operations.append(Operation(OperationKind.DELETE_TABLE, name))

        self._write(action)

    @_locked
    def rename_table(self, name: str, new_name: str) -> None:
        """Rename a table within its namespace, rewriting every reference (REQ-TAB-002)."""
        key = split_table(name)
        if key not in self._tables:
            raise ModelError(f"no table {name!r}")
        self._check_unmounted(key[0], "rename a table")
        new_key = (key[0], new_name)
        validate_table_name(new_key)
        self._check_table_slot(new_key)
        members = [ref for ref in self._params if ref.table_key == key]

        def retarget(span: ReferenceSpan, target: Ref) -> str | None:
            if target.table_key != key:
                return None
            parts = span.text.split(".")
            if len(parts) == 1:
                return None  # a bare name stays in its own table
            parts[-2] = new_name
            return ".".join(parts)

        def action(work: _Work) -> None:
            originals = {ref: self._params[ref] for ref in members}
            rewritten = self._rewrites(self._referrers(members) | set(members), retarget)
            description = self._tables.pop(key)
            self._tables[new_key] = description
            work.tables_changed = True

            def undo_table() -> None:
                self._tables.pop(new_key, None)
                self._tables[key] = description

            work.undo.append(undo_table)
            for ref in members:
                self._put(work, ref, None)
            for ref, param in rewritten.items():
                if ref not in originals:
                    self._put(work, ref, param)
            for ref in members:
                moved = Ref(key[0], new_name, ref.name)
                self._put(work, moved, rewritten.get(ref, originals[ref]))
            work.operations.append(
                Operation(OperationKind.RENAME_TABLE, name, {"to": qualified_table(new_key)})
            )

        self._write(action)

    @_locked
    def set_table_description(self, name: str, description: str) -> None:
        """Replace the description of the table ``name``."""
        key = split_table(name)
        if key not in self._tables:
            raise ModelError(f"no table {name!r}")
        self._check_unmounted(key[0], "describe a table")

        def action(work: _Work) -> None:
            previous = self._tables[key]
            self._tables[key] = description
            work.tables_changed = True
            work.undo.append(lambda: self._tables.__setitem__(key, previous))
            work.operations.append(Operation(OperationKind.SET_TABLE_DESCRIPTION, name))

        self._write(action)

    # --- parameters ----------------------------------------------------------------------
    @_locked
    def set(
        self,
        ref: str,
        expression: str,
        *,
        type: ParamType | None = None,
        unit: str | None = None,
        description: str | None = None,
        tags: Iterable[str] | None = None,
        locked: bool | None = None,
        tolerance: ToleranceSpec | None = None,
        uncertainty: str | None = None,
        min: str | None = None,
        max: str | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        """Create or update the parameter ``ref`` (``table.name`` / ``ns.table.name``).

        ``None`` keeps the current value of a field; ``""`` clears ``unit``, ``tolerance``,
        ``uncertainty``, ``min`` and ``max``. ``meta`` replaces the free-form metadata.
        ``tolerance`` is one expression (symmetric) or signed ``(upper, lower)`` deviations
        (ADR-0017). A bare number takes the declared unit (``"120"`` with ``unit="mm"`` is
        stored as ``120[mm]``, REQ-PAR-008). Raises
        :class:`~cosmovars.errors.ExpressionError` for invalid syntax and
        :class:`~cosmovars.errors.UnitError` for unknown units (ADR-0002).
        """
        target = Ref.parse(ref)
        if target.table_key not in self._tables:
            raise ModelError(f"no table {qualified_table(target.table_key)!r}")
        # Texts are stored without the spaces around them (a cell pasted from a sheet).
        expression = _trimmed(expression)
        uncertainty, min, max = _trimmed(uncertainty), _trimmed(min), _trimmed(max)
        if isinstance(tolerance, tuple):
            tolerance = (_trimmed(tolerance[0]), _trimmed(tolerance[1]))
        else:
            tolerance = _trimmed(tolerance)
        existing = self._params.get(target)
        if existing is not None and existing.locked:
            raise LockedParameterError(f"{ref} is locked: unlock it before editing")
        mount = self._mount_of(target.path)
        if mount is not None:
            if existing is None:
                raise ModelError(
                    f"no parameter {ref!r} in the mount {mount!r}: a mount takes no new "
                    "parameters, only overrides of its own"
                )
            if locked is not None and locked != existing.locked:
                raise ModelError(f"{ref} is mounted: an override cannot lock or unlock it")
        new_type = type if type is not None else (existing.type if existing else ParamType.FLOAT)
        new_unit = (unit or None) if unit is not None else (existing.unit if existing else None)
        param = Parameter(
            target.name,
            expression,
            type=new_type,
            unit=new_unit,
            description=description
            if description is not None
            else (existing.description if existing else ""),
            tags=frozenset(tags)
            if tags is not None
            else (existing.tags if existing else frozenset()),
            locked=locked if locked is not None else (existing.locked if existing else False),
            tolerance=(tolerance_pair(tolerance) if tolerance else None)
            if tolerance is not None
            else (existing.tolerance if existing else None),
            uncertainty=(uncertainty or None)
            if uncertainty is not None
            else (existing.uncertainty if existing else None),
            min=(min or None) if min is not None else (existing.min if existing else None),
            max=(max or None) if max is not None else (existing.max if existing else None),
            meta=meta if meta is not None else (existing.meta if existing else {}),
        )
        self._validate_syntax(param)
        param = self._completed(param, target, tolerance, uncertainty, min, max)

        def action(work: _Work) -> None:
            work.operations.append(Operation(OperationKind.SET, str(target)))
            self._put(work, target, param)

        self._write(action)

    def _completed(
        self,
        param: Parameter,
        target: Ref,
        tolerance: ToleranceSpec | None,
        uncertainty: str | None,
        min: str | None,
        max: str | None,
    ) -> Parameter:
        """``param`` with the bare literals of the texts given in this write completed."""
        if param.type is ParamType.STR:
            return param
        unit = param.unit

        def done(text: str) -> str:
            return self._complete(text, target, unit)

        return dataclasses.replace(
            param,
            expression=done(param.expression),
            # Completed as written, before a symmetric tolerance becomes ``(t, -(t))``.
            tolerance=param.tolerance
            if not tolerance
            else tolerance_pair(
                done(tolerance)
                if isinstance(tolerance, str)
                else (done(tolerance[0]), done(tolerance[1]))
            ),
            uncertainty=param.uncertainty
            if uncertainty is None or param.uncertainty is None
            else done(param.uncertainty),
            min=param.min if min is None or param.min is None else done(param.min),
            max=param.max if max is None or param.max is None else done(param.max),
        )

    def _validate_syntax(self, param: Parameter) -> None:
        """Parse every expression and check the units they name (before any change)."""
        units = self._unit_system()
        texts = [param.expression] + [t for name in FIELDS for t in _field_texts(param, name)]
        names = [unit for text in texts for unit in parse(text).units]
        if param.unit:
            names.append(param.unit)
        for name in dict.fromkeys(names):
            units.parse_unit(name)

    @_locked
    def delete(self, ref: str) -> None:
        """Delete a parameter; its dependents end up in error (ADR-0005)."""
        target = Ref.parse(ref)
        existing = self._params.get(target)
        if existing is None:
            raise ModelError(f"no parameter {ref!r}")
        self._check_unmounted(target.path, "delete a parameter")
        if existing.locked:
            raise LockedParameterError(f"{ref} is locked: unlock it before deleting")

        def action(work: _Work) -> None:
            work.operations.append(Operation(OperationKind.DELETE, str(target)))
            self._put(work, target, None)

        self._write(action)

    def lock(self, ref: str) -> None:
        """Make a parameter a constant: ``set``, ``delete`` and ``rename`` are refused."""
        self._set_locked(ref, True)

    def unlock(self, ref: str) -> None:
        """Allow editing a locked parameter again; recorded as its own change."""
        self._set_locked(ref, False)

    @_locked
    def _set_locked(self, ref: str, locked: bool) -> None:
        target = Ref.parse(ref)
        existing = self._params.get(target)
        if existing is None:
            raise ModelError(f"no parameter {ref!r}")
        self._check_unmounted(target.path, "lock or unlock a parameter")
        if existing.locked == locked:
            return
        updated = dataclasses.replace(existing, locked=locked)

        def action(work: _Work) -> None:
            kind = OperationKind.LOCK if locked else OperationKind.UNLOCK
            work.operations.append(Operation(kind, str(target)))
            self._put(work, target, updated, evaluate=False)

        self._write(action)

    @_locked
    def rename(self, ref: str, new_name: str) -> None:
        """Rename a parameter, rewriting every reference in the store (ADR-0005)."""
        target = Ref.parse(ref)
        existing = self._params.get(target)
        if existing is None:
            raise ModelError(f"no parameter {ref!r}")
        self._check_unmounted(target.path, "rename a parameter")
        if existing.locked:
            raise LockedParameterError(f"{ref} is locked: unlock it before renaming")
        renamed = Ref(target.path, target.table, new_name)
        if renamed in self._params:
            raise ModelError(f"{renamed} already exists")
        dataclasses.replace(existing, name=new_name)  # validates the new name

        def retarget(span: ReferenceSpan, found: Ref) -> str | None:
            if found != target:
                return None
            parts = span.text.split(".")
            parts[-1] = new_name
            return ".".join(parts)

        def action(work: _Work) -> None:
            rewritten = self._rewrites(self._referrers([target]) | {target}, retarget)
            work.operations.append(
                Operation(OperationKind.RENAME, str(target), {"to": str(renamed)})
            )
            self._put(work, target, None)
            for other, param in rewritten.items():
                if other != target:
                    self._put(work, other, param)
            self._put(
                work, renamed, dataclasses.replace(rewritten.get(target, existing), name=new_name)
            )

        self._write(action)

    def _mount_of(self, path: NamespacePath) -> str | None:
        """The mount ``path`` is in, if any."""
        return path[0] if path and path[0] in self._mounts else None

    def _check_unmounted(self, path: NamespacePath, what: str) -> None:
        """Refuse to ``what`` inside a mount: it is read-only but for overrides of its
        parameters with :meth:`set` (ADR-0015)."""
        mount = self._mount_of(path)
        if mount is not None:
            raise ModelError(
                f"cannot {what} in the mount {mount!r}: a mount is read-only; override its "
                "parameters with set() and release them with reset()"
            )

    def _referrers(self, targets: Iterable[Ref]) -> builtins.set[Ref]:
        """Parameters whose expressions or fields reference any of ``targets``."""
        found: builtins.set[Ref] = builtins.set()
        for target in targets:
            for node in self._graph.dependents(target):
                found.add(node.ref if isinstance(node, FieldRef) else node)
        return found

    def _rewrites(
        self, refs: Iterable[Ref], rewrite: Callable[[ReferenceSpan, Ref], str | None]
    ) -> dict[Ref, Parameter]:
        """The parameters among ``refs`` whose references ``rewrite`` changes."""
        result: dict[Ref, Parameter] = {}
        for ref in refs:
            param = self._params.get(ref)
            if param is None:
                continue

            def edit(text: str, ref: Ref = ref) -> str:
                return rewrite_references(
                    parse(text),
                    lambda span: rewrite(span, resolve_reference(span.text, ref, self._mounts)),
                )

            changed = _edit(param, edit)
            if changed != param:
                result[ref] = changed
        return result

    # --- sessions and variants (ADR-0007) ----------------------------------------------
    def session(self) -> Session:
        """Open an isolated session over the current head (ADR-0007).

        The session edits a private copy of the definitions and the graph, evaluated
        without the store lock; its changes reach the store only when it commits. The copy
        is taken from the working state, so this waits for a :meth:`transaction` open in
        another thread to end. A session may be used from several threads.
        """
        return _StoreSession(self, self._fork())

    @_locked
    def _fork(self, refusal: str = "cannot open a session inside a transaction") -> Store:
        """A private copy of this store for a session: its writes publish no revision."""
        fork = self._copy(MemoryBackend(), refusal)
        fork.strict = False  # the policy applies when the session commits
        fork._overlay = _OverlayLog(self._published)
        return fork

    def _copy(self, backend: Backend, refusal: str) -> Store:
        """A private copy of the published state of this store, writing to ``backend``.
        Raises ``ModelError(refusal)`` inside a transaction. Under the lock."""
        if self._work is not None:
            raise ModelError(refusal)
        # No write is in progress, so the working state is the published one.
        copy = Store.__new__(Store)
        copy.backend = backend
        copy.strict = self.strict
        copy._units = self._unit_system()
        copy._lock = threading.RLock()
        copy._tables = dict(self._tables)
        copy._params = dict(self._params)
        copy._graph = self._graph.copy()
        copy._work = None
        copy._overlay = None
        copy._variant_of = None
        copy._variants = {}
        copy._mounts = dict(self._mounts)
        copy._semantics = self._semantics
        copy._header = self._header
        copy._pinned = self._pinned
        copy._head = self._head
        copy._snapshot = self._snapshot
        copy._default_units = self._default_units
        copy._published = self._published
        return copy

    @_locked
    def _overlaid(
        self,
        overlay: VariantOverlay,
        line: Backend,
        head: int | None,
        main: Store,
        refusal: str = "cannot read a variant inside a transaction",
    ) -> Store:
        """The private store of a variant: the published state of this store (its base)
        with ``overlay`` over it, evaluated incrementally (ADR-0007). Its writes are
        revisions of the variant, sent to ``line``; ``head`` is the variant's last one and
        ``main`` the store the variant belongs to, whose policy and semantics apply.

        An override whose table the base deleted keeps that table in the variant
        (REQ-OVL-011).
        """
        space = self._copy(line, refusal)
        space.strict = main.strict
        space._semantics = main._semantics
        space._header = main._header
        space._pinned = main._pinned
        space._head = head
        space._variant_of = self._published
        work = _Work()
        for key, description in overlay.tables.items():
            if description is not None and space._tables.get(key) != description:
                space._set_table(work, key, description)
        for ref, param in overlay.params.items():
            if param is not None and ref.table_key not in space._tables:
                space._set_table(work, ref.table_key, "")
            if space._params.get(ref) != param:
                space._put(work, ref, param)
        for key, description in overlay.tables.items():
            if description is None and key in space._tables:
                for ref in [r for r in space._params if r.table_key == key]:
                    space._put(work, ref, None)
                space._set_table(work, key, None)
        snapshot = space._snapshot
        if work.changed:
            snapshot = space._evaluate(snapshot, work.changed)
            snapshot.revision = self._published.head
        space._install(work, snapshot)
        return space

    def _advance(self, base: _Published, overlay: VariantOverlay, main: Store) -> None:
        """Move the private store of a variant onto a newer ``base`` (ADR-0006): what the
        base changed since, except what the overlay overrides, evaluated incrementally
        from the variant's own values, like a write. A table the base deleted stays while
        an override lives in it (REQ-OVL-011)."""
        with self._lock:
            old = self._variant_of
            assert old is not None
            kept = {ref.table_key for ref, param in overlay.params.items() if param is not None}
            work = _Work()
            tables = [
                key
                for key in {*old.tables, *base.tables}
                if key not in overlay.tables and old.tables.get(key) != base.tables.get(key)
            ]
            for key in tables:
                if base.tables.get(key) is not None:
                    self._set_table(work, key, base.tables[key])
            for ref in _changed(old.params, base.params):
                if ref not in overlay.params and overlay.tables.get(ref.table_key, "") is not None:
                    self._put(work, ref, base.params.get(ref))
            for key in tables:
                if base.tables.get(key) is None and key not in kept:
                    self._set_table(work, key, None)
            self._default_units = base.default_units
            self._semantics = main._semantics
            self._header = main._header
            self._pinned = main._pinned
            self._variant_of = base
            self._mounts = dict(base.mounts)
            snapshot = self._snapshot
            if work.changed:
                snapshot = self._evaluate(snapshot, work.changed)
                snapshot.revision = base.head
            else:
                snapshot = snapshot.with_revision(base.head)
            self._install(work, snapshot)

    def _commit_overlay(
        self,
        overlay: Overlay,
        message: str,
        *,
        on_conflict: OnConflict,
        strict: Strict | None,
        author: str | None,
    ) -> CommitReport:
        """Apply a session's changes as one revision, rebased on the head, and close the
        session (ADR-0007). Locks: the session's first, then the store's."""
        fork, log = self._overlay_of(overlay)
        with fork._lock:
            return self._commit_locked(fork, log, message, on_conflict, strict, author)

    def _commit_locked(
        self,
        fork: Store,
        log: _OverlayLog,
        message: str,
        on_conflict: OnConflict,
        strict: Strict | None,
        author: str | None,
    ) -> CommitReport:
        # Evaluate in the session, outside the store lock (REQ-CON-004): a commit over its
        # own base publishes those values; a rebased one needs them for the report.
        fork._settle()
        with self._lock:
            if log.closed:
                raise ModelError(_CLOSED)
            if self._work is not None:
                raise ModelError("cannot commit a session inside a transaction")
            head = self._published
            every = self._conflicts(fork._published, log, head)
            pending = [c for c in every if not _settled(log, c)]
            if pending and on_conflict == "fail":
                raise ConflictError([c.ref for c in pending])
            dropped = pending if on_conflict == "theirs" else []
            work = _Work(operations=list(log.operations))
            try:
                self._apply_overlay(work, fork._published, log, every, dropped)
                own = (fork._snapshot, log.evaluated) if head is log.base else None
                new_errors = self._publish(
                    work, message, strict=strict, author=author or "", evaluated=own
                )
            except BaseException:
                self._rollback(work)
                raise
            after = self._published
            log.closed = True
        # Outside the store lock: published states never change, nor does a closed session.
        rebased = head is not log.base
        return CommitReport(
            revision=after.head,
            rebased=rebased,
            # Without a rebase the session already saw exactly what was published.
            changed_values=_value_changes(fork._published.snapshot, after.snapshot)
            if rebased
            else {},
            new_errors=new_errors,
        )

    def _overlay_of(self, overlay: Overlay) -> tuple[Store, _OverlayLog]:
        if not isinstance(overlay, _StoreSession) or not overlay._commits_into(self):
            raise ModelError("the session belongs to another store")
        fork = overlay._writer()
        assert fork._overlay is not None
        return fork, fork._overlay

    def _conflicts(self, ours: _Published, log: _OverlayLog, head: _Published) -> list[Conflict]:
        """What the session and ``head`` both changed since the base, differently,
        including the conflicts already resolved as "ours" (ADR-0007).

        Reads only published states, which never change: no lock needed. A table in
        conflict covers its parameters: they are not listed on their own.
        """
        base = log.base
        if head is base:
            return []
        mine = {ref for ref in log.defined if ours.params.get(ref) != base.params.get(ref)}
        mine_tables = {ref.table_key for ref in mine}
        theirs_tables = {ref.table_key for ref in _changed(base.params, head.params)}
        found: list[Conflict] = []
        for key in sorted({*base.tables, *ours.tables, *head.tables}):
            b, s, h = base.tables.get(key), ours.tables.get(key), head.tables.get(key)
            if (
                (s != b and h != b and s != h)
                or (b is not None and s is None and h is not None and key in theirs_tables)
                or (b is not None and h is None and s is not None and key in mine_tables)
            ):
                found.append(Conflict(Entity.TABLE, qualified_table(key), b, s, h))
        in_conflict = {split_table(c.ref) for c in found}
        for ref in sorted(mine):
            pb, ps, ph = base.params.get(ref), ours.params.get(ref), head.params.get(ref)
            if ph != pb and ph != ps and ref.table_key not in in_conflict:
                found.append(Conflict(Entity.PARAMETER, str(ref), pb, ps, ph))
        return found

    def _resolve(
        self, overlay: Overlay, resolution: Mapping[str, Literal["ours", "theirs"]]
    ) -> None:
        """Resolve conflicts of a session one by one (``Session.apply``)."""
        fork, log = self._overlay_of(overlay)
        with fork._lock:
            self._resolve_locked(fork, log, resolution)

    def _resolve_locked(
        self, fork: Store, log: _OverlayLog, resolution: Mapping[str, Literal["ours", "theirs"]]
    ) -> None:
        if log.closed:
            raise ModelError(_CLOSED)
        head = self._published
        by_ref: dict[str, Conflict] = {}
        for conflict in self._conflicts(fork._published, log, head):
            if conflict.ref in by_ref:
                raise ModelError(f"{conflict.ref!r} names a table and a parameter in conflict")
            by_ref[conflict.ref] = conflict
        missing = [ref for ref in resolution if ref not in by_ref]
        if missing:
            raise ModelError("no conflict on " + ", ".join(map(repr, missing)))
        for ref, choice in resolution.items():
            conflict = by_ref[ref]
            key = (conflict.entity, conflict.ref)
            if choice == "ours":
                log.resolved[key] = conflict.theirs
            elif choice == "theirs":
                log.resolved.pop(key, None)
                fork._adopt(conflict, head)
            else:
                raise ModelError(f"resolve {ref!r} as 'ours' or 'theirs', not {choice!r}")

    def _adopt(self, conflict: Conflict, head: _Published) -> None:
        """In a session's private store: take the head's version of a conflict."""
        if conflict.entity is Entity.PARAMETER:
            ref = Ref.parse(conflict.ref)
            self._write(lambda work: self._put(work, ref, conflict.theirs))
            return
        key = split_table(conflict.ref)
        refs = {r for r in self._params if r.table_key == key}
        refs |= {r for r in head.params.flat() if r.table_key == key}

        def action(work: _Work) -> None:
            if conflict.theirs is not None:
                self._set_table(work, key, conflict.theirs)
            for ref in sorted(refs):
                self._put(work, ref, head.params.get(ref))
            if conflict.theirs is None:
                self._set_table(work, key, None)

        self._write(action)

    def _apply_overlay(
        self,
        work: _Work,
        ours: _Published,
        log: _OverlayLog,
        conflicts: list[Conflict],
        dropped: list[Conflict],
    ) -> None:
        """Install on the head what the session changed against its base, except what
        ``dropped`` gives to the head.

        Tables that appear or change first, so that parameters link to them; then
        parameters; then tables that go, with whatever the head left in them. Settings
        (default units) are not editable in a session. A table in conflict keeps the
        session's version even where the session did not change it (the head deleted it,
        the session kept using it).
        """
        base = log.base
        recreate = {split_table(c.ref) for c in conflicts if c.entity is Entity.TABLE}
        keep_head_entry = {split_table(c.ref) for c in dropped if c.entity is Entity.TABLE}
        keep_head_content = {
            split_table(c.ref)
            for c in dropped
            if c.entity is Entity.TABLE and (c.ours is None or c.theirs is None)
        }
        keep_head_params = {Ref.parse(c.ref) for c in dropped if c.entity is Entity.PARAMETER}
        for key, description in ours.tables.items():
            if key in keep_head_entry or description == self._tables.get(key):
                continue
            if description != base.tables.get(key) or key in recreate:
                self._set_table(work, key, description)
        for ref in log.defined:
            param, before = ours.params.get(ref), base.params.get(ref)
            if param == before or ref in keep_head_params:
                continue
            if ref.table_key in keep_head_content:
                continue
            self._replace(work, ref, param, before)
        for key in base.tables:
            if key in ours.tables or key in keep_head_entry or key not in self._tables:
                continue
            for ref in [r for r in self._params if r.table_key == key]:
                self._replace(work, ref, None, base.params.get(ref))
            self._set_table(work, key, None)

    def _replace(
        self, work: _Work, ref: Ref, param: Parameter | None, base: Parameter | None
    ) -> None:
        """Write a session's version of ``ref`` over the head's, unless they are equal.
        A parameter locked in the head after the session began wins (ADR-0007)."""
        current = self._params.get(ref)
        if param == current:
            return
        if current is not None and current.locked and current != base:
            raise LockedParameterError(f"{ref} was locked after the session began")
        self._put(work, ref, param)

    def _set_table(self, work: _Work, key: TableKey, description: str | None) -> None:
        """Create, describe or (with ``None``) remove a table, undoably."""
        previous = self._tables.get(key)

        def undo() -> None:
            if previous is None:
                self._tables.pop(key, None)
            else:
                self._tables[key] = previous

        work.undo.append(undo)
        work.tables_changed = True
        if description is None:
            self._tables.pop(key, None)
        else:
            self._tables[key] = description

    def create_variant(
        self,
        name: str,
        *,
        track: Track = "head",
        message: str = "",
        author: str | None = None,
    ) -> Variant:
        """Create the persistent variant ``name`` and return it (REQ-OVL-005, ADR-0007).

        ``track="head"`` follows the main line; a revision id or a tag name pins it there
        (REQ-OVL-010). Names follow the rules of tag names, in their own namespace. Raises
        :class:`~cosmovars.errors.ModelError` for an invalid or taken name (ignoring
        case), an unknown revision or tag, or, in a jsonfile store, a revision that is
        neither the head nor tagged.
        """
        self.backend.create_variant(self._new_variant(name, track, message, author))
        return self.variant(name)

    def _new_variant(
        self, name: str, track: Track, message: str, author: str | None
    ) -> VariantRecord:
        """The record of a new, empty variant, after checking its name and ``track``."""
        validate_variant_name(name)
        if isinstance(track, int):
            if not self.backend.keeps_history:
                raise ModelError(pin_error("a variant"))
            if self.head is None or not 1 <= track <= self.head:
                raise ModelError(f"no revision r{track}")
        elif track != "head":
            self._main_tag(track)
        return VariantRecord(
            name=name,
            track=track,
            created=datetime.now(UTC),
            author=author or "",
            message=message,
            head=None,
            overlay=VariantOverlay(),
        )

    def _tracked(self, track: Track) -> Store:
        """The store a variant with this ``track`` reads its base from: this one, or a
        pinned revision evaluated once (its definitions, not the frozen values of a tag;
        those of a tag are read by its name, which every backend keeps)."""
        if track == "head":
            return self
        if isinstance(track, int):
            return _space(self.at(track))
        tag = self._main_tag(track)
        state = self.backend.read_tag(tag.name)
        view = Store(_StateBackend(state), units=self._unit_system(), strict=False)
        if view._pinned != self._current_semantics():
            warnings.warn(
                _unavailable(f"the tag {tag.name!r}", view._pinned), SemanticsUnavailableWarning, 3
            )
        return view

    def _main_tag(self, name: str) -> Tag:
        """The tag ``name`` of the main line, which a variant can be pinned to; a tag of a
        variant raises :class:`~cosmovars.errors.ModelError`: no variants of variants."""
        tag = self.backend.tags().get(name)
        if tag is None:
            raise ModelError(f"no tag {name!r}")
        if tag.variant is not None:
            raise ModelError(
                f"the tag {name!r} is of the variant {tag.variant!r}: a variant can only be "
                "pinned to the main line"
            )
        return tag

    def variant(self, name: str) -> Variant:
        """The variant ``name``; :class:`~cosmovars.errors.ModelError` if there is none.
        The same object for the same name, shared by every thread."""
        with self._lock:
            found = self._variants.get(name)
            if found is None:
                record = self.backend.variants().get(name)
                if record is None:
                    raise ModelError(f"no variant {name!r}")
                found = self._variants[name] = _StoreVariant(self, record)
            return found

    def variants(self, *, archived: bool = False) -> list[str]:
        """Names of the variants, sorted; archived ones too with ``archived=True``."""
        found = self.backend.variants()
        return sorted(name for name, v in found.items() if archived or not v.archived)

    # --- history (ADR-0008) --------------------------------------------------------------
    def log(self, *, limit: int | None = None) -> list[Revision]:
        """History of the main line, newest first: the last ``limit`` revisions, or all.

        Raises :class:`~cosmovars.errors.ModelError` for a jsonfile store, whose history
        lives in git (REQ-VER-002).
        """
        head = self.head
        since = None if limit is None or head is None else max(head - limit, 0)
        return list(reversed(self.backend.revisions(since)))

    def at(self, revision: int | str) -> RevisionView:
        """Read-only view of the store at a revision id or tag name (REQ-VER-002). A tag
        of a variant shows that variant as it was tagged (the view's ``variant`` and
        ``base_revision`` say so); :meth:`Variant.at` reads its other revisions.

        Definitions come from the backend (from its closest full state, REQ-VER-008). A
        revision is evaluated with the semantics it recorded; when that one is not
        available, with the current one, and with a
        :class:`~cosmovars.errors.SemanticsUnavailableWarning` (ADR-0016). A tag shows its
        frozen values, not evaluated again (REQ-VER-007): ``at(tag.revision)`` evaluates
        them. Raises :class:`~cosmovars.errors.ModelError` for an unknown tag or a revision
        the backend does not have (a jsonfile store has only its head and the revisions of
        its tags).
        """
        view = self._at(revision)
        pinned = _space(view)._pinned
        if view.tag is None and pinned != self._current_semantics():
            warnings.warn(_unavailable(f"r{view.revision}", pinned), SemanticsUnavailableWarning, 2)
        return view

    def _at(self, revision: int | str) -> RevisionView:
        """:meth:`at` without the warning."""
        if isinstance(revision, str):
            tag = self.backend.tags().get(revision)
            if tag is None:
                raise ModelError(f"no tag {revision!r}")
            state = self.backend.read_tag(tag.name)
            frozen = Snapshot(tag.values, state.head)
            store = Store(_StateBackend(state, frozen), units=self._unit_system(), strict=False)
            return RevisionView(
                store, tag.revision, tag=tag.name, variant=tag.variant, base_revision=tag.base
            )
        with self._lock:
            if revision == self._published.head and self._work is None:
                return RevisionView(self._fork(), revision)  # values already evaluated
        state = self.backend.read(revision)
        view = Store(_StateBackend(state), units=self._unit_system(), strict=False)
        return RevisionView(view, revision)

    def diff(self, a: int | str, b: int | str) -> Diff:
        """Differences from revision ``a`` to revision ``b``: definitions, tables and the
        values that change (REQ-VER-004). ``a`` may come after ``b``. Either may be a tag
        of a variant, to compare scenarios."""
        before, after = _space(self.at(a))._published, _space(self.at(b))._published
        definitions = {
            str(ref): (before.params.get(ref), after.params.get(ref))
            for ref in sorted(_changed(before.params, after.params))
        }
        values = _value_changes(before.snapshot, after.snapshot)
        return Diff(definitions=definitions, values=values, tables=_table_changes(before, after))

    def revert(
        self,
        revision: int,
        *,
        message: str = "",
        on_conflict: OnConflict = "fail",
        author: str | None = None,
    ) -> CommitReport:
        """Undo ``revision`` with a new revision; history is never rewritten (REQ-VER-006).

        A three-way merge, like a session commit (ADR-0007): the base is the store after
        ``revision``, "ours" the store before it and "theirs" the head. What the head
        changed since, differently, is a conflict: ``on_conflict="fail"`` raises
        :class:`~cosmovars.errors.ConflictError`, ``"ours"`` undoes it anyway and
        ``"theirs"`` keeps the head's. A lock set in the head since then wins
        (:class:`~cosmovars.errors.LockedParameterError`). The report lists the values the
        revert changes. Raises :class:`~cosmovars.errors.ModelError` for a revision the
        backend does not have (a jsonfile store keeps no history).
        """
        found = self.backend.revisions(revision - 1, revision)
        if not found:
            raise ModelError(f"no revision r{revision}")
        target = found[0]
        if any(change.entity is Entity.MOUNT for change in target.changes):
            raise ModelError(f"r{revision} mounts or updates a mount: undo it with update_mount()")
        after = self.backend.read(revision)
        before, _ = apply_changes(after, target.changes, target.parent, reverse=True)
        log = _OverlayLog(_published_of(after))
        for change in target.changes:
            if change.entity in (Entity.PARAMETER, Entity.OVERRIDE):
                assert isinstance(change.key, Ref)
                log.defined[change.key] = None
        ours = _published_of(before)
        with self._lock:
            if self._work is not None:
                raise ModelError("cannot revert inside a transaction")
            head = self._published
            conflicts = self._conflicts(ours, log, head)
            if head.default_units not in (after.default_units, before.default_units):
                conflicts.append(
                    Conflict(
                        Entity.SETTING,
                        "default_units",
                        after.default_units,
                        before.default_units,
                        head.default_units,
                    )
                )
            if conflicts and on_conflict == "fail":
                raise ConflictError([c.ref for c in conflicts])
            dropped = conflicts if on_conflict == "theirs" else []
            keep_units = any(c.entity is Entity.SETTING for c in dropped)
            work = _Work(operations=[Operation(OperationKind.REVERT, f"r{revision}")])
            try:
                self._apply_overlay(work, ours, log, conflicts, dropped)
                if not keep_units and self._default_units != before.default_units:
                    previous_units = self._default_units
                    self._default_units = before.default_units
                    work.undo.append(lambda: setattr(self, "_default_units", previous_units))
                new_errors = self._publish(work, message, author=author or "")
            except BaseException:
                self._rollback(work)
                raise
            published = self._published
        return CommitReport(
            revision=published.head,
            changed_values=_value_changes(head.snapshot, published.snapshot),
            new_errors=new_errors,
        )

    def tag(
        self,
        name: str,
        *,
        revision: int | None = None,
        message: str = "",
        author: str | None = None,
    ) -> Tag:
        """Name a revision (the head by default) and freeze its resolved values, with the
        semantics and the package version that computed them (REQ-VER-003, REQ-VER-007).

        The values of the head are the published ones; an older revision is evaluated
        as :meth:`at` does. The tag records the semantics that computed its values: the
        current one, the only one available (ADR-0016). A tag is not a revision: the head
        does not move. Tags are immutable: they cannot be replaced or deleted.

        Raises :class:`~cosmovars.errors.ModelError` for an invalid name (letters, digits,
        ``.``, ``_`` and ``-``; never like a revision id, ``r42``), a name taken by
        another tag (ignoring case), an empty store or an unknown revision. Tags of
        variants (:meth:`Variant.tag`) share the namespace.
        """
        validate_tag_name(name)
        published = self._published
        if published.head is None:
            raise ModelError("the store has no revision to tag")
        if revision is None or revision == published.head:
            number, snapshot = published.head, published.snapshot
        else:
            number, snapshot = revision, _space(self.at(revision))._published.snapshot
        tag = Tag(
            name=name,
            revision=number,
            variant=None,
            values={ref: _frozen(v) for ref, v in snapshot.by_ref().items()},
            semantics=self._current_semantics(),
            package_version=__version__,
            created=datetime.now(UTC),
            author=author or "",
            message=message,
        )
        self.backend.save_tag(tag)
        return tag

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name, sorted: of the main line and of variants (``Tag.variant``)."""
        return dict(sorted(self.backend.tags().items()))

    # --- mounts (ADR-0015) ---------------------------------------------------------------
    def mount(
        self,
        name: str,
        source: Store | str | Path,
        *,
        track: Track | None = None,
        message: str = "",
        author: str | None = None,
    ) -> Mount:
        """Mount the store ``source`` (a store or its path) as the read-only namespace
        ``name`` of the root, in one revision (REQ-STO-001, REQ-STO-002).

        The host keeps a copy of the source's definitions, so it is self-contained; its
        expressions read ``root`` as the root of the mount, and the host refers to them as
        ``root.name.table.param``. ``track`` pins the mount to a revision id or tag name
        of the source, or makes it follow the head with ``"head"``; ``None`` pins it to
        the current head, or follows the head in a jsonfile source, whose revision ids are
        local to each working copy (a revision id raises ModelError there). A mount moves
        only with :meth:`update_mount`.

        Raises :class:`~cosmovars.errors.ModelError` for a name taken by a table, a
        namespace or another mount, a source that is this store, has mounts of its own,
        has no revision, or another semantics, a tag of a variant, or inside a
        transaction.
        """
        validate_mount_name(name)
        with self._lock:
            if self._work is not None:
                raise ModelError("cannot mount inside a transaction")
            if name in self._mounts:
                raise ModelError(f"{name!r} is mounted already")
            if any(key == ((), name) or key[0][:1] == (name,) for key in self._tables):
                raise ModelError(f"{name!r} is a table or a namespace of the store")
            mounted = self._read_source(name, self._source(source), track)
            work = _Work()
            detail = {"track": str(mounted.ref.track), "revision": str(mounted.ref.revision)}
            work.operations.append(Operation(OperationKind.MOUNT, name, detail))
            try:
                self._install_mount(work, name, mounted, {})
                self._publish(work, message, author=author or "")
            except BaseException:
                self._rollback(work)
                raise
        return self.mounts()[name]

    def update_mount(
        self,
        name: str,
        *,
        track: Track | None = None,
        source: Store | str | Path | None = None,
        on_conflict: OnConflict = "fail",
        strict: Strict | None = None,
        message: str = "",
        author: str | None = None,
    ) -> CommitReport:
        """Move the mount ``name`` to what ``track`` gives (as in :meth:`mount`), in one
        revision, and report the values that change (REQ-STO-003, REQ-STO-004).

        Without ``track`` a mount that follows the head moves to the source's last
        revision; a pinned one stays. ``source`` reads the source from somewhere else (it
        moved): it must be the same store. The host's overrides are merged three ways
        (ancestor: the old copy; theirs: the new one; ours: the override): one the source
        did not change, or that it no longer has (an orphan), is kept; one the source now
        defines the same way is released; one the source changed otherwise is a conflict:
        ``on_conflict="fail"`` raises :class:`~cosmovars.errors.ConflictError`, ``"ours"``
        keeps it and ``"theirs"`` releases it. A parameter the source locked releases its
        override with ``"theirs"`` and raises
        :class:`~cosmovars.errors.LockedParameterError` otherwise. ``strict`` as in a
        commit. Nothing changed, no revision.
        """
        with self._lock:
            if self._work is not None:
                raise ModelError("cannot update a mount inside a transaction")
            current = self._mounts.get(name)
            if current is None:
                raise ModelError(f"no mount {name!r}")
            if source is None:
                if not current.ref.source:
                    raise ModelError(
                        f"the source of the mount {name!r} has no path: give it with source="
                    )
                source = self._source_path(current.ref.source)
            found = self._source(source)
            if found.store_id != current.ref.store_id:
                raise ModelError(f"{found.where} is not the store mounted as {name!r}")
            mounted = self._read_source(name, found, current.ref.track if track is None else track)
            keep: dict[Ref, Parameter] = {}
            conflicts: list[str] = []
            for ref, ours in self._params.items():
                if not ref.path or ref.path[0] != name:
                    continue
                ancestor, theirs = current.params.get(ref), mounted.params.get(ref)
                if ours == ancestor:
                    continue  # not an override
                if theirs is None or theirs == ancestor:
                    keep[ref] = ours
                elif theirs.locked:
                    if on_conflict != "theirs":
                        raise LockedParameterError(
                            f"{ref} is locked in the source: release the override with "
                            "on_conflict='theirs'"
                        )
                elif theirs != ours:
                    conflicts.append(str(ref))
                    if on_conflict == "ours":
                        keep[ref] = ours
            if conflicts and on_conflict == "fail":
                raise ConflictError(conflicts)
            before = self._published
            work = _Work()
            detail = {"track": str(mounted.ref.track), "revision": str(mounted.ref.revision)}
            work.operations.append(Operation(OperationKind.UPDATE_MOUNT, name, detail))
            try:
                self._install_mount(work, name, mounted, keep)
                new_errors = self._publish(work, message, strict=strict, author=author or "")
            except BaseException:
                self._rollback(work)
                raise
            published = self._published
        return CommitReport(
            revision=published.head,
            changed_values=_value_changes(before.snapshot, published.snapshot),
            new_errors=new_errors,
        )

    def mounts(self) -> Mapping[str, Mount]:
        """All mounts by name, sorted, as published (:class:`~cosmovars.Mount`)."""
        published = self._published
        result: dict[str, Mount] = {}
        for name, mounted in sorted(published.mounts.items()):
            definitions: dict[str, Table] = {}
            for key, description in sorted(mounted.tables.items()):
                members = {
                    ref.name: param for ref, param in mounted.params.items() if ref.table_key == key
                }
                inner = (key[0][1:], key[1])
                definitions[qualified_table(inner)] = Table(
                    key[1], key[0][1:], description, members
                )
            overrides: dict[str, Parameter] = {}
            orphans: list[str] = []
            for ref, param in published.params.flat().items():
                if not ref.path or ref.path[0] != name or param == mounted.params.get(ref):
                    continue
                inner_ref = str(Ref(ref.path[1:], ref.table, ref.name))
                overrides[inner_ref] = param
                if ref not in mounted.params:
                    orphans.append(inner_ref)
            mount_ref = mounted.ref
            result[name] = Mount(
                name=name,
                source=mount_ref.source,
                store_id=mount_ref.store_id,
                track=mount_ref.track,
                revision=mount_ref.revision,
                definitions=definitions,
                overrides=dict(sorted(overrides.items())),
                orphans=tuple(sorted(orphans)),
            )
        return result

    @_locked
    def reset(self, ref: str) -> None:
        """Release the override of the mounted parameter ``ref``: it takes the source's
        definition again, or disappears if the source no longer has it (an orphan). One
        revision. Raises :class:`~cosmovars.errors.ModelError` if the store does not
        override it (ADR-0015)."""
        target = Ref.parse(ref)
        mount = self._mount_of(target.path)
        if mount is None:
            raise ModelError(f"{ref!r} is not a mounted parameter")
        mounted = self._mounts[mount]
        param = mounted.params.get(target)
        if target not in self._params or self._params[target] == param:
            raise ModelError(f"the store does not override {ref!r}")
        key = target.table_key

        def action(work: _Work) -> None:
            work.operations.append(Operation(OperationKind.RESET, str(target)))
            self._put(work, target, param)
            if key not in mounted.tables and not any(r.table_key == key for r in self._params):
                self._set_table(work, key, None)

        self._write(action)

    def _source(self, source: Store | str | Path) -> _Source:
        """The source of a mount, given as a store or its path (ADR-0015)."""
        if isinstance(source, Store):
            if source is self:
                raise ModelError("a store cannot mount itself")
            path = getattr(source.backend, "path", None)
            text = self._source_text(path) if isinstance(path, Path) else ""
            published = source._published
            return _Source(source.backend, text, source.header.store_id, published.head)
        path = Path(source)
        if not path.exists():
            raise ModelError(f"no store at {path}")
        backend: Backend = (
            SQLiteBackend(path) if path.suffix == ".sqlite3" else JsonFileBackend(path)
        )
        state = backend.load()
        return _Source(backend, self._source_text(path), state.header.store_id, state.head)

    def _host_dir(self) -> Path | None:
        """The folder the host's file is in, if it has one."""
        path = getattr(self.backend, "path", None)
        return path.resolve().parent if isinstance(path, Path) else None

    def _source_text(self, path: Path) -> str:
        """``path`` as the host keeps it (see :meth:`_source`)."""
        absolute = path.resolve()
        host = self._host_dir()
        if host is not None:
            try:
                return Path(os.path.relpath(absolute, host)).as_posix()
            except ValueError:  # another drive (Windows)
                pass
        return absolute.as_posix()

    def _source_path(self, text: str) -> Path:
        """The path a kept source path (:meth:`_source_text`) names."""
        path = Path(text)
        host = self._host_dir()
        return path if path.is_absolute() or host is None else host / path

    def _read_source(self, name: str, source: _Source, track: Track | None) -> _Mounted:
        """What the mount ``name`` holds following ``track`` in ``source``: its reference
        and its copy, under the namespace ``name`` (ADR-0015)."""
        if source.store_id == self._header.store_id:
            raise ModelError("a store cannot mount itself")
        backend, text, head = source.backend, source.where, source.head
        if head is None:
            raise ModelError(f"{text} has no revision to mount")
        if track is None or track == "head":
            revision = head
            state = backend.read(revision)
        elif isinstance(track, int):
            if not backend.keeps_history:
                raise ModelError(pin_error("a mount"))
            revision = track
            state = backend.read(revision)
        else:
            tag = backend.tags().get(track)
            if tag is None:
                raise ModelError(f"no tag {track!r} in {text}")
            if tag.variant is not None:
                raise ModelError(
                    f"{track!r} is a tag of the variant {tag.variant!r}: a mount follows "
                    "the main line"
                )
            revision = tag.revision
            state = backend.read_tag(tag.name)
        if state.mounts:
            raise ModelError(f"{text} has mounts: mounts do not nest")
        if state.header.semantics != self._header.semantics:
            raise ModelError(
                f"r{revision} of {text} has the semantics "
                f"{_describe(state.header.semantics)}, the store "
                f"{_describe(self._header.semantics)}"
            )
        tables: dict[TableKey, str] = {}
        params: dict[Ref, Parameter] = {}
        for key, table in state.tables.items():
            if len(key[0]) + 1 > MAX_NAMESPACE_DEPTH:
                raise ModelError(
                    f"{qualified_table(key)!r} is too deep to mount: at most "
                    f"{MAX_NAMESPACE_DEPTH} nested namespaces"
                )
            new_key = ((name, *key[0]), key[1])
            tables[new_key] = table.description
            for param_name, param in table.parameters.items():
                params[Ref(new_key[0], new_key[1], param_name)] = param
        if track is None:  # the current head, by id where ids are kept (not in jsonfile)
            track = head if backend.keeps_history else "head"
        ref = MountRef(source.text, source.store_id, track, revision)
        return _Mounted(ref, params, tables)

    def _install_mount(
        self, work: _Work, name: str, mounted: _Mounted, keep: Mapping[Ref, Parameter]
    ) -> None:
        """Make ``mounted`` the mount ``name``: its copy with the overrides ``keep`` over
        it, undoably. An orphan override keeps its table, with no description."""
        previous = self._mounts.get(name)

        def undo() -> None:
            if previous is None:
                self._mounts.pop(name, None)
            else:
                self._mounts[name] = previous

        work.undo.append(undo)
        # First, so that the parameters installed resolve ``root`` inside the mount.
        self._mounts[name] = mounted
        tables = dict(mounted.tables)
        for ref in keep:
            tables.setdefault(ref.table_key, "")
        params = {**mounted.params, **keep}
        for ref in [r for r in self._params if r.path[:1] == (name,) and r not in params]:
            self._put(work, ref, None)
        for key, description in sorted(tables.items()):
            if self._tables.get(key) != description:
                self._set_table(work, key, description)
        for ref, param in sorted(params.items()):
            if self._params.get(ref) != param:
                self._put(work, ref, param)
        for key in [k for k in self._tables if k[0][:1] == (name,) and k not in tables]:
            self._set_table(work, key, None)

    # --- semantics (ADR-0016) ------------------------------------------------------------
    def adopt_semantics(
        self, semantics: Semantics, *, message: str = "", author: str | None = None
    ) -> SemanticsReport:
        """Pin the store to ``semantics`` with a new revision, and report the values that
        change (REQ-SEM-006, REQ-SEM-007).

        Only the current semantics (:func:`~cosmovars.current_semantics`) is available;
        any other raises :class:`~cosmovars.errors.ModelError`. A store pinned to a
        semantics that is not available evaluates with the current one and takes no writes
        until it adopts it. The report compares the values of the head before and after,
        and the frozen values of every tag of another semantics with its revision
        evaluated with the new one. Adopting the semantics the store is pinned to creates
        no revision.
        """
        current = self._current_semantics()
        if semantics != current:
            raise ModelError(
                f"semantics {_describe(semantics)} is not available: this cosmovars "
                f"evaluates with {_describe(current)} only"
            )
        with self._lock:
            if self._work is not None:
                raise ModelError("cannot adopt a semantics inside a transaction")
            before = self._published
            previous = self._pinned
            if previous != semantics:
                header = self._header
                work = _Work(operations=[Operation(OperationKind.SEMANTICS)])
                self._header = dataclasses.replace(header, semantics=semantics)
                work.undo.append(lambda: setattr(self, "_header", header))
                try:
                    self._publish(work, message, author=author or "")
                except BaseException:
                    self._rollback(work)
                    raise
            published = self._published
        tags: dict[str, dict[str, tuple[Any, Any]]] = {}
        for name, tag in self.tags().items():
            if tag.semantics == semantics:
                continue  # its values were computed with it
            state = self.backend.read_tag(name)
            view = Store(_StateBackend(state), units=self._unit_system(), strict=False)
            evaluated = view._published.snapshot
            changes = _value_changes(Snapshot(tag.values, tag.revision), evaluated)
            if changes:
                tags[name] = changes
        return SemanticsReport(
            revision=published.head,
            previous=previous,
            semantics=semantics,
            changed_values=_value_changes(before.snapshot, published.snapshot),
            tags=tags,
        )


@dataclass(frozen=True, slots=True)
class SemanticsReport:
    """Outcome of :meth:`Store.adopt_semantics` (ADR-0016)."""

    #: Head after adopting (the same as before if the store was pinned to it already).
    revision: int | None
    #: The semantics the store was pinned to.
    previous: Semantics
    #: The semantics adopted.
    semantics: Semantics
    #: Values of the head that change: ``ref -> (before, after)``. Empty while the
    #: previous semantics is not available: the store already evaluated with the new one.
    changed_values: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    #: Tags whose frozen values differ from their revision evaluated with the new
    #: semantics: ``tag -> {ref: (frozen value, evaluated value)}``.
    tags: Mapping[str, Mapping[str, tuple[Any, Any]]] = field(default_factory=dict)


class _StateBackend(MemoryBackend):
    """Hands a store the definitions of one revision, for :class:`RevisionView`, and the
    ``frozen`` values of a tag, which the store shows instead of evaluating."""

    def __init__(self, state: StoreState, frozen: Snapshot | None = None) -> None:
        super().__init__()
        self._state = state
        self.frozen = frozen

    def load(self) -> StoreState:
        return self._state

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        raise ModelError("a revision of the history is read-only")


def _space(view: RevisionView) -> Store:
    """The private store a view made by this module reads."""
    space = view._store
    assert isinstance(space, Store)
    return space


def _describe(semantics: Semantics) -> str:
    return f"(engine {semantics.engine}, {semantics.constants}, units {semantics.units})"


def _unavailable(what: str, semantics: Semantics) -> str:
    """The message of a :class:`~cosmovars.errors.SemanticsUnavailableWarning`."""
    return (
        f"{what} is pinned to the semantics {_describe(semantics)}, which is not available: "
        "its values are evaluated with the current one"
    )


def _frozen(value: ResolvedValue) -> ResolvedValue:
    """A value as a tag keeps it: without ``depends_on`` (the definitions give it), so
    it reads back from any backend equal to what was frozen; with its ``origin``."""
    if not value.depends_on:
        return value
    return dataclasses.replace(value, depends_on=frozenset())


def _table_changes(
    before: _Published, after: _Published
) -> dict[str, tuple[str | None, str | None]]:
    """Tables created, deleted or described anew from ``before`` to ``after``, by
    qualified name: ``(description before, description after)``, ``None`` if absent."""
    return {
        qualified_table(key): (before.tables.get(key), after.tables.get(key))
        for key in sorted(before.tables.keys() | after.tables.keys())
        if before.tables.get(key) != after.tables.get(key)
    }


def _published_of(state: StoreState) -> _Published:
    """The definitions of ``state`` as a published state, without values: what a
    three-way merge compares (:meth:`Store.revert`)."""
    tables, params = _effective(state)
    empty = Snapshot({}, state.head)
    return _Published(
        Layered(params), tables, empty, state.default_units, state.head, _mounted_of(state)
    )


def _mounted_of(state: StoreState) -> dict[str, _Mounted]:
    """The mounts of ``state``, each with its copy: the tables in its namespace."""
    result: dict[str, _Mounted] = {}
    for name, mount in state.mounts.items():
        inside = {key: t for key, t in state.tables.items() if key[0][:1] == (name,)}
        params = {
            Ref(key[0], key[1], param_name): param
            for key, table in inside.items()
            for param_name, param in table.parameters.items()
        }
        tables = {key: table.description for key, table in inside.items()}
        result[name] = _Mounted(mount.ref, params, tables)
    return result


def _effective(state: StoreState) -> tuple[dict[TableKey, str], dict[Ref, Parameter]]:
    """The tables and parameters a store shows for ``state``: its own and the copies of
    its mounts with the overrides over them; an orphan override keeps its table."""
    tables = {key: table.description for key, table in state.tables.items()}
    params = {
        Ref(key[0], key[1], name): param
        for key, table in state.tables.items()
        for name, param in table.parameters.items()
    }
    for mount in state.mounts.values():
        for ref, param in mount.overrides.items():
            tables.setdefault(ref.table_key, "")
            params[ref] = param
    return tables, params


def _override(ref: Ref, param: Parameter | None, mounted: _Mounted | None) -> Parameter | None:
    """The host's override of the mounted parameter ``ref`` defined as ``param``: that
    definition if it differs from the copy (ADR-0015)."""
    if mounted is None or param is None or param == mounted.params.get(ref):
        return None
    return param


class _Delegating(ParameterSpace):
    """Reads and writes of a session or a variant, done by its private store: the one
    :meth:`_writer` gives for writes and table reads, the one :meth:`_reader` gives,
    with its values evaluated, for values."""

    def _writer(self) -> Store:
        raise NotImplementedError

    def _reader(self) -> Store:
        return self._writer()

    # --- tables --------------------------------------------------------------------------
    def create_table(self, name: str, *, description: str = "") -> TableView:
        """Create the table ``name`` (``table`` or ``ns.table``) and return its view."""
        self._writer().create_table(name, description=description)
        return TableView(self, name)

    def delete_table(self, name: str) -> None:
        """Delete a table with its parameters (REQ-TAB-002)."""
        self._writer().delete_table(name)

    def rename_table(self, name: str, new_name: str) -> None:
        """Rename a table within its namespace, rewriting every reference (REQ-TAB-002)."""
        self._writer().rename_table(name, new_name)

    def tables(self) -> list[str]:
        """Qualified names of all tables (REQ-TAB-004)."""
        return self._writer().tables()

    def table_description(self, name: str) -> str:
        """Description of the table ``name`` (``table`` or ``ns.table``)."""
        return self._writer().table_description(name)

    def set_table_description(self, name: str, description: str) -> None:
        """Replace the description of the table ``name``."""
        self._writer().set_table_description(name, description)

    # --- parameters ----------------------------------------------------------------------
    def set(
        self,
        ref: str,
        expression: str,
        *,
        type: ParamType | None = None,
        unit: str | None = None,
        description: str | None = None,
        tags: Iterable[str] | None = None,
        locked: bool | None = None,
        tolerance: ToleranceSpec | None = None,
        uncertainty: str | None = None,
        min: str | None = None,
        max: str | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> None:
        """Create or update a parameter; see :meth:`Store.set`."""
        self._writer().set(
            ref,
            expression,
            type=type,
            unit=unit,
            description=description,
            tags=tags,
            locked=locked,
            tolerance=tolerance,
            uncertainty=uncertainty,
            min=min,
            max=max,
            meta=meta,
        )

    def delete(self, ref: str) -> None:
        """Delete a parameter; its dependents end up in error (ADR-0005)."""
        self._writer().delete(ref)

    def lock(self, ref: str) -> None:
        """Make a parameter a constant: ``set``, ``delete`` and ``rename`` are refused."""
        self._writer().lock(ref)

    def unlock(self, ref: str) -> None:
        """Allow editing a locked parameter again."""
        self._writer().unlock(ref)

    def rename(self, ref: str, new_name: str) -> None:
        """Rename a parameter, rewriting every reference (ADR-0005)."""
        self._writer().rename(ref, new_name)

    # --- reading -------------------------------------------------------------------------
    def parameter(self, ref: str) -> Parameter:
        """Definition of a parameter, with its changes."""
        return self._writer().parameter(ref)

    def find(self, text: str | None = None, *, tags: Iterable[str] = ()) -> list[str]:
        """Parameters that match every criterion; see :meth:`Store.find`."""
        return self._writer().find(text, tags=tags)

    def value(self, ref: str) -> Any:
        """Resolved value of ``ref``; raises the exception of its error if it is in error."""
        return self._reader().value(ref)

    def unit(self, ref: str) -> str:
        """Unit the value of ``ref`` is expressed in; see :meth:`Store.unit`."""
        return self._reader().unit(ref)

    def quantity(self, ref: str) -> Any:
        """The value as an ``astropy.units.Quantity``; see :meth:`Store.quantity`."""
        return self._reader().quantity(ref)

    def snapshot(self) -> Snapshot:
        """Resolved values, with its changes."""
        return self._reader().snapshot()


class _StoreSession(_Delegating, Session):
    """A session over a :class:`Store`: a private fork of it, applied on commit.

    Reads and writes go to the fork, which shares with the store everything the session
    did not change (copy-on-write, REQ-OVL-004). After a commit or a discard the session
    is closed and every operation raises :class:`~cosmovars.errors.ModelError`.
    """

    def __init__(self, store: Store, fork: Store) -> None:
        self._store = store
        self._space: Store | None = fork

    def __repr__(self) -> str:
        state = "closed" if self._space is None else f"over r{self._store.head}"
        return f"<Session {state}>"

    def _target(self) -> Store:
        """The store its commit goes into, up to date."""
        return self._store

    def _commits_into(self, store: Store) -> bool:
        return store is self._store

    def _reader(self) -> Store:
        """The private store, with its values evaluated, to read them."""
        fork = self._writer()
        fork._settle()
        return fork

    def _writer(self) -> Store:
        fork = self._space
        if fork is None or (fork._overlay is not None and fork._overlay.closed):
            raise ModelError(_CLOSED)
        return fork

    # --- lifecycle -----------------------------------------------------------------------
    def commit(
        self,
        message: str = "",
        *,
        on_conflict: OnConflict = "fail",
        strict: Strict | None = None,
        author: str | None = None,
    ) -> CommitReport:
        """Publish the changes as one revision and close the session (REQ-OVL-008).

        ``strict=None`` uses the store's policy (``Store.strict``, ADR-0005). If the commit
        is rejected the session stays open, with its changes.
        """
        report = self._target()._commit_overlay(
            self, message, on_conflict=on_conflict, strict=strict, author=author
        )
        self._space = None
        return report

    def discard(self) -> None:
        """Drop the changes and close the session. Idempotent."""
        fork, self._space = self._space, None
        if fork is not None and fork._overlay is not None:
            with fork._lock:
                fork._overlay.closed = True

    def conflicts(self) -> list[Conflict]:
        """Conflicts a commit would hit against the current head now, leaving out those
        resolved with :meth:`apply` (ADR-0007)."""
        fork = self._writer()
        log = fork._overlay
        assert log is not None
        target = self._target()
        with fork._lock:
            every = target._conflicts(fork._published, log, target._published)
            return [c for c in every if not _settled(log, c)]

    def apply(self, resolution: Mapping[str, Literal["ours", "theirs"]]) -> None:
        """Resolve conflicts one by one, by their ``ref``: ``"theirs"`` adopts the head's
        version in the session; ``"ours"`` keeps the session's, until the head changes
        that version again (ADR-0007). Raises :class:`~cosmovars.errors.ModelError` for
        a ``ref`` with no conflict."""
        self._target()._resolve(self, resolution)

    def diff(self) -> Diff:
        """Definitions the session changed and values that differ from its base
        (REQ-OVL-006); a parameter that does not exist on one side is ``None`` there."""
        fork = self._writer()
        log = fork._overlay
        assert log is not None
        with fork._lock:  # `defined` and the published state, of the same write
            fork._settle()
            base, current = log.base, fork._published
            touched = sorted(log.defined)
        tables = _table_changes(base, current)
        definitions = {}
        for ref in touched:
            pair = (base.params.get(ref), current.params.get(ref))
            if pair[0] != pair[1]:
                definitions[str(ref)] = pair
        values = _value_changes(base.snapshot, current.snapshot)
        return Diff(definitions=definitions, values=values, tables=tables)

    def snapshot(self) -> Snapshot:
        """Resolved values with the session's changes (its revision is ``None`` once the
        session has changed anything: those values belong to no revision)."""
        return self._reader().snapshot()

    def save_as_variant(
        self,
        name: str,
        *,
        track: Track = "head",
        message: str = "",
        author: str | None = None,
    ) -> Variant:
        """Persist the session's changes as the new variant ``name`` and close the session
        (ADR-0007); see :meth:`Store.create_variant` for ``track``.

        All at once: the variant is evaluated in memory, the store's ``strict`` policy
        applies, and the variant is persisted with its first revision. The session's
        changes override its base where both changed something (no conflicts); a parameter
        locked in the base since the session began raises
        :class:`~cosmovars.errors.LockedParameterError`. If it is rejected the session
        stays open, with its changes.
        """
        main = self._store
        record = main._new_variant(name, track, message, author)
        if name.casefold() in {n.casefold() for n in main.backend.variants()}:
            raise ModelError(f"variant {name!r} exists")
        fork = self._writer()
        log = fork._overlay
        assert log is not None
        line = _NewVariantLine(main.backend, record)
        with fork._lock:
            if log.closed:
                raise ModelError(_CLOSED)
            space = main._tracked(track)._overlaid(
                VariantOverlay(), line, None, main, "cannot save a session inside a transaction"
            )
            space._commit_locked(fork, log, message, "ours", None, author)
            if line.created is None:  # nothing changed: an empty variant
                try:
                    main.backend.create_variant(record)
                except BaseException:
                    log.closed = False
                    raise
                line.created = record
        variant = _StoreVariant(main, line.created)
        space.backend = _VariantLine(variant)
        variant._space = space
        with main._lock:
            main._variants[name] = variant
        self._space = None
        return variant


class _VariantSession(_StoreSession):
    """A session over a variant: its commit is one revision of the variant, over the
    variant's state at that moment (with the head it follows, if it moved)."""

    def __init__(self, variant: _StoreVariant, fork: Store) -> None:
        super().__init__(variant._store, fork)
        self._variant = variant

    def __repr__(self) -> str:
        state = "closed" if self._space is None else "open"
        return f"<Session of the variant {self._variant.name!r}, {state}>"

    def _target(self) -> Store:
        return self._variant._writer()

    def _commits_into(self, store: Store) -> bool:
        line = store.backend
        return isinstance(line, _VariantLine) and line._variant is self._variant

    def save_as_variant(
        self,
        name: str,
        *,
        track: Track = "head",
        message: str = "",
        author: str | None = None,
    ) -> Variant:
        """Not for a session of a variant, which commits into it: ModelError."""
        raise ModelError("a session of a variant commits into it; it cannot be saved as another")


class _StoreVariant(_Delegating, Variant):
    """A persistent variant of a :class:`Store` (ADR-0007).

    Its state lives in a private store: the base (the published head, or the pinned
    revision evaluated once) with its overlay over it. Following the head, that private
    store moves onto the new head on the first read after the head moves (lazily,
    ADR-0006), evaluating only what the head changed. Its writes are revisions of the
    variant, with its own ids.
    """

    def __init__(self, store: Store, record: VariantRecord) -> None:
        self._store = store
        self._record = record
        self._lock = threading.RLock()
        self._space: Store | None = None
        self._base: Store | None = None  # a pinned base, evaluated once
        self.name = record.name
        self.track = record.track
        self.created = record.created
        self.author = record.author
        self.message = record.message

    def __repr__(self) -> str:
        return f"<Variant {self.name!r} on {self.track!r}>"

    @property
    def head(self) -> int | None:
        """Its last revision (its own ids: 1, 2, 3…); ``None`` while it has none."""
        return self._record.head

    @property
    def base_revision(self) -> int | None:
        """The revision of the main line it reads now: the head, or the pinned one."""
        base = self._writer()._variant_of
        assert base is not None
        return base.head

    def _writer(self) -> Store:
        """Its private store, up to date: rebuilt if the head it follows moved, or if
        another thread wrote through an older one."""
        with self._lock:
            space = self._space
            if space is None or space._head != self._record.head:
                space = self._space = self._base_store()._overlaid(
                    self._record.overlay, _VariantLine(self), self._record.head, self._store
                )
            elif self.track == "head":
                base = self._store._published
                if space._variant_of is not base:
                    space._advance(base, self._record.overlay, self._store)
            space.strict = self._store.strict
            return space

    def _base_store(self) -> Store:
        if self.track == "head":
            return self._store
        if self._base is None:
            self._base = self._store._tracked(self.track)
        return self._base

    # --- editing (ADR-0007) --------------------------------------------------------------
    def session(self) -> Session:
        """Open a session over the variant: its commit is one revision of the variant,
        rebased on the variant as it is then (and on the head it follows, if it moved)."""
        if self._record.archived:
            raise archived_error(self.name)
        with self._store._lock:
            if self._store._work is not None:
                raise ModelError("cannot open a session inside a transaction")
        return _VariantSession(self, self._writer()._fork())

    @property
    def archived(self) -> bool:
        """Whether it is archived: read-only, and left out of ``Store.variants()``."""
        return self._record.archived

    def archive(self) -> None:
        """Archive it (ADR-0007): it stays readable, with its history, and takes no more
        writes; its name stays taken. Idempotent."""
        with self._lock:
            self._store.backend.archive_variant(self.name)
            self._record = dataclasses.replace(self._record, archived=True)

    # --- consolidating (ADR-0007) --------------------------------------------------------
    def _promotion(self) -> tuple[Store, _OverlayLog]:
        """A private copy of the main line with the variant's overrides over its head, as
        a session whose base is that head with the versions the overrides replaced (their
        ancestors): ``promote`` is the commit of that session, three-way per override."""
        main = self._store
        overlay = self._record.overlay
        fork = main._fork("cannot promote a variant inside a transaction")
        log = fork._overlay
        assert log is not None
        head = log.base
        tables = dict(head.tables)
        for key, description in overlay.table_ancestors.items():
            if description is None:
                tables.pop(key, None)
            else:
                tables[key] = description
        params = head.params.child(
            {ref: param for ref, param in overlay.ancestors.items() if param is not None},
            frozenset(ref for ref, param in overlay.ancestors.items() if param is None),
        )
        log.base = dataclasses.replace(head, params=params, tables=tables)

        def action(work: _Work) -> None:
            for key, description in overlay.tables.items():
                if description is not None and fork._tables.get(key) != description:
                    fork._set_table(work, key, description)
            for ref, param in overlay.params.items():
                if param is not None and ref.table_key not in fork._tables:
                    fork._set_table(work, ref.table_key, "")
                fork._put(work, ref, param)
            for key, description in overlay.tables.items():
                if description is None and key in fork._tables:
                    for ref in [r for r in fork._params if r.table_key == key]:
                        fork._put(work, ref, None)
                    fork._set_table(work, key, None)

        fork._write(action)
        detail = {} if self.head is None else {"head": str(self.head)}
        log.operations[:] = [Operation(OperationKind.PROMOTE, self.name, detail)]
        return fork, log

    def conflicts(self) -> list[Conflict]:
        """Conflicts :meth:`promote` would hit against the head now: overrides of what the
        head changed since the variant overrode it (ADR-0007)."""
        fork, log = self._promotion()
        main = self._store
        return main._conflicts(fork._published, log, main._published)

    def promote(
        self,
        message: str = "",
        *,
        on_conflict: OnConflict = "fail",
        strict: Strict | None = None,
        author: str | None = None,
    ) -> CommitReport:
        """Apply its overrides to the main line as one revision (REQ-OVL-012).

        Over the current head, with the rules of a session commit: an override is a
        conflict if the head changed that entity since the variant overrode it (compared
        with the version the override replaced), decided by ``on_conflict``; ``strict``
        and a lock taken in the head apply as in a commit. The variant does not change:
        archive it with :meth:`archive`. A variant without overrides publishes nothing.
        """
        fork, log = self._promotion()
        start = log.base.head
        with fork._lock:
            report = self._store._commit_locked(fork, log, message, on_conflict, strict, author)
        moved = report.revision not in (start, None if start is None else start + 1)
        return dataclasses.replace(report, rebased=moved)

    def materialize(
        self,
        namespace: str,
        *,
        message: str = "",
        strict: Strict | None = None,
        author: str | None = None,
    ) -> CommitReport:
        """Copy the tables it affects into ``namespace`` as tables of the main line, in
        one revision (REQ-OVL-013, ADR-0020).

        Affected tables: those it overrides, those of its overrides and those with a
        parameter that depends on an override, transitively; a table it deletes is not
        copied. Each copy keeps its path under ``namespace`` (``aero.alas`` →
        ``ligero.aero.alas``) and the definitions the variant sees, with their references
        rewritten: to a copied table, the copy; to any other, absolute to the original.
        The namespace must not exist. Neither the originals nor the variant change.
        """
        path = tuple(namespace.split("."))
        validate_table_name((path[:-1], path[-1]))
        space = self._writer()
        with space._lock:
            overlay = self._record.overlay
            affected = {ref.table_key for ref in overlay.params} | set(overlay.tables)
            for ref in overlay.params:
                for node in space._graph.dependents(ref, transitive=True):
                    affected.add((node.ref if isinstance(node, FieldRef) else node).table_key)
            tables = {key: space._tables[key] for key in affected if key in space._tables}
            params = {r: p for r, p in space._params.items() if r.table_key in tables}
            mounts = dict(space._mounts)

        def moved(ref: Ref) -> Ref:
            if ref.table_key not in tables:
                return ref
            return Ref((*path, *ref.path), ref.table, ref.name)

        def copy(ref: Ref, param: Parameter) -> Parameter:
            target_of = moved(ref)

            def rewrite(span: ReferenceSpan) -> str | None:
                target = moved(resolve_reference(span.text, ref, mounts))
                if is_constant(target) or resolve_reference(span.text, target_of) == target:
                    return None
                return f"{ROOT}.{target}"

            return _edit(param, lambda text: rewrite_references(parse(text), rewrite))

        copies = {moved(ref): copy(ref, param) for ref, param in params.items()}
        main = self._store
        detail = {"variant": self.name}
        if self.head is not None:
            detail["head"] = str(self.head)
        with main._lock:
            if main._work is not None:
                raise ModelError("cannot materialize a variant inside a transaction")
            if path[0] in main._mounts or any(key[0][: len(path)] == path for key in main._tables):
                raise ModelError(f"the namespace {namespace!r} exists")
            work = _Work(operations=[Operation(OperationKind.MATERIALIZE, namespace, detail)])
            try:
                for key in sorted(tables):
                    new_key = ((*path, *key[0]), key[1])
                    main._check_table_slot(new_key)
                    main._set_table(work, new_key, tables[key])
                for ref in sorted(copies):
                    main._put(work, ref, copies[ref])
                new_errors = main._publish(work, message, strict=strict, author=author or "")
            except BaseException:
                main._rollback(work)
                raise
            return CommitReport(revision=main._published.head, new_errors=new_errors)

    def at(self, revision: int) -> RevisionView:
        """Read-only view of the variant at its own ``revision`` (REQ-OVL-014): its
        overrides then, over the revision of the main line it was made over
        (``Revision.base``, the view's ``base_revision``), not over the one it reads now.
        Evaluated with the semantics the revision recorded; when that one is not
        available, with the current one and a
        :class:`~cosmovars.errors.SemanticsUnavailableWarning` (ADR-0016). Its tags are
        read with :meth:`Store.at`. Raises :class:`~cosmovars.errors.ModelError` for a
        revision it does not have, or in a jsonfile store, which keeps no history."""
        if not isinstance(revision, int) or isinstance(revision, bool):
            raise ModelError(
                f"a variant reads its revisions by id, not {revision!r}: read tags with Store.at"
            )
        head = self.head
        if head is None or not 1 <= revision <= head:
            raise ModelError(f"no revision r{revision} of the variant {self.name!r}")
        store = self._store
        history = store.backend.variant_revisions(self.name, None, revision)
        made = history[-1]
        if made.semantics != store._current_semantics():
            where = f"r{revision} of the variant {self.name!r}"
            warnings.warn(_unavailable(where, made.semantics), SemanticsUnavailableWarning, 2)
        with self._lock:
            space = self._space
        if space is not None:
            with space._lock:
                built = space._variant_of
                assert built is not None
                if space._head == revision and built.head == made.base and space._work is None:
                    fork = space._fork()  # its values are already evaluated
                    return RevisionView(fork, revision, variant=self.name, base_revision=made.base)
        base = None if made.base is None else store.backend.read(made.base)
        state = variant_state(base, history)
        view = Store(_StateBackend(state), units=store._unit_system(), strict=False)
        return RevisionView(view, revision, variant=self.name, base_revision=made.base)

    def tag(self, name: str, *, message: str = "", author: str | None = None) -> Tag:
        """Tag the variant as it reads now, its last revision over the revision of the
        main line it reads, and freeze its resolved values with the semantics and the
        package version that computed them (REQ-VER-003, REQ-VER-007). The tag records
        both revisions (``Tag.revision``, ``Tag.base``); :meth:`Store.at` reads it.

        Tags of variants and of the main line share one namespace, with the same rules
        (:meth:`Store.tag`). A tag is no write: an archived variant can be tagged. Raises
        :class:`~cosmovars.errors.ModelError` for an invalid or taken name, or a variant
        without revisions (tag its base with :meth:`Store.tag`).
        """
        validate_tag_name(name)
        space = self._writer()
        with space._lock:
            head, base, published = space._head, space._variant_of, space._published
        assert base is not None
        if head is None:
            raise ModelError(
                f"the variant {self.name!r} has no revision to tag: tag its base with Store.tag"
            )
        tag = Tag(
            name=name,
            revision=head,
            variant=self.name,
            values={ref: _frozen(v) for ref, v in published.snapshot.by_ref().items()},
            semantics=self._store._current_semantics(),
            package_version=__version__,
            created=datetime.now(UTC),
            author=author or "",
            message=message,
            base=base.head,
        )
        self._store.backend.save_tag(tag)
        return tag

    def log(self, *, limit: int | None = None) -> list[Revision]:
        """Its own history, newest first: the last ``limit`` revisions, or all
        (REQ-OVL-014). Each records the revision of the base it was made over
        (``Revision.base``). Raises :class:`~cosmovars.errors.ModelError` for a jsonfile
        store, whose history lives in git."""
        head = self.head
        since = None if limit is None or head is None else max(head - limit, 0)
        return list(reversed(self._store.backend.variant_revisions(self.name, since)))

    def orphans(self) -> list[str]:
        """Overrides of parameters the base no longer has (deleted or renamed there), kept
        by the variant (REQ-OVL-011). Parameters the variant created are not orphans."""
        space = self._writer()
        with space._lock:
            return self._orphans(space)

    def _orphans(self, space: Store) -> list[str]:
        overlay, base = self._record.overlay, space._variant_of
        assert base is not None
        return sorted(
            str(ref)
            for ref, param in overlay.params.items()
            if param is not None
            and overlay.ancestors.get(ref) is not None
            and base.params.get(ref) is None
        )

    def reset(self, ref: str) -> None:
        """Release the override of the parameter ``ref``: it follows the base again (or
        disappears, if the base does not have it). One revision of the variant. Raises
        :class:`~cosmovars.errors.ModelError` if the variant does not override it, or if
        the variant deleted its table (release the table with :meth:`reset_table`)."""
        target = Ref.parse(ref)
        key = target.table_key
        space = self._writer()
        with space._lock:
            overlay, base = self._record.overlay, space._variant_of
            assert base is not None
            if target not in overlay.params:
                raise ModelError(f"the variant does not override {ref!r}")
            param = base.params.get(target)
            if param is not None and key not in space._tables:
                raise ModelError(
                    f"the variant deletes the table {qualified_table(key)!r}: "
                    "release it with reset_table"
                )

            def action(work: _Work) -> None:
                work.operations.append(Operation(OperationKind.RESET, str(target)))
                work.released.append(Change(Entity.OVERRIDE, target, overlay.params[target], None))
                space._put(work, target, param)
                orphaned_table = (
                    key in space._tables
                    and key not in base.tables
                    and key not in overlay.tables
                    and not any(r.table_key == key for r in space._params)
                )
                if orphaned_table:
                    space._set_table(work, key, None)

            space._write(action)

    def reset_table(self, name: str) -> None:
        """Release the override of the table ``name`` and of its parameters: the table
        follows the base again (or disappears, if the base does not have it). One revision
        of the variant. Raises :class:`~cosmovars.errors.ModelError` if the variant
        overrides neither the table nor any of its parameters."""
        key = split_table(name)
        space = self._writer()
        with space._lock:
            overlay, base = self._record.overlay, space._variant_of
            assert base is not None
            released = [
                Change(Entity.OVERRIDE, ref, param, None)
                for ref, param in sorted(overlay.params.items())
                if ref.table_key == key
            ]
            if key in overlay.tables:
                released.insert(0, Change(Entity.OVERRIDE, key, overlay.tables[key], None))
            if not released:
                raise ModelError(f"the variant overrides nothing in the table {name!r}")
            description = base.tables.get(key)
            members = {r for r in space._params if r.table_key == key}
            members |= {r for r in base.params.flat() if r.table_key == key}

            def action(work: _Work) -> None:
                work.operations.append(Operation(OperationKind.RESET, qualified_table(key)))
                work.released.extend(released)
                if description is not None:
                    space._set_table(work, key, description)
                for ref in sorted(members):
                    space._put(work, ref, base.params.get(ref))
                if description is None and key in space._tables:
                    space._set_table(work, key, None)

            space._write(action)

    def diff(self) -> Diff:
        """Definitions, tables and values that differ from its base (REQ-OVL-006); a
        parameter that does not exist on one side is ``None`` there."""
        space = self._writer()
        with space._lock:  # the published state and the overlay, of the same write
            base, current = space._variant_of, space._published
            touched = sorted(self._record.overlay.params)
            orphans = tuple(self._orphans(space))
        assert base is not None
        definitions = {}
        for ref in touched:
            pair = (base.params.get(ref), current.params.get(ref))
            if pair[0] != pair[1]:
                definitions[str(ref)] = pair
        values = _value_changes(base.snapshot, current.snapshot)
        tables = _table_changes(base, current)
        return Diff(definitions=definitions, values=values, tables=tables, orphans=orphans)

    def snapshot(self) -> Snapshot:
        """Resolved values of the variant; their revision is the one of the base."""
        return self._reader().snapshot()


class _VariantLine(MemoryBackend):
    """Where the private store of a variant writes: the revisions of the variant, in the
    store's backend. Nothing else of the backend is used."""

    def __init__(self, variant: _StoreVariant) -> None:
        super().__init__()
        self._variant = variant

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Persist a revision of the variant (compare-and-swap on its head)."""
        variant = self._variant
        if variant._record.archived:
            raise archived_error(variant.name)
        variant._store.backend.append_variant_revision(variant.name, expected_head, revision)
        record = variant._record
        variant._record = dataclasses.replace(
            record, head=revision.id, overlay=record.overlay.with_changes(revision.changes)
        )


class _NewVariantLine(MemoryBackend):
    """Where a session being saved as a variant writes: its first revision creates the
    variant, with it, in the store's backend (``save_as_variant``)."""

    def __init__(self, backend: Backend, record: VariantRecord) -> None:
        super().__init__()
        self._backend = backend
        self._record = record
        self.created: VariantRecord | None = None

    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Persist the variant with ``revision`` as its first revision."""
        assert expected_head is None
        record = dataclasses.replace(
            self._record, head=revision.id, overlay=VariantOverlay().with_changes(revision.changes)
        )
        self._backend.create_variant(record, revision)
        self.created = record


_CLOSED = "the session is closed: it was committed or discarded"


def _settled(log: _OverlayLog, conflict: Conflict) -> bool:
    """Whether ``apply(..."ours")`` resolved this conflict against this head version."""
    key = (conflict.entity, conflict.ref)
    return key in log.resolved and log.resolved[key] == conflict.theirs


def _changed(base: Layered[Ref, Parameter], head: Layered[Ref, Parameter]) -> builtins.set[Ref]:
    """Parameters whose definition differs between two published states."""
    before, after = base.flat(), head.flat()
    return {
        ref
        for ref in before.keys() | after.keys()
        if before.get(ref) is not after.get(ref) and before.get(ref) != after.get(ref)
    }


def _value_changes(before: Snapshot, after: Snapshot) -> dict[str, tuple[Any, Any]]:
    """``ref -> (value before, value after)`` for every value a reader would see change
    (value, unit, or entering or leaving an error); ``None`` where it does not exist.

    Snapshots share the entries nothing re-evaluated, so the same object on both sides
    is skipped without comparing it.
    """
    old_values, new_values = before._flatten(), after._flatten()
    changed: list[Ref] = [
        ref
        for ref, old in old_values.items()
        if old is not (new := new_values.get(ref)) and _shown(old) != _shown(new)
    ]
    changed += [ref for ref in new_values if ref not in old_values]
    return {
        str(ref): (
            None if (old := old_values.get(ref)) is None else old.value,
            None if (new := new_values.get(ref)) is None else new.value,
        )
        for ref in sorted(changed)  # only what changed: sorting refs is not cheap
    }


def _shown(entry: ResolvedValue | None) -> tuple[Any, ...] | None:
    """What a reader sees of a resolved value, to tell whether it changed."""
    if entry is None:
        return None
    return (entry.value, entry.unit, None if entry.error is None else entry.error.code)
