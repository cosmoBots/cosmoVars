"""CSV import/export; ``definitions`` or ``values`` mode (REQ-IO-003, REQ-IO-004).

One file holds any number of tables: the first column, ``table``, has the qualified table
name (``ns.table``) and ``name`` the parameter name relative to it.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars._planned import planned
from cosmovars.errors import ModelError
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import DEFINITION_COLUMNS
from cosmovars.model import Ref

if TYPE_CHECKING:
    from cosmovars.model import Parameter, ResolvedValue
    from cosmovars.store import Store

#: Columns of each mode, in order. Values carry the resolved ADR-0017 fields in the unit
#: of the value, and ``error`` holds ``code: message`` for a value in error.
DEFINITIONS_HEADER = ("table", *DEFINITION_COLUMNS)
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
    by_ref = store.snapshot().by_ref()
    refs = sorted(selected(store, by_ref, tables))
    header: tuple[str, ...]
    if mode == "definitions":
        header, rows = DEFINITIONS_HEADER, [_definition_row(store.parameter(str(r))) for r in refs]
    else:
        header, rows = VALUES_HEADER, [_value_row(r, by_ref[r]) for r in refs]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        for ref, row in zip(refs, rows, strict=True):
            writer.writerow([table_of(ref), ref.name, *row])


def import_(store: Store, path: Path) -> None:
    """Read definitions from ``path`` into ``store``."""
    planned("M2", "csv import")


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
    """Qualified name of the table of ``ref`` (``ns.table`` or ``table``)."""
    return ref.table if ref.namespace is None else f"{ref.namespace}.{ref.table}"


def _definition_row(param: Parameter) -> list[Any]:
    """Cells after ``table`` and ``name``, in :data:`DEFINITION_COLUMNS` order."""
    upper, lower = param.tolerance or ("", "")
    return [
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
        _cell(param.locked),
    ]


def _value_row(ref: Ref, entry: ResolvedValue) -> list[Any]:
    """Cells after ``table`` and ``name``, in :data:`VALUES_HEADER` order."""
    upper, lower = entry.tolerance or (None, None)
    error = "" if entry.error is None else f"{entry.error.code.value}: {entry.error.message}"
    return [
        "" if entry.error is not None else _cell(entry.value),
        entry.unit or "",
        entry.status.value,
        _cell(upper),
        _cell(lower),
        _cell(entry.uncertainty),
        _cell(entry.min),
        _cell(entry.max),
        "; ".join(notice.code.value for notice in entry.notices),
        error,
    ]


def _cell(value: object) -> str:
    """Text of a value: ``true``/``false``, integral floats without ``.0``, every digit."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    return value if isinstance(value, str) else repr(value)
