"""Format and evaluation-semantics versions recorded in every store (ADR-0016)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from cosmovars._version import __version__

#: Version of the on-disk/DB structure. Bump with a migration.
FORMAT_VERSION = 1

#: Version of the evaluation engine semantics. Bump when resolved values may change.
ENGINE_SEMANTICS = 1


@dataclass(frozen=True, slots=True)
class Semantics:
    """Everything that can change a resolved value besides the definitions."""

    engine: int = ENGINE_SEMANTICS
    constants: str = "unset"  # catalogue edition, e.g. "CODATA-2022" (set in M1, ADR-0004)
    units: str = "unset"  # fingerprint of the unit registry (set in M1, ADR-0004)


def current_semantics() -> Semantics:
    """Semantics of this engine, read at call time; new stores are pinned to it."""
    return Semantics(engine=ENGINE_SEMANTICS)


@dataclass(frozen=True, slots=True)
class StoreHeader:
    """Header written by every backend (``store.json`` / SQLite metadata table)."""

    format_version: int = FORMAT_VERSION
    semantics: Semantics = field(default_factory=current_semantics)
    #: Identity of the store, checked when importing spreadsheets (ADR-0009).
    store_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    written_by: str = f"cosmovars {__version__}"
