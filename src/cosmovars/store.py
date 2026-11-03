"""The store: tables, history, sessions, variants, tags and mounts."""

from __future__ import annotations

import threading
from collections.abc import Mapping
from contextlib import AbstractContextManager
from pathlib import Path

from cosmovars._planned import planned
from cosmovars.backends.base import Backend, Revision, Tag
from cosmovars.backends.jsonfile import JsonFileBackend
from cosmovars.backends.memory import MemoryBackend
from cosmovars.backends.sqlite import SQLiteBackend
from cosmovars.model import Track
from cosmovars.mounts import Mount
from cosmovars.overlay import (
    CommitReport,
    Diff,
    OnConflict,
    ParameterSpace,
    Session,
    Strict,
    Variant,
)
from cosmovars.semantics import Semantics, StoreHeader
from cosmovars.units.base import UnitSystem


class Store(ParameterSpace):
    """A set of tables sharing one dependency graph and one history (ADR-0008).

    Direct writes (:meth:`set`, :meth:`delete`…) are implicit commits, one revision each;
    use :meth:`update`/:meth:`transaction` to group them, or a :meth:`session` to isolate
    them.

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
    ) -> None:
        self.backend: Backend = backend if backend is not None else MemoryBackend()
        self.strict: Strict = strict
        self._units = units
        self._lock = threading.RLock()

    @classmethod
    def open(
        cls,
        path: str | Path,
        *,
        units: UnitSystem | None = None,
        strict: Strict = "cycles",
    ) -> Store:
        """Open a store by path: ``*.cvstore`` directory (JSON) or ``*.sqlite3`` file.

        ``units`` and ``strict`` as in the constructor.
        """
        path = Path(path)
        backend: Backend = (
            SQLiteBackend(path) if path.suffix == ".sqlite3" else JsonFileBackend(path)
        )
        return cls(backend, units=units, strict=strict)

    # --- metadata -----------------------------------------------------------------------
    @property
    def header(self) -> StoreHeader:
        """Format and semantics header (ADR-0016)."""
        planned("M2", "Store.header")

    @property
    def head(self) -> int | None:
        """Current revision id of the main line."""
        planned("M1", "Store.head")

    # --- grouped writes (REQ-VER-005) ----------------------------------------------------
    def update(self, changes: Mapping[str, str], *, message: str = "") -> int:
        """Set several parameters in a single revision; returns its id."""
        planned("M1", "Store.update")

    def transaction(self, message: str = "") -> AbstractContextManager[Store]:
        """Context manager grouping every write inside the block into a single revision."""
        planned("M1", "Store.transaction")

    # --- sessions and variants (ADR-0007) ----------------------------------------------
    def session(self) -> Session:
        """Open an isolated session over the current head."""
        planned("M3", "Store.session")

    def variant(self, name: str, *, track: Track = "head") -> Variant:
        """Get or create a named variant."""
        planned("M4", "Store.variant")

    def variants(self) -> list[str]:
        """Names of all variants."""
        planned("M4", "Store.variants")

    # --- history (ADR-0008) --------------------------------------------------------------
    def log(self) -> list[Revision]:
        """History of the main line, newest first."""
        planned("M4", "Store.log")

    def at(self, revision: int | str) -> ParameterSpace:
        """Read-only view at a revision id or tag name."""
        planned("M4", "Store.at")

    def diff(self, a: int | str, b: int | str) -> Diff:
        """Differences between two revisions or tags."""
        planned("M4", "Store.diff")

    def revert(self, revision: int, *, message: str = "") -> int:
        """Undo ``revision`` with a new revision; history is never rewritten."""
        planned("M4", "Store.revert")

    def tag(self, name: str, *, revision: int | None = None, variant: str | None = None) -> Tag:
        """Create an immutable tag freezing values and semantics (REQ-VER-007).

        Raises :class:`~cosmovars.errors.ModelError` if the tag already exists or its name
        looks like a revision id (``r<n>``, how the CLI and REST API write revisions).
        """
        planned("M4", "Store.tag")

    def tags(self) -> Mapping[str, Tag]:
        """All tags."""
        planned("M4", "Store.tags")

    # --- mounts (ADR-0015) ---------------------------------------------------------------
    def mount(
        self,
        name: str,
        source: Store | str | Path,
        *,
        track: Track | None = None,
    ) -> Mount:
        """Mount another store as the read-only namespace ``name``.

        ``track`` pins the mount to a revision id or tag name, or follows the source head
        with ``"head"``. ``None`` pins it to the source's current head.
        """
        planned("M4", "Store.mount")

    def update_mount(
        self, name: str, *, track: Track | None = None, on_conflict: OnConflict = "fail"
    ) -> CommitReport:
        """Change what a mount follows; reports affected values (REQ-STO-004).

        ``track`` as in :meth:`mount`; ``None`` re-pins it to the source's current head.
        """
        planned("M4", "Store.update_mount")

    def mounts(self) -> Mapping[str, Mount]:
        """All mounts."""
        planned("M4", "Store.mounts")

    # --- semantics (ADR-0016) ------------------------------------------------------------
    def adopt_semantics(self, semantics: Semantics, *, message: str = "") -> CommitReport:
        """Switch to a new evaluation semantics with an impact report (REQ-SEM-006)."""
        planned("M4", "Store.adopt_semantics")
