"""Sessions, variants and their common copy-on-write mechanism.

The core is deterministic: commits never wait for a human. Conflicts are handled by an
``on_conflict`` policy; interactive resolution lives in the API/UI/CLI, built on
:meth:`Session.diff`, :meth:`Session.conflicts` and :meth:`Session.apply`.
"""
# Design: ADR-0007.

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from types import TracebackType
from typing import Any, Literal, Protocol

from cosmovars.backends.base import Entity, Revision, Tag
from cosmovars.engine import Snapshot
from cosmovars.errors import ModelError
from cosmovars.model import ErrorInfo, Parameter, ParamType, ToleranceSpec

#: Conflict policy of a commit, promote or mount update (REQ-OVL-008).
OnConflict = Literal["fail", "ours", "theirs"]
#: Consistency policy of a commit (REQ-DEP-009): reject new cycles by default.
Strict = Literal["cycles"] | bool
#: What a variant or mount follows: the source head, or a pinned revision id / tag name.
Track = Literal["head"] | int | str


@dataclass(frozen=True, slots=True)
class Conflict:
    """Something the session changed that the head also changed, differently, since the
    session began.

    ``entity`` says what ``ref`` names and what the three versions hold, as in a
    :class:`~cosmovars.backends.base.Change`: a parameter (its :class:`Parameter`) or a
    table (its description). ``None`` means absent on that side. A table
    is also in conflict when one side deletes it and the other changed its parameters.
    """

    # Design: ADR-0007.

    entity: Entity
    ref: str
    base: Any
    ours: Any
    theirs: Any


@dataclass(frozen=True, slots=True)
class Diff:
    """Differences of definitions and values against a base.

    Each entry is ``(before, after)``, ``None`` where it does not exist: parameters by
    reference, tables by qualified name (their description), values by reference.
    """

    definitions: Mapping[str, tuple[Parameter | None, Parameter | None]] = field(
        default_factory=dict
    )
    values: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    tables: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)
    orphans: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CommitReport:
    """Outcome of a commit; inspecting it is optional."""

    # Design: ADR-0007.

    #: Head after the commit (the same as before if nothing changed; ``None`` while the
    #: store is empty).
    revision: int | None
    rebased: bool = False
    changed_values: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    #: Errors not present in the head before the commit, accepted by the ``strict``
    #: policy (ADR-0005): ref -> error. Rejected ones raise ``StrictCommitError``.
    new_errors: Mapping[str, ErrorInfo] = field(default_factory=dict)


