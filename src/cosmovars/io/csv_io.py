"""CSV import/export; ``definitions`` or ``values`` mode (REQ-IO-003, REQ-IO-004).

One file holds any number of tables: the first column, ``table``, has the qualified table
name (``ns.table``) and ``name`` the parameter name relative to it.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars.errors import ModelError
from cosmovars.io.apply import (
    Definition,
    apply_definitions,
    check_columns,
    own_tables,
    row_definition,
)
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import DEFINITION_COLUMNS, VALUE_COLUMNS, cell_text, definition_cells
from cosmovars.model import Ref, qualified_table

if TYPE_CHECKING:
    from cosmovars.model import ResolvedValue
    from cosmovars.store import Store

#: Columns of each mode, in order. Values carry the resolved ADR-0017 fields in the unit
#: of the value, and ``error`` holds ``code: message`` for a value in error.
DEFINITIONS_HEADER = ("table", *DEFINITION_COLUMNS)
KNOWN_COLUMNS = (*DEFINITIONS_HEADER, *VALUE_COLUMNS)  # informative ones are ignored
VALUES_HEADER = (
    "table", "name", "value", "unit", "status", "tol_upper", "tol_lower", "uncertainty",
    "min", "max", "notices", "error",
)  # fmt: skip


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write the parameters of ``store`` (or of ``tables``) to ``path``.

    Rows follow reference order (root namespace first). Raises
    :class:`~cosmovars.errors.ModelError` for a table that does not exist.
    """
    if mode == "definitions" and tables is None:
        tables = own_tables(store)
    by_ref = store.snapshot().by_ref()
    refs = sorted(selected(store, by_ref, tables))
    header: tuple[str, ...]
    if mode == "definitions":
        header, rows = DEFINITIONS_HEADER, [definition_cells(store.parameter(str(r))) for r in refs]
    else:
        header, rows = VALUES_HEADER, [_value_row(r, by_ref[r]) for r in refs]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        for ref, row in zip(refs, rows, strict=True):
            writer.writerow([table_of(ref), *row])


def import_(store: Store, path: Path, *, message: str = "") -> None:
    """Read definitions from ``path`` into ``store`` as one revision (ADR-0009).

    ``table``, ``name`` and ``expression`` are required columns. A missing column keeps
    the current value of its field and an empty cell clears it (``type`` cannot be
    cleared: empty keeps it). Parameters not in the file are kept. Unknown columns give
    :class:`~cosmovars.errors.UnknownFieldWarning`; ``value``, ``status`` and ``notices``
    are informative and ignored. Raises :class:`~cosmovars.errors.ModelError` with the
    line of the first bad row; nothing is written then.
    """
    apply_definitions(store, read_definitions(path), message)


def read_definitions(path: Path) -> list[Definition]:
    """The rows of a ``definitions`` CSV file, validated but not applied."""
    with path.open(encoding="utf-8-sig", newline="") as file:  # -sig: BOM of some editors
        reader = csv.reader(file)
        header = [cell.strip() for cell in next(reader, [])]
        check_columns(header, path.name, ("table", "name", "expression"), KNOWN_COLUMNS)
        rows = []
        for cells in reader:
            where = f"{path.name}, line {reader.line_num}"
            if not any(cell.strip() for cell in cells):
                continue
            if len(cells) > len(header):
                raise ModelError(f"{where}: {len(cells)} cells but {len(header)} columns")
            row = dict(zip(header, (cell.strip() for cell in cells), strict=False))
            rows.append(row_definition(row.get("table", ""), row, header, where))
    return rows


def selected(store: Store, refs: Any, tables: list[str] | None) -> list[Ref]:
    """The references of ``refs`` that belong to ``tables`` (all of them if ``None``)."""
    if tables is None:
        return list(refs)
    known = set(store.tables())
    for table in tables:
        if table not in known:
            raise ModelError(f"no table {table!r}")
    wanted = set(tables)
    return [ref for ref in refs if table_of(ref) in wanted]


def table_of(ref: Ref) -> str:
    """Qualified name of the table of ``ref`` (``table`` or ``ns1.ns2.table``)."""
    return qualified_table(ref.table_key)


def _value_row(ref: Ref, entry: ResolvedValue) -> list[Any]:
    """Cells after ``table``, in :data:`VALUES_HEADER` order."""
    upper, lower = entry.tolerance or (None, None)
    error = "" if entry.error is None else f"{entry.error.code.value}: {entry.error.message}"
    return [
        ref.name,
        "" if entry.error is not None else cell_text(entry.value),
        entry.unit or "",
        entry.status.value,
        cell_text(upper),
        cell_text(lower),
        cell_text(entry.uncertainty),
        cell_text(entry.min),
        cell_text(entry.max),
        "; ".join(notice.code.value for notice in entry.notices),
        error,
    ]
