"""Layout and round-trip logic shared by spreadsheet formats (ODS, XLSX), ADR-0009.

Format modules only read and write cells; everything about sheets, the manifest and the
import lives here so both formats behave identically.

Layout: one sheet per table (named ``ns.table``) with :data:`DEFINITION_COLUMNS` and the
informative :data:`VALUE_COLUMNS`; a ``cosmovars`` sheet with the manifest (one
``key, value`` row per :data:`MANIFEST_KEYS`); and a hidden ``cosmovars_base`` sheet with
the definitions as exported, for the three-way import of M3.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from cosmovars._planned import planned
from cosmovars._version import __version__
from cosmovars.errors import ModelError, SheetError
from cosmovars.io.apply import Definition, apply_definitions, check_columns, row_definition
from cosmovars.model import Parameter, Ref

if TYPE_CHECKING:
    from cosmovars.model import ResolvedValue
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store

#: Layout version written in the manifest; bump on incompatible layout changes.
SHEET_FORMAT = "cosmovars-sheet-v1"
MANIFEST_SHEET = "cosmovars"
BASE_SHEET = "cosmovars_base"  # hidden control sheet with the base definitions

#: Editable columns, in order; tolerance, uncertainty and bounds are expressions
#: (ADR-0017). The value columns are informative only: ``value_unit`` is the unit of
#: ``value``, which ``unit`` (the declared one) does not show when it is empty.
DEFINITION_COLUMNS = (
    "name", "expression", "unit", "type", "tol_upper", "tol_lower", "uncertainty", "min", "max",
    "description", "tags", "locked",
)  # fmt: skip
VALUE_COLUMNS = ("value", "value_unit", "status", "notices")
MANIFEST_KEYS = (
    "format", "store_id", "base_head", "semantics", "export_id", "exported_at", "written_by",
)  # fmt: skip

#: A sheet as plain cell values: rows of cells (str, int, float, bool, None or Formula).
Rows = Sequence[Sequence[Any]]


@dataclass(frozen=True, slots=True)
class Formula:
    """A cell with a native formula: never written, and an error of its row on import."""

    text: str


@dataclass(frozen=True, slots=True)
class Workbook:
    """Format-independent content of a spreadsheet: sheet name -> rows, in order."""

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


# --- export -----------------------------------------------------------------------------
def to_workbook(store: Store, *, tables: list[str] | None = None) -> Workbook:
    """Table sheets, manifest and hidden base sheet for ``store`` (or some tables).

    Raises :class:`~cosmovars.errors.ModelError` for a table that does not exist and
    :class:`~cosmovars.errors.SheetError` for one named like a control sheet.
    """
    wanted = store.tables() if tables is None else tables
    known = set(store.tables())
    for table in wanted:
        if table not in known:
            raise ModelError(f"no table {table!r}")
        if table in (MANIFEST_SHEET, BASE_SHEET):
            raise SheetError(f"table {table!r} has the name of a control sheet")
    by_ref = store.snapshot().by_ref()
    sheets: dict[str, list[list[Any]]] = {
        table: [[*DEFINITION_COLUMNS, *VALUE_COLUMNS]] for table in wanted
    }
    base: list[list[Any]] = [["table", *DEFINITION_COLUMNS]]
    for ref in sorted(by_ref):
        table = _table_of(ref)
        if table in sheets:
            cells = definition_cells(store.parameter(str(ref)))
            sheets[table].append([*cells, *_value_cells(by_ref[ref])])
            base.append([table, *cells])
    head = store.head
    manifest = {
        "format": SHEET_FORMAT,
        "store_id": store.header.store_id,
        "base_head": "" if head is None else head,
        "semantics": json.dumps(_semantics(store), sort_keys=True),
        "export_id": str(uuid.uuid4()),
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "written_by": f"cosmovars {__version__}",
    }
    sheets[MANIFEST_SHEET] = [[key, manifest[key]] for key in MANIFEST_KEYS]
    sheets[BASE_SHEET] = base
    return Workbook(sheets, frozenset({BASE_SHEET}))


def definition_cells(param: Parameter) -> list[str]:
    """Text cells of ``param`` in :data:`DEFINITION_COLUMNS` order."""
    upper, lower = param.tolerance or ("", "")
    return [
        param.name,
        param.expression,
        param.unit or "",
        param.type.value,
        upper,
        lower,
        param.uncertainty or "",
        param.min or "",
        param.max or "",
        param.description,
        ", ".join(sorted(param.tags)),
        cell_text(param.locked),
    ]


def cell_text(value: object) -> str:
    """Text of a value: ``true``/``false``, integral floats without ``.0``, every digit."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    return value if isinstance(value, str) else repr(value)