class ParameterSpace:
    """Read/write operations shared by the store, sessions and variants.

    Names are always qualified here: ``table.param`` / ``ns.table.param`` for parameters,
    ``table`` / ``ns.table`` for tables. A :class:`TableView` offers the same operations
    with names relative to one table.

    An interface: the store, sessions, variants and revision views implement it; the
    methods here raise ``NotImplementedError``.
    """

    # Design: ADR-0002.

    def create_table(self, name: str, *, description: str = "") -> TableView:
        """Create the table ``name`` (``table`` or ``ns.table``) and return its view."""
        raise NotImplementedError

    def delete_table(self, name: str) -> None:
        """Delete a table."""
        raise NotImplementedError

    def rename_table(self, name: str, new_name: str) -> None:
        """Rename a table within its namespace, rewriting every reference."""
        raise NotImplementedError

    def tables(self) -> list[str]:
        """Qualified names of all tables."""
        raise NotImplementedError

    def table_description(self, name: str) -> str:
        """Description of the table ``name`` (``table`` or ``ns.table``)."""
        raise NotImplementedError

    def set_table_description(self, name: str, description: str) -> None:
        """Replace the description of the table ``name``."""
        raise NotImplementedError

    # The display is imported on first use: it loads ``html``, which ``import cosmovars``
    # should not pay for (cold import budget, tests/performance/test_footprint.py).
    def _repr_html_(self) -> str:
        from cosmovars._display import build, to_html

        return to_html(build(self, self.tables()))

    def _repr_pretty_(self, printer: Any, cycle: bool) -> None:
        from cosmovars._display import build, to_text

        printer.text(repr(self) if cycle else to_text(build(self, self.tables())))

    def table(self, name: str) -> TableView:
        """Live view of an existing table, with names relative to it."""
        if name not in self.tables():
            raise ModelError(f"no table {name!r}")
        return TableView(self, name)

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
        ``tolerance`` is one expression
        (symmetric) or signed ``(upper, lower)`` deviations. Raises
        :class:`~cosmovars.errors.ExpressionError` for invalid syntax and
        :class:`~cosmovars.errors.UnitError` for unknown units.
        """
        raise NotImplementedError

    def delete(self, ref: str) -> None:
        """Delete a parameter; its dependents end up in error."""
        raise NotImplementedError

    def lock(self, ref: str) -> None:
        """Make a parameter a constant: ``set``, ``delete`` and ``rename`` are refused."""
        raise NotImplementedError

    def unlock(self, ref: str) -> None:
        """Allow editing a locked parameter again; recorded as its own change."""
        raise NotImplementedError

    def rename(self, ref: str, new_name: str) -> None:
        """Rename a parameter, rewriting every reference in the store."""
        raise NotImplementedError

    def parameter(self, ref: str) -> Parameter:
        """Definition of a parameter."""
        raise NotImplementedError

    def find(self, text: str | None = None, *, tags: Iterable[str] = ()) -> list[str]:
        """Qualified references of the parameters whose reference or description holds
        every word of ``text`` (ignoring case and accents) and that have every tag of
        ``tags``. Without criteria, every parameter."""
        raise NotImplementedError

    def snapshot(self) -> Snapshot:
        """Current immutable snapshot of resolved values."""
        raise NotImplementedError

    def value(self, ref: str) -> Any:
        """Resolved value of ``ref``; raises the stored error if it is in error."""
        raise NotImplementedError

    def unit(self, ref: str) -> str:
        """Unit the value of ``ref`` is expressed in (``""`` if it has none);
        raises the stored error if it is in error, like :meth:`value`."""
        raise NotImplementedError

    def quantity(self, ref: str) -> Any:
        """The value as an ``astropy.units.Quantity`` (extra ``astropy``).

        Raises :class:`~cosmovars.errors.UnitError` for text and boolean parameters.
        """
        raise NotImplementedError


class TableView:
    """A table of a store, session or variant, addressed with relative parameter names.

    Live, not a copy: every call delegates to the store, session or variant with the
    name qualified as ``<table>.<name>``. Holds no state besides the table name.
    """

    __slots__ = ("name", "space")

    def __init__(self, space: ParameterSpace, name: str) -> None:
        self.space = space
        self.name = name  # qualified: "chasis" or "ligero.chasis"

    def __repr__(self) -> str:
        return f"<TableView {self.name}>"

    def _repr_html_(self) -> str:
        from cosmovars._display import build, to_html

        return to_html(build(self.space, [self.name]))

    def _repr_pretty_(self, printer: Any, cycle: bool) -> None:
        from cosmovars._display import build, to_text

        printer.text(repr(self) if cycle else to_text(build(self.space, [self.name])))

    def ref(self, name: str) -> str:
        """Qualified reference of the parameter ``name`` of this table."""
        if "." in name:
            raise ModelError(f"{name!r} is not a parameter name relative to {self.name!r}")
        return f"{self.name}.{name}"

    def names(self) -> list[str]:
        """Names of the parameters of the table."""
        prefix = self.name + "."
        return [
            ref.removeprefix(prefix)
            for ref in self.space.snapshot()
            if ref.startswith(prefix) and "." not in ref.removeprefix(prefix)
        ]

    def set(
        self,
        name: str,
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
        """Create or update a parameter; see :meth:`Store.set() <cosmovars.Store.set>`."""
        self.space.set(
            self.ref(name),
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

    def delete(self, name: str) -> None:
        """Delete a parameter; see :meth:`Store.delete() <cosmovars.Store.delete>`."""
        self.space.delete(self.ref(name))

    def rename(self, name: str, new_name: str) -> None:
        """Rename a parameter; see :meth:`Store.rename() <cosmovars.Store.rename>`."""
        self.space.rename(self.ref(name), new_name)

    def parameter(self, name: str) -> Parameter:
        """Definition of a parameter."""
        return self.space.parameter(self.ref(name))

    def value(self, name: str) -> Any:
        """Resolved value; see :meth:`Store.value() <cosmovars.Store.value>`."""
        return self.space.value(self.ref(name))

    def unit(self, name: str) -> str:
        """Unit of the value; see :meth:`Store.unit() <cosmovars.Store.unit>`."""
        return self.space.unit(self.ref(name))

    def quantity(self, name: str) -> Any:
        """As an astropy quantity; see :meth:`Store.quantity() <cosmovars.Store.quantity>`."""
        return self.space.quantity(self.ref(name))


class CommitTarget(Protocol):
    """What a session commits into: the store main line or a variant."""

    def _commit_overlay(
        self,
        overlay: Overlay,
        message: str,
        *,
        on_conflict: OnConflict,
        strict: Strict | None,
        author: str | None,
    ) -> CommitReport: ...


class Overlay(ParameterSpace):
    """Copy-on-write changes over a base revision; reads fall back to the base."""

    def diff(self) -> Diff:
        """Definitions and values changed against the base."""
        raise NotImplementedError


class Session(Overlay):
    """Ephemeral, isolated editing until :meth:`commit` or :meth:`discard`.

    Optional: scripts may write to the store directly. Use as a context
    manager; leaving the block without committing discards the changes.
    """

    # Design: REQ-OVL-007.

    def __enter__(self) -> Session:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.discard()

    def conflicts(self) -> list[Conflict]:
        """Conflicts the commit would hit against the current head."""
        raise NotImplementedError

    def apply(self, resolution: Mapping[str, Literal["ours", "theirs"]]) -> None:
        """Resolve conflicts one by one, by their ``ref`` (primitive for interactive
        front-ends): ``"theirs"`` adopts the head's version in the session; ``"ours"``
        keeps the session's, until the head changes that version again."""
        raise NotImplementedError

    def commit(
        self,
        message: str = "",
        *,
        on_conflict: OnConflict = "fail",
        strict: Strict | None = None,
        author: str | None = None,
    ) -> CommitReport:
        """Publish the changes; deterministic, never interactive.

        ``strict=None`` uses the store's policy (``Store.strict``).
        """
        raise NotImplementedError

    def discard(self) -> None:
        """Drop the changes. Idempotent."""
        raise NotImplementedError

    def save_as_variant(
        self,
        name: str,
        *,
        track: Track = "head",
        message: str = "",
        author: str | None = None,
    ) -> Variant:
        """Persist the session's changes as the new variant ``name`` and close the session;
        if rejected, the session stays open.

        Experimental: it may change or go away in a 0.x release without notice (see
        "Stability" in the README).
        """
        raise NotImplementedError


