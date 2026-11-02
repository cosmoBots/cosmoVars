"""Sessions, variants and their common copy-on-write mechanism (ADR-0007).

The core is deterministic: commits never wait for a human. Conflicts are handled by an
``on_conflict`` policy; interactive resolution lives in the API/UI/CLI, built on
:meth:`Session.diff`, :meth:`Session.conflicts` and :meth:`Session.apply`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Literal, Protocol

from cosmovars._planned import planned
from cosmovars.backends.base import Revision
from cosmovars.engine import Snapshot
from cosmovars.model import Parameter, ParamType

#: Conflict policy of a commit, promote or mount update (REQ-OVL-008).
OnConflict = Literal["fail", "ours", "theirs"]
#: Consistency policy of a commit (REQ-DEP-009): reject new cycles by default.
Strict = Literal["cycles"] | bool
#: What a variant follows: the main line head, or a pinned revision id / tag name.
Track = Literal["head"] | int | str


@dataclass(frozen=True, slots=True)
class Conflict:
    """A parameter modified both in the session and in the base since the session began."""

    ref: str
    base: Parameter | None
    ours: Parameter | None
    theirs: Parameter | None


@dataclass(frozen=True, slots=True)
class Diff:
    """Differences of definitions and values against a base."""

    definitions: Mapping[str, tuple[Parameter | None, Parameter | None]] = field(
        default_factory=dict
    )
    values: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    orphans: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CommitReport:
    """Outcome of a commit; inspecting it is optional (ADR-0007)."""

    revision: int
    rebased: bool = False
    changed_values: Mapping[str, tuple[Any, Any]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()


class ParameterSpace:
    """Read/write operations shared by the store, sessions and variants."""

    def create_table(
        self, name: str, *, namespace: str | None = None, description: str = ""
    ) -> None:
        """Create a table (REQ-TAB-001/002)."""
        planned("M1", "create_table")

    def delete_table(self, name: str, *, namespace: str | None = None) -> None:
        """Delete a table (REQ-TAB-002)."""
        planned("M1", "delete_table")

    def rename_table(self, name: str, new_name: str, *, namespace: str | None = None) -> None:
        """Rename a table, rewriting every reference to it (REQ-TAB-002)."""
        planned("M1", "rename_table")

    def tables(self) -> list[str]:
        """Qualified names of all tables (REQ-TAB-004)."""
        planned("M1", "tables")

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
    ) -> None:
        """Create or update the parameter ``ref`` (``table.name`` / ``ns.table.name``)."""
        planned("M1", "set")

    def delete(self, ref: str) -> None:
        """Delete a parameter; its dependents end up in error (ADR-0005)."""
        planned("M1", "delete")

    def rename(self, ref: str, new_name: str) -> None:
        """Rename a parameter, rewriting every reference in the store (ADR-0005)."""
        planned("M1", "rename")

    def parameter(self, ref: str) -> Parameter:
        """Definition of a parameter."""
        planned("M1", "parameter")

    def find(self, text: str | None = None, *, tags: Iterable[str] = ()) -> list[str]:
        """Search parameters by name, description and tags (REQ-TAB-004)."""
        planned("M2", "find")

    def snapshot(self) -> Snapshot:
        """Current immutable snapshot of resolved values."""
        planned("M1", "snapshot")

    def value(self, ref: str) -> Any:
        """Resolved value of ``ref``; raises the stored error if it is in error."""
        planned("M1", "value")


class CommitTarget(Protocol):
    """What a session commits into: the store main line or a variant."""

    def _commit_overlay(
        self, overlay: Overlay, message: str, on_conflict: OnConflict, strict: Strict
    ) -> CommitReport: ...


class Overlay(ParameterSpace):
    """Copy-on-write changes over a base revision; reads fall back to the base."""

    def diff(self) -> Diff:
        """Definitions and values changed against the base (REQ-OVL-006)."""
        planned("M3", "Overlay.diff")


class Session(Overlay):
    """Ephemeral, isolated editing until :meth:`commit` or :meth:`discard`.

    Optional: scripts may write to the store directly (REQ-OVL-007). Use as a context
    manager; leaving the block without committing discards the changes.
    """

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
        planned("M3", "Session.conflicts")

    def apply(self, resolution: Mapping[str, Literal["ours", "theirs"]]) -> None:
        """Resolve conflicts explicitly (primitive for interactive front-ends)."""
        planned("M3", "Session.apply")

    def commit(
        self,
        message: str = "",
        *,
        on_conflict: OnConflict = "fail",
        strict: Strict = "cycles",
        author: str | None = None,
    ) -> CommitReport:
        """Publish the changes; deterministic, never interactive (REQ-OVL-008)."""
        planned("M3", "Session.commit")

    def discard(self) -> None:
        """Drop the changes. Idempotent."""
        planned("M3", "Session.discard")

    def save_as_variant(self, name: str) -> Variant:
        """Persist the session's changes as a named variant."""
        planned("M4", "Session.save_as_variant")


class Variant(Overlay):
    """Persistent, named overlay spanning any number of tables (ADR-0007).

    Follows the main line head by default (lazy re-evaluation, ADR-0006) or is pinned to
    a revision/tag. Edited through :meth:`session`.
    """

    name: str
    track: Track

    def session(self) -> Session:
        """Open a session whose commit updates this variant."""
        planned("M4", "Variant.session")

    def log(self) -> list[Revision]:
        """The variant's own revision history, newest first (REQ-OVL-014)."""
        planned("M4", "Variant.log")

    def orphans(self) -> list[str]:
        """Overrides whose base parameter was deleted (REQ-OVL-011)."""
        planned("M4", "Variant.orphans")

    def promote(self, *, on_conflict: OnConflict = "fail", message: str = "") -> CommitReport:
        """Apply the variant's changes to the main line (REQ-OVL-012)."""
        planned("M4", "Variant.promote")

    def materialize(
        self, namespace: str, *, include: Literal["touched", "closure"] = "touched"
    ) -> CommitReport:
        """Copy the affected tables into ``namespace`` as independent tables (REQ-OVL-013).

        Details for multi-table variants are decided when M4 starts (ADR-0007).
        """
        planned("M4", "Variant.materialize")
