"""Layout and round-trip logic shared by spreadsheet formats (ODS, XLSX).

Format modules only read and write cells; everything about sheets, the manifest and the
import lives here so both formats behave identically.

Layout: one sheet per table (named ``ns.table``) with :data:`DEFINITION_COLUMNS` and the
informative :data:`VALUE_COLUMNS`; a ``cosmovars`` sheet with the manifest (one
``key, value`` row per :data:`MANIFEST_KEYS`); and a hidden ``cosmovars_base`` sheet with
the definitions as exported, for the three-way import of M3.
"""
# Design: ADR-0009.

from __future__ import annotations

import json
import uuid
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from cosmovars._version import __version__
from cosmovars.errors import ConflictError, MissingSheetWarning, ModelError, SheetError
from cosmovars.io.apply import (
    Definition,
    apply_definitions,
    check_columns,
    own_tables,
    row_definition,
    write_definitions,
)
from cosmovars.model import Parameter, Ref, qualified_table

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
#: The editable cells of one parameter as text, in :data:`DEFINITION_COLUMNS` order.
Cells = tuple[str, ...]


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
    """One parameter as base (exported), current (store head) and proposed (sheet).

    Each version is its editable cells as text, as the sheet shows them, or
    ``None`` where the parameter does not exist: ``proposed is None`` is a row deleted
    from the sheet.
    """

    # Design: ADR-0009.

    ref: str
    base: Cells | None
    current: Cells | None
    proposed: Cells | None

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

    Without ``tables``, those of mounts are left out. Raises
    :class:`~cosmovars.errors.ModelError` for a table that does not exist and
    :class:`~cosmovars.errors.SheetError` for one named like a control sheet.
    """
    wanted = own_tables(store) if tables is None else tables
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
    return qualified_table(ref.table_key)


# --- import -----------------------------------------------------------------------------
def three_way(store: Store, workbook: Workbook, *, force: bool = False) -> list[RowChange]:
    """The rows the sheet changes with respect to its base, with the store's version.

    Raises :class:`~cosmovars.errors.SheetError` for a sheet without manifest, of an
    unknown format, or exported from another store (unless ``force``). A table whose sheet
    is missing is left out, with :class:`~cosmovars.errors.MissingSheetWarning`.
    """
    manifest = workbook.sheets.get(MANIFEST_SHEET)
    if manifest is None:
        raise SheetError("the workbook has no manifest: it can only be imported onto the head")
    meta = _manifest(manifest)
    if not force and meta.get("store_id") != store.header.store_id:
        raise SheetError("the sheet was exported from another store (use force=True)")
    base = _base_cells(workbook.sheets.get(BASE_SHEET, []))
    proposed: dict[str, Cells] = {}
    for sheet, rows in _table_sheets(workbook):
        for row, header, _ in _sheet_rows(sheet, rows):
            ref = f"{sheet}.{row['name']}"
            proposed[ref] = _proposed_cells(row, header, base.get(ref))
    sheets = {sheet for sheet, _ in _table_sheets(workbook)}
    missing = sorted({_table_name(ref) for ref in base} - sheets)
    if missing:
        warnings.warn(
            "tables without their sheet are kept as they are: " + ", ".join(missing),
            MissingSheetWarning,
            stacklevel=3,
        )
    changes = []
    for ref in sorted({*base, *proposed}):
        if _table_name(ref) not in sheets:
            continue
        change = RowChange(ref, base.get(ref), _current_cells(store, ref), proposed.get(ref))
        if change.changed:
            changes.append(change)
    return changes


def apply_workbook(
    store: Store,
    workbook: Workbook,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Import a workbook.

    Every sheet but the control ones is a table. A sheet with a manifest is imported
    three-way, as a session: only the rows changed with respect to the base, a row deleted
    from the sheet deletes its parameter, and the rows the store also changed differently
    are conflicts resolved with ``on_conflict`` (``"ours"`` is the sheet). Returns the
    commit report. A sheet without manifest, an empty store, or ``force`` (a sheet from
    another store) go onto the head like a CSV file, and return ``None``.
    """
    manifest = workbook.sheets.get(MANIFEST_SHEET)
    if manifest is not None:
        meta = _manifest(manifest)
        if not force and store.head is not None:
            if meta.get("store_id") != store.header.store_id:
                raise SheetError("the sheet was exported from another store (use force=True)")
            return _apply_three_way(store, workbook, message, on_conflict)
    tables: dict[str, str | None] = {}
    definitions: list[Definition] = []
    for sheet, rows in _table_sheets(workbook):
        tables[sheet] = None  # sheets carry no table description: keep it
        definitions.extend(
            row_definition(sheet, row, header, where)
            for row, header, where in _sheet_rows(sheet, rows)
        )
    apply_definitions(store, definitions, message, tables)
    return None