class Variant(Overlay):
    """Persistent, named overlay spanning any number of tables.

    Follows the main line head by default (lazy re-evaluation) or is pinned to
    a revision/tag. Reads and writes work as on the store; each write that changes
    something is a revision of the variant, not of the main line. Its snapshot is
    labelled with the revision of the base it was evaluated on.

    Experimental: it may change or go away in a 0.x release without notice (see
    "Stability" in the README).
    """

    # Design: ADR-0007, ADR-0006.

    #: Its name, unique in the store ignoring case.
    name: str
    #: ``"head"``, or the revision id or tag name it is pinned to.
    track: Track
    #: When it was created, by whom, and why.
    created: datetime
    author: str
    message: str

    @property
    def head(self) -> int | None:
        """Its last revision (its own ids: 1, 2, 3…); ``None`` while it has none."""
        raise NotImplementedError

    @property
    def base_revision(self) -> int | None:
        """The revision of the main line it reads now: the head, or the pinned one."""
        raise NotImplementedError

    @property
    def archived(self) -> bool:
        """Whether it is archived: read-only, and left out of ``Store.variants()``."""
        raise NotImplementedError

    def archive(self) -> None:
        """Archive it: it stays readable, with its history, and takes no more writes."""
        raise NotImplementedError

    def session(self) -> Session:
        """Open a session whose commit updates this variant."""
        raise NotImplementedError

    def log(self, *, limit: int | None = None) -> list[Revision]:
        """The variant's own revision history, newest first."""
        raise NotImplementedError

    def at(self, revision: int) -> RevisionView:
        """Read-only view of the variant at its own ``revision``, over the revision of the
        main line it was made over."""
        raise NotImplementedError

    def tag(self, name: str, *, message: str = "", author: str | None = None) -> Tag:
        """Tag the variant as it reads now and freeze its values."""
        raise NotImplementedError

    def orphans(self) -> list[str]:
        """Overrides of parameters the base no longer has."""
        raise NotImplementedError

    def reset(self, ref: str) -> None:
        """Release the override of a parameter: it follows the base again."""
        raise NotImplementedError

    def reset_table(self, name: str) -> None:
        """Release the override of a table and of its parameters."""
        raise NotImplementedError

    def promote(
        self,
        message: str = "",
        *,
        on_conflict: OnConflict = "fail",
        strict: Strict | None = None,
        author: str | None = None,
    ) -> CommitReport:
        """Apply the variant's changes to the main line.

        Same rules and arguments as :meth:`Session.commit`.
        """
        raise NotImplementedError

    def conflicts(self) -> list[Conflict]:
        """Conflicts :meth:`promote` would hit against the head now."""
        raise NotImplementedError


