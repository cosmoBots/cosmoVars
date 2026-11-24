"""Format and evaluation-semantics versions recorded in every store (ADR-0016)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cosmovars._version import __version__

if TYPE_CHECKING:
    from cosmovars.units.base import UnitSystem

#: Version of the on-disk/DB structure. Bump with a migration.
FORMAT_VERSION = 1

#: Version of the evaluation engine semantics. Bump when resolved values may change.
ENGINE_SEMANTICS = 1

#: Edition of the catalogue of constants (``const.*``, ADR-0004).
CONSTANTS_EDITION = "CODATA-2022"


@dataclass(frozen=True, slots=True)
class Semantics:
    """Everything that can change a resolved value besides the definitions.

    Only the current semantics of this engine (:func:`current_semantics`) is available:
    older editions are not kept until there is a second one (ADR-0016).
    """

    #: Version of the evaluation engine (``ENGINE_SEMANTICS``).
    engine: int
    #: Edition of the catalogue of constants, e.g. ``"CODATA-2022"``.
    constants: str
    #: Fingerprint of the unit registry.
    units: str


def current_semantics() -> Semantics:
    """Semantics of this engine, read at call time: new stores are pinned to it, and it is
    the one :meth:`~cosmovars.Store.adopt_semantics` can adopt."""
    from cosmovars.units import native  # lazily: not with ``import cosmovars``

    return Semantics(ENGINE_SEMANTICS, CONSTANTS_EDITION, native.registry_fingerprint())


def semantics_of(units: UnitSystem) -> Semantics:
    """The current semantics evaluating with ``units`` (a store given its own system)."""
    return Semantics(ENGINE_SEMANTICS, CONSTANTS_EDITION, units.fingerprint())


@dataclass(frozen=True, slots=True)
class StoreHeader:
    """Header written by every backend (``store.json`` / SQLite metadata table)."""

    format_version: int = FORMAT_VERSION
    #: The semantics the store is pinned to (ADR-0016); only adopt_semantics changes it.
    semantics: Semantics = field(default_factory=current_semantics)
    #: Identity of the store, checked when importing spreadsheets (ADR-0009).
    store_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    written_by: str = f"cosmovars {__version__}"