def _apply_three_way(
    store: Store, workbook: Workbook, message: str, on_conflict: OnConflict
) -> CommitReport:
    changes = three_way(store, workbook)
    conflicts = [c.ref for c in changes if c.conflict]
    if conflicts and on_conflict == "fail":
        raise ConflictError(conflicts)
    apply = {
        c.ref
        for c in changes
        if c.proposed != c.current and not (c.conflict and on_conflict == "theirs")
    }
    definitions: list[Definition] = []
    tables: dict[str, str | None] = {}
    for sheet, rows in _table_sheets(workbook):
        tables[sheet] = None
        definitions.extend(
            row_definition(sheet, row, header, where)
            for row, header, where in _sheet_rows(sheet, rows)
            if f"{sheet}.{row['name']}" in apply
        )
    deleted = sorted(c.ref for c in changes if c.ref in apply and c.proposed is None)
    with store.session() as session:
        write_definitions(session, definitions, tables)
        for ref in deleted:
            try:
                session.delete(ref)
            except ModelError as exc:
                raise ModelError(f"deleted row {ref}: {exc}") from exc
        return session.commit(message, on_conflict=on_conflict)


def _manifest(rows: Rows) -> dict[str, Any]:
    meta = {cell_text(row[0]): row[1] for row in rows if len(row) >= 2}
    if meta.get("format") != SHEET_FORMAT:
        raise SheetError(f"unknown sheet format {meta.get('format')!r} (expected {SHEET_FORMAT})")
    return meta


def _table_sheets(workbook: Workbook) -> list[tuple[str, Rows]]:
    return [
        (sheet, rows)
        for sheet, rows in workbook.sheets.items()
        if sheet not in (MANIFEST_SHEET, BASE_SHEET)
    ]


def _table_name(ref: str) -> str:
    return ref.rpartition(".")[0]


def _base_cells(rows: Rows) -> dict[str, Cells]:
    """The hidden base sheet: ``ref -> cells`` as exported."""
    if not rows:
        return {}
    header = [cell_text(cell).strip() for cell in rows[0]]
    if header[: 1 + len(DEFINITION_COLUMNS)] != ["table", *DEFINITION_COLUMNS]:
        raise SheetError(f"sheet {BASE_SHEET!r}: unexpected columns")
    base = {}
    for cells in rows[1:]:
        texts = [cell_text(c).strip() for c in cells]
        texts += [""] * (1 + len(DEFINITION_COLUMNS) - len(texts))
        if any(texts):
            base[f"{texts[0]}.{texts[1]}"] = tuple(texts[1 : 1 + len(DEFINITION_COLUMNS)])
    return base


def _proposed_cells(row: Mapping[str, str], header: Sequence[str], base: Cells | None) -> Cells:
    """The row's editable cells; a column the sheet lacks keeps the base cell."""
    return tuple(
        row.get(column, "")
        if column in header or base is None
        else base[DEFINITION_COLUMNS.index(column)]
        for column in DEFINITION_COLUMNS
    )


def _current_cells(store: Store, ref: str) -> Cells | None:
    try:
        return tuple(definition_cells(store.parameter(ref)))
    except ModelError:
        return None


def _sheet_rows(sheet: str, rows: Rows) -> list[tuple[dict[str, str], list[str], str]]:
    """The parameter rows of a table sheet: ``(column -> text, header, location)``."""
    if not rows:
        return []
    header = [cell_text(cell).strip() for cell in rows[0]]
    while header and not header[-1]:
        header.pop()
    check_columns(
        header, f"sheet {sheet!r}", ("name", "expression"), (*DEFINITION_COLUMNS, *VALUE_COLUMNS)
    )
    editable = set(DEFINITION_COLUMNS)
    found = []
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
        found.append((row, header, where))
    return found
