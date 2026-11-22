"""Apply imported definitions onto the head of a store (ADR-0009).

Shared by the formats without a manifest (CSV, JSON): each one reads its file into
:class:`Definition` rows and :func:`apply_definitions` writes them as one revision.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from cosmovars.errors import CosmovarsError, ModelError
from cosmovars.model import Parameter, tolerance_pair

if TYPE_CHECKING:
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
    tables: Mapping[str, str] | None = None,
) -> None:
    """Write ``definitions`` into ``store`` as a single revision, or nothing at all.

    Missing tables are created, also those of ``tables`` (qualified name -> description)
    that have no definitions, and existing ones take the description given. Parameters of the store
    that the file does not mention are kept. A row equal to the current definition is
    skipped, so importing an unchanged export of a locked parameter is not an error. Raises
    :class:`~cosmovars.errors.ModelError` with the location of the first bad row.
    """
    seen: set[tuple[str, str]] = set()
    for row in definitions:
        if (row.table, row.name) in seen:
            raise ModelError(f"{row.where}: duplicate parameter {row.table}.{row.name}")
        seen.add((row.table, row.name))
    with store.transaction(message):
        known = set(store.tables())
        for table, description in (tables or {}).items():
            try:
                if table not in known:
                    store.create_table(table, description=description)
                    known.add(table)
                elif store.table_description(table) != description:
                    store.set_table_description(table, description)
            except CosmovarsError as exc:
                raise ModelError(f"table {table!r}: {exc}") from exc
        for row in definitions:
            ref = f"{row.table}.{row.name}"
            try:
                if row.table not in known:
                    store.create_table(row.table)
                    known.add(row.table)
                existing = _parameter(store, ref)
                if existing is not None and _unchanged(existing, row):
                    continue
                store.set(ref, row.expression, **row.fields)
            except CosmovarsError as exc:
                raise ModelError(f"{row.where}: {ref}: {exc}") from exc


def _parameter(store: Store, ref: str) -> Parameter | None:
    try:
        return store.parameter(ref)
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
