"""Apply imported definitions onto the head of a store (ADR-0009).

Shared by every format: each one reads its file into :class:`Definition` rows and
:func:`apply_definitions` writes them as one revision. Formats made of rows of text
cells (CSV, spreadsheets) also share :func:`check_columns` and :func:`row_definition`.
"""

from __future__ import annotations

import warnings
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cosmovars.errors import CosmovarsError, ModelError, UnknownFieldWarning
from cosmovars.model import Parameter, ParamType, tolerance_pair

if TYPE_CHECKING:
    from cosmovars.overlay import ParameterSpace
    from cosmovars.store import Store


@dataclass(frozen=True, slots=True)
class Definition:
    """One parameter read from a file.

    ``fields`` holds keyword arguments of :meth:`Store.set` besides the expression, with
    the meaning they have there (``""`` clears ``unit``, ``tolerance``…). A field the
    file does not have is left out and keeps its current value.
    """

    table: str  # qualified: ``table`` or ``ns.table``
    name: str
    expression: str
    fields: Mapping[str, Any]
    where: str  # location for error messages, e.g. ``geom.csv, line 3``


def apply_definitions(
    store: Store,
    definitions: Sequence[Definition],
    message: str = "",
    tables: Mapping[str, str | None] | None = None,
) -> None:
    """Write ``definitions`` into ``store`` as a single revision, or nothing at all.

    Missing tables are created, also those of ``tables`` (qualified name -> description,
    ``None`` to keep it) that have no definitions; existing ones take the description
    given. Parameters of the store that the file does not mention are kept. A row equal
    to the current definition is skipped, so importing an unchanged export of a locked
    parameter is not an error. Raises :class:`~cosmovars.errors.ModelError` with the
    location of the first bad row.
    """
    with store.transaction(message):
        write_definitions(store, definitions, tables)


def write_definitions(
    space: ParameterSpace,
    definitions: Sequence[Definition],
    tables: Mapping[str, str | None] | None = None,
) -> None:
    """Write ``definitions`` into a store or a session, as :func:`apply_definitions`
    describes; grouping the writes is up to the caller."""
    seen: set[tuple[str, str]] = set()
    for row in definitions:
        if (row.table, row.name) in seen:
            raise ModelError(f"{row.where}: duplicate parameter {row.table}.{row.name}")
        seen.add((row.table, row.name))
    known = set(space.tables())
    for table, description in (tables or {}).items():
        try:
            if table not in known:
                space.create_table(table, description=description or "")
                known.add(table)
            elif description is not None and space.table_description(table) != description:
                space.set_table_description(table, description)
        except CosmovarsError as exc:
            raise ModelError(f"table {table!r}: {exc}") from exc
    for row in definitions:
        ref = f"{row.table}.{row.name}"
        try:
            if row.table not in known:
                space.create_table(row.table)
                known.add(row.table)
            existing = _parameter(space, ref)
            if existing is not None and _unchanged(existing, row):
                continue
            space.set(ref, row.expression, **row.fields)
        except CosmovarsError as exc:
            raise ModelError(f"{row.where}: {ref}: {exc}") from exc


def check_columns(
    header: Sequence[str], where: str, required: Sequence[str], known: Collection[str]
) -> None:
    """Reject a header without ``required`` columns or with repeated ones.

    Columns not in ``known`` give :class:`~cosmovars.errors.UnknownFieldWarning`.
    """
    if not header:
        raise ModelError(f"{where}: empty file")
    duplicated = sorted({column for column in header if header.count(column) > 1})
    if duplicated:
        raise ModelError(f"{where}: duplicate column(s) {', '.join(duplicated)}")
    if "expression" not in header and "value" in header:
        raise ModelError(f"{where}: a values export cannot be imported; use mode 'definitions'")
    missing = [column for column in required if column not in header]
    if missing:
        raise ModelError(f"{where}: missing column(s) {', '.join(missing)}")
    unknown = [column for column in header if column not in known]
    if unknown:
        warnings.warn(
            f"{where}: unknown column(s) {', '.join(unknown)} ignored",
            UnknownFieldWarning,
            stacklevel=4,
        )


def row_definition(
    table: str, row: Mapping[str, str], header: Collection[str], where: str
) -> Definition:
    """A row of text cells as a :class:`Definition`.

    A column not in ``header`` keeps its field and an empty cell clears it (an empty
    ``type`` keeps it); a cell missing at the end of the row is empty.
    """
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
    if not table or not cell("name"):
        raise ModelError(f"{where}: table and name are required")
    return Definition(table, cell("name"), cell("expression"), fields, where)


def _parameter(space: ParameterSpace, ref: str) -> Parameter | None:
    try:
        return space.parameter(ref)
    except ModelError:
        return None


def _unchanged(existing: Parameter, row: Definition) -> bool:
    """``row`` would store exactly ``existing`` (texts compared without outer spaces)."""
    fields = row.fields
    tolerance = fields.get("tolerance")
    try:
        candidate = Parameter(
            existing.name,
            row.expression.strip(),
            type=fields.get("type") or existing.type,
            unit=_text(fields, "unit", existing.unit),
            description=fields.get("description", existing.description),
            tags=frozenset(fields.get("tags", existing.tags)),
            locked=fields.get("locked", existing.locked),
            tolerance=existing.tolerance
            if tolerance is None
            else (tolerance_pair(_strip(tolerance)) if tolerance else None),
            uncertainty=_text(fields, "uncertainty", existing.uncertainty),
            min=_text(fields, "min", existing.min),
            max=_text(fields, "max", existing.max),
            meta=fields.get("meta", existing.meta),
        )
    except CosmovarsError:
        return False  # not a valid definition: let set() report it
    return candidate == existing


def _text(fields: Mapping[str, Any], key: str, current: str | None) -> str | None:
    """New value of an optional text field: absent keeps it, ``""`` clears it."""
    if key not in fields or fields[key] is None:
        return current
    return fields[key].strip() or None


def _strip(spec: str | tuple[str, str]) -> str | tuple[str, str]:
    return spec.strip() if isinstance(spec, str) else (spec[0].strip(), spec[1].strip())


def own_tables(store: Store) -> list[str]:
    """The tables a ``definitions`` export takes by default: those of the store, not
    those of its mounts, which their source defines (ADR-0015)."""
    mounts = store.mounts()
    return [table for table in store.tables() if table.split(".", 1)[0] not in mounts]