def _value_cells(entry: ResolvedValue) -> list[Any]:
    """Cells in :data:`VALUE_COLUMNS` order; ``value`` is a number cell when numeric."""
    value = entry.value
    if entry.error is not None:
        cell: Any = ""
    elif isinstance(value, int | float) and not isinstance(value, bool):
        cell = value
    else:
        cell = cell_text(value)
    notices = "; ".join(n.code.value for n in entry.notices)
    unit = "" if entry.error is not None else entry.unit or ""
    return [cell, unit, entry.status.value, notices]


def _semantics(store: Store) -> dict[str, Any]:
    semantics = store.header.semantics
    return {"engine": semantics.engine, "constants": semantics.constants, "units": semantics.units}


def _table_of(ref: Ref) -> str:
    return ref.table if ref.namespace is None else f"{ref.namespace}.{ref.table}"


# --- import -----------------------------------------------------------------------------
def three_way(store: Store, workbook: Workbook, *, force: bool = False) -> list[RowChange]:
    """Compare base/current/proposed for every row; rejects a foreign ``store_id``."""
    planned("M3", "three-way spreadsheet import")


def apply_workbook(
    store: Store,
    workbook: Workbook,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Import a workbook onto the head, as one revision (ADR-0009).

    Every sheet but the control ones is a table. A sheet with a manifest is imported only
    when that gives what the three-way import of M3 would: into an empty store, or into
    the store it came from while nobody has written to it since the export. Otherwise
    (another store, or a head that moved) the import is planned for M3. A sheet without
    manifest always goes onto the head, like a CSV file. ``on_conflict`` and ``force``
    only matter for the three-way import.
    """
    manifest = workbook.sheets.get(MANIFEST_SHEET)
    if manifest is not None:
        _check_base(store, manifest)
    tables: dict[str, str | None] = {}
    definitions: list[Definition] = []
    for sheet, rows in workbook.sheets.items():
        if sheet in (MANIFEST_SHEET, BASE_SHEET):
            continue
        tables[sheet] = None  # sheets carry no table description: keep it
        definitions.extend(_sheet_definitions(sheet, rows))
    apply_definitions(store, definitions, message, tables)
    return None


def _check_base(store: Store, manifest: Rows) -> None:
    """Accept the manifest only where importing onto the head equals the three-way import."""
    meta = {cell_text(row[0]): row[1] for row in manifest if len(row) >= 2}
    if meta.get("format") != SHEET_FORMAT:
        raise SheetError(f"unknown sheet format {meta.get('format')!r} (expected {SHEET_FORMAT})")
    if store.head is None:
        return  # an empty store: nothing to overwrite
    same_store = meta.get("store_id") == store.header.store_id
    if same_store and cell_text(meta.get("base_head")) == str(store.head):
        return  # nobody wrote since the export: current == base
    planned("M3", "three-way import of a sheet from another store or an older revision")


def _sheet_definitions(sheet: str, rows: Rows) -> list[Definition]:
    if not rows:
        return []
    header = [cell_text(cell).strip() for cell in rows[0]]
    while header and not header[-1]:
        header.pop()
    check_columns(
        header, f"sheet {sheet!r}", ("name", "expression"), (*DEFINITION_COLUMNS, *VALUE_COLUMNS)
    )
    editable = set(DEFINITION_COLUMNS)
    definitions = []
    for number, cells in enumerate(rows[1:], start=2):
        where = f"sheet {sheet!r}, row {number}"
        texts = ["" if isinstance(c, Formula) else cell_text(c).strip() for c in cells]
        if not any(texts) and not any(isinstance(c, Formula) for c in cells):
            continue
        if any(texts[len(header) :]):
            raise ModelError(f"{where}: cells beyond the last column")
        row = dict(zip(header, texts, strict=False))
        formulas = [
            column
            for column, cell in zip(header, cells, strict=False)
            if isinstance(cell, Formula) and column in editable
        ]
        if formulas:
            raise SheetError(
                f"{where}: {row.get('name') or '?'}: formula in {', '.join(formulas)}; "
                "write the expression as text"
            )
        definitions.append(row_definition(sheet, row, header, where))
    return definitions
