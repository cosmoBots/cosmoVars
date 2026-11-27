"""Format and evaluation-semantics versions recorded in every store."""
# Design: ADR-0016.

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cosmovars._version import __version__

if TYPE_CHECKING:
    from cosmovars.units.base import UnitSystem

#: Version of the on-disk/DB structure. Bump with a migration.
FORMAT_VERSION = 1

#: Edition of the evaluation engine. Bump on any change of how values are computed.
ENGINE_EDITION = 1
#: Engine editions this one evaluates exactly like they did, or turning only errors into
#: values (ADR-0016): a store pinned to one opens without a warning and takes writes.
ENGINE_COMPATIBLE = frozenset({1})

#: Edition of the native catalogue of units. Bump on any change: adding a unit or a
#: prefix too (``tests/golden/semantics`` keeps each edition and checks the rules).
UNITS_EDITION = 3
#: Unit editions whose every name this one reads the same, only adding new ones.
UNITS_COMPATIBLE = frozenset({1, 2, 3})

#: Edition of the catalogue of constants (``const.*``, ADR-0004): CODATA 2022 and the
#: nominal IAU values. Adding a constant keeps the edition; changing a value makes a new
#: one, which a store takes only with ``adopt_semantics``.
CONSTANTS_EDITION = "cosmovars-1"


@dataclass(frozen=True, slots=True)
class Semantics:
    """Everything that can change a resolved value besides the definitions.

    Each component has editions. A store pinned to editions this cosmovars
    declares compatible (:func:`compatible`) evaluates as before and takes writes, which
    move its header up to the current editions; any other is not available.
    """

    # Design: ADR-0016.

    #: Edition of the evaluation engine (``ENGINE_EDITION``).
    engine: int
    #: Edition of the catalogue of constants, e.g. ``"cosmovars-1"``.
    constants: str
    #: Edition of the native catalogue of units (``UNITS_EDITION``), or the fingerprint
    #: of a unit system of the caller's own (``Store(units=...)``).
    units: int | str


def current_semantics() -> Semantics:
    """Semantics of this engine, read at call time: new stores are pinned to it, and it is
    the one :meth:`~cosmovars.Store.adopt_semantics` can adopt."""
    return Semantics(ENGINE_EDITION, CONSTANTS_EDITION, UNITS_EDITION)


def semantics_of(units: UnitSystem) -> Semantics:
    """The current semantics evaluating with ``units``: the native catalogue's edition if
    it is a native system, its fingerprint if it is the caller's own."""
    from cosmovars.units import native  # lazily: not with ``import cosmovars``

    fingerprint = units.fingerprint()
    if fingerprint == native.registry_fingerprint():
        return current_semantics()
    return Semantics(ENGINE_EDITION, CONSTANTS_EDITION, fingerprint)


def compatible(pinned: Semantics, current: Semantics) -> bool:
    """Whether a store pinned to ``pinned`` evaluates with ``current`` as it did:
    compatible engine and unit editions, or the same fingerprint for a unit system of the
    caller's own, and the same edition of constants (one is kept for now)."""
    if pinned == current:
        return True
    if pinned.constants != current.constants or pinned.engine not in ENGINE_COMPATIBLE:
        return False
    if isinstance(pinned.units, int) and isinstance(current.units, int):
        return pinned.units in UNITS_COMPATIBLE
    return pinned.units == current.units


def upgraded(pinned: Semantics, current: Semantics) -> Semantics:
    """The header a write moves a store pinned to a compatible ``pinned`` up to: the
    current engine and units, the constants it had."""
    return Semantics(current.engine, pinned.constants, current.units)


@dataclass(frozen=True, slots=True)
class StoreHeader:
    """Header written by every backend (``store.json`` / SQLite metadata table)."""

    format_version: int = FORMAT_VERSION
    #: The semantics the store is pinned to (ADR-0016); only adopt_semantics changes it.
    semantics: Semantics = field(default_factory=current_semantics)
    #: Identity of the store, checked when importing spreadsheets (ADR-0009).
    store_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    written_by: str = f"cosmovars {__version__}"
