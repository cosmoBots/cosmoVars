"""CSV import/export; ``definitions`` or ``values`` mode (REQ-IO-003, REQ-IO-004).

One file holds any number of tables: the first column, ``table``, has the qualified table
name (``ns.table``) and ``name`` the parameter name relative to it.
"""

from __future__ import annotations

import csv
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars.errors import ModelError, UnknownFieldWarning
from cosmovars.io.apply import Definition, apply_definitions
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import DEFINITION_COLUMNS, VALUE_COLUMNS
from cosmovars.model import ParamType, Ref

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
        _check_header(header, path.name)
        rows = []
        for cells in reader:
            where = f"{path.name}, line {reader.line_num}"
            if not any(cell.strip() for cell in cells):
                continue
            if len(cells) > len(header):
                raise ModelError(f"{where}: {len(cells)} cells but {len(header)} columns")
            row = dict(zip(header, (cell.strip() for cell in cells), strict=False))
            rows.append(_definition(row, header, where))
    return rows


def _check_header(header: list[str], where: str) -> None:
    if not header:
        raise ModelError(f"{where}: empty file")
    duplicated = sorted({column for column in header if header.count(column) > 1})
    if duplicated:
        raise ModelError(f"{where}: duplicate column(s) {', '.join(duplicated)}")
    if "expression" not in header and "value" in header:
        raise ModelError(f"{where}: a values export cannot be imported; use mode 'definitions'")
    missing = [column for column in ("table", "name", "expression") if column not in header]
    if missing:
        raise ModelError(f"{where}: missing column(s) {', '.join(missing)}")
    unknown = [c for c in header if c not in DEFINITIONS_HEADER and c not in VALUE_COLUMNS]
    if unknown:
        warnings.warn(
            f"{where}: unknown column(s) {', '.join(unknown)} ignored",
            UnknownFieldWarning,
            stacklevel=4,
        )


def _definition(row: dict[str, str], header: list[str], where: str) -> Definition:
    """A row as a :class:`Definition`; a cell missing at the end of the row is empty."""
    fields: dict[str, Any] = {}

    def cell(column: str) -> str:
        return row.get(column, "")

    if cell("type"):
        try:
            fields["type"] = ParamType(cell("type"))
        except ValueError:
            kinds = ", ".join(t.value for t in ParamType)
            raise ModelError(f"{where}: type must be one of {kinds}") from None
    for column in ("unit", "uncertainty", "min", "max", "description"):
        if column in header:
            fields[column] = cell(column)
    if "tol_upper" in header or "tol_lower" in header:
        upper, lower = cell("tol_upper"), cell("tol_lower")
        if bool(upper) != bool(lower):
            raise ModelError(f"{where}: tol_upper and tol_lower go together")
        fields["tolerance"] = (upper, lower) if upper else ""
    if "tags" in header:
        fields["tags"] = frozenset(tag.strip() for tag in cell("tags").split(",") if tag.strip())
    if "locked" in header:
        locked = cell("locked").lower()
        if locked not in ("", "true", "false"):
            raise ModelError(f"{where}: locked must be true or false")
        fields["locked"] = locked == "true"
    if not cell("table") or not cell("name"):
        raise ModelError(f"{where}: table and name are required")
    return Definition(cell("table"), cell("name"), cell("expression"), fields, where)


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
