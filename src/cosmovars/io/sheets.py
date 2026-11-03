"""Layout and round-trip logic shared by spreadsheet formats (ODS, XLSX), ADR-0009.

Format modules only read and write cells; everything about sheets, the manifest and the
three-way import lives here so both formats behave identically.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from cosmovars._planned import planned
from cosmovars.io.registry import Mode
from cosmovars.model import Parameter

if TYPE_CHECKING:
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store

#: Layout version written in the manifest; bump on incompatible layout changes.
SHEET_FORMAT = "cosmovars-sheet-v1"
MANIFEST_SHEET = "cosmovars"
BASE_SHEET = "cosmovars_base"  # hidden control sheet with the base definitions

#: Editable columns, in order; tolerance, uncertainty and bounds are expressions
#: (ADR-0017). ``value``, ``status`` and ``notices`` are informative only.
DEFINITION_COLUMNS = (
    "name", "expression", "unit", "type", "tol_upper", "tol_lower", "uncertainty", "min", "max",
    "description", "tags", "locked",
)  # fmt: skip
VALUE_COLUMNS = ("value", "status", "notices")
MANIFEST_KEYS = (
    "format", "store_id", "base_head", "semantics", "export_id", "exported_at", "written_by",
)  # fmt: skip

#: A sheet as plain cell values: rows of cells (str, int, float, bool or None).
Rows = Sequence[Sequence[Any]]


@dataclass(frozen=True, slots=True)
class Workbook:
    """Format-independent content of a spreadsheet: sheet name -> rows."""

    sheets: Mapping[str, Rows] = field(default_factory=dict)
    hidden: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class RowChange:
    """One parameter as base (exported), current (store head) and proposed (sheet)."""

    ref: str
    base: Parameter | None
    current: Parameter | None
    proposed: Parameter | None

    @property
    def changed(self) -> bool:
        """The sheet modifies the parameter with respect to the base."""
        return self.proposed != self.base

    @property
    def conflict(self) -> bool:
        """Both the store and the sheet changed it, to different definitions."""
        return self.changed and self.current != self.base and self.proposed != self.current


def to_workbook(store: Store, *, mode: Mode, tables: list[str] | None = None) -> Workbook:
    """Build sheets, manifest and base sheet for ``store``."""
    planned("M2", "spreadsheet export layout")


def three_way(store: Store, workbook: Workbook, *, force: bool = False) -> list[RowChange]:
    """Compare base/current/proposed for every row; rejects a foreign ``store_id``."""
    planned("M3", "three-way spreadsheet import")


def apply_workbook(
    store: Store, workbook: Workbook, *, on_conflict: OnConflict = "fail", force: bool = False
) -> CommitReport | None:
    """Import a workbook: as a three-way session if it has a manifest (M3), else onto head."""
    planned("M2", "spreadsheet import")
