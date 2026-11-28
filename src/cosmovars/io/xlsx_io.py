"""Excel import/export (extra ``xlsx``) with the same layout as ODS.

Values plus the expression as text, never native formulas. Layout and round-trip logic
live in :mod:`cosmovars.io.sheets`; this module only reads and writes cells, with
openpyxl loaded lazily so ``import cosmovars`` does not need it.

Unlike ODS, the files are not byte-identical between equal exports: openpyxl stamps the
current time in the document properties and in the zip entries.
"""
# Design: ADR-0009.

from __future__ import annotations

import zipfile
from datetime import date, datetime, time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars._features import require
from cosmovars.errors import SheetError
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import Formula, Workbook, apply_workbook, to_workbook

if TYPE_CHECKING:
    from cosmovars.overlay import CommitReport, OnConflict
    from cosmovars.store import Store

#: Excel refuses longer sheet names (it "repairs" the file and renames them).
MAX_SHEET_NAME = 31


# --- writer -----------------------------------------------------------------------------
def write_workbook(workbook: Workbook, path: Path) -> None:
    """Write sheets as plain text/number cells (never formulas).

    Strings are text cells, even those starting with ``=`` that openpyxl would take as
    formulas; ints and floats are number cells; ``None`` and ``""`` leave the cell empty.
    Hidden sheets get the ``hidden`` state, which Excel lets the user undo.
    """
    openpyxl = require("openpyxl", extra="xlsx", feature="Excel export")
    exceptions = require("openpyxl.utils.exceptions", extra="xlsx", feature="Excel export")

    _check_names(workbook)
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in workbook.sheets.items():
        sheet = book.create_sheet(title=name)
        if name in workbook.hidden:
            sheet.sheet_state = "hidden"
        for r, row in enumerate(rows, start=1):
            for c, value in enumerate(row, start=1):
                if value is None or value == "":
                    continue
                try:
                    _write_cell(sheet.cell(row=r, column=c), value)
                except exceptions.IllegalCharacterError:
                    raise SheetError(
                        f"sheet {name!r}, row {r}: control characters cannot go in an XLSX cell"
                    ) from None
    book.save(path)


def _check_names(workbook: Workbook) -> None:
    seen: dict[str, str] = {}
    for name in workbook.sheets:
        if len(name) > MAX_SHEET_NAME:
            raise SheetError(
                f"sheet {name!r}: Excel sheet names have at most {MAX_SHEET_NAME} characters"
            )
        other = seen.setdefault(name.casefold(), name)
        if other != name:
            raise SheetError(f"sheets {other!r} and {name!r}: Excel ignores case in sheet names")


def _write_cell(cell: Any, value: Any) -> None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        cell.value = value
    elif isinstance(value, str):
        cell.value = value
        cell.data_type = "s"  # openpyxl turns "=..." into a formula: never one
    else:
        raise TypeError(f"cannot write a cell of type {type(value).__name__}")


# --- reader -----------------------------------------------------------------------------
def read_workbook(path: Path) -> Workbook:
    """Read every sheet as plain cell values (str, float, bool, ``None`` or Formula).

    Numbers are floats, as in ODS; dates and times become ISO text and error cells
    (``#DIV/0!``) their text. Empty rows and cells at the end are dropped; empty cells
    between values are ``None``.
    """
    openpyxl = require("openpyxl", extra="xlsx", feature="Excel import")
    exceptions = require("openpyxl.utils.exceptions", extra="xlsx", feature="Excel import")

    try:
        # A file object, so openpyxl does not insist on the .xlsx suffix.
        with path.open("rb") as stream:
            book = openpyxl.load_workbook(stream, data_only=False)
    except (zipfile.BadZipFile, KeyError, exceptions.InvalidFileException):
        raise SheetError(f"{path.name}: not an XLSX file") from None
    sheets: dict[str, list[list[Any]]] = {}
    hidden: set[str] = set()
    for sheet in book.worksheets:
        sheets[sheet.title] = _rows(sheet)
        if sheet.sheet_state != "visible":
            hidden.add(sheet.title)
    return Workbook(sheets, frozenset(hidden))


def _rows(sheet: Any) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for cells in sheet.iter_rows():
        row = [_value(cell) for cell in cells]
        while row and row[-1] is None:
            row.pop()
        rows.append(row)
    while rows and not rows[-1]:
        rows.pop()
    return rows


def _value(cell: Any) -> Any:
    value = cell.value
    if value is None:
        return None
    if cell.data_type == "f":
        # A plain formula is its text ("=A1*2"); array formulas are objects with .text.
        return Formula(str(getattr(value, "text", value)))
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    text = str(value)
    return text or None


# --- format entry points ----------------------------------------------------------------
def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` (or some tables) to ``path``: definitions and informative values."""
    require("openpyxl", extra="xlsx", feature="Excel export")  # before any work
    write_workbook(to_workbook(store, tables=tables), path)


def import_(
    store: Store,
    path: Path,
    *,
    message: str = "",
    on_conflict: OnConflict = "fail",
    force: bool = False,
) -> CommitReport | None:
    """Read ``path`` into ``store`` (see :func:`~cosmovars.io.sheets.apply_workbook`)."""
    workbook = read_workbook(path)
    return apply_workbook(store, workbook, message=message, on_conflict=on_conflict, force=force)