class RevisionView(ParameterSpace):
    """The store at one revision, read-only (:meth:`Store.at`, :meth:`Variant.at`).

    Reads work as on the store; writes raise :class:`~cosmovars.errors.ModelError`. A
    revision of a variant shows the variant over the revision of the main line it was
    made over (``base_revision``), the revision its snapshot is labelled with.
    """

    # Design: REQ-VER-002.

    def __init__(
        self,
        space: ParameterSpace,
        revision: int,
        *,
        tag: str | None = None,
        variant: str | None = None,
        base_revision: int | None = None,
    ) -> None:
        self._store = space
        #: The revision this view shows: of the main line, or of ``variant``.
        self.revision = revision
        #: The tag it was read by, whose frozen values it shows; ``None`` for a revision.
        self.tag = tag
        #: The variant whose revision it shows; ``None`` for the main line.
        self.variant = variant
        #: In a variant, the revision of the main line it shows the variant over.
        self.base_revision = base_revision

    def __repr__(self) -> str:
        name = f" {self.tag!r}" if self.tag is not None else ""
        line = f" of {self.variant!r}" if self.variant is not None else ""
        return f"<RevisionView r{self.revision}{line}{name}>"

    def _read_only(self) -> ModelError:
        line = f" of the variant {self.variant!r}" if self.variant is not None else ""
        return ModelError(f"r{self.revision}{line} is a revision of the history: it is read-only")

    def create_table(self, name: str, *, description: str = "") -> TableView:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def delete_table(self, name: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def rename_table(self, name: str, new_name: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def set_table_description(self, name: str, description: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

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
        """Refused: a revision is read-only."""
        raise self._read_only()

    def delete(self, ref: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def lock(self, ref: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def unlock(self, ref: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def rename(self, ref: str, new_name: str) -> None:
        """Refused: a revision is read-only."""
        raise self._read_only()

    def tables(self) -> list[str]:
        """Qualified names of the tables at this revision."""
        return self._store.tables()

    def table_description(self, name: str) -> str:
        """Description of the table ``name`` at this revision."""
        return self._store.table_description(name)

    def parameter(self, ref: str) -> Parameter:
        """Definition of a parameter at this revision."""
        return self._store.parameter(ref)

    def find(self, text: str | None = None, *, tags: Iterable[str] = ()) -> list[str]:
        """As :meth:`Store.find`, at this revision."""
        return self._store.find(text, tags=tags)

    def snapshot(self) -> Snapshot:
        """Resolved values at this revision."""
        return self._store.snapshot()

    def value(self, ref: str) -> Any:
        """Resolved value of ``ref`` at this revision."""
        return self._store.value(ref)

    def unit(self, ref: str) -> str:
        """Unit of the value of ``ref`` at this revision."""
        return self._store.unit(ref)

    def quantity(self, ref: str) -> Any:
        """The value of ``ref`` at this revision as an ``astropy.units.Quantity``."""
        return self._store.quantity(ref)
