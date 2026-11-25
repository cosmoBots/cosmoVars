"""JSON import/export: canonical, diff-friendly (ADR-0009).

One file holds any number of tables, keyed by qualified name. In ``definitions`` mode
each table has the shape of a table file of the ``jsonfile`` backend::

    {"mode": "definitions",
     "tables": {"geom": {"description": "", "parameters": {"width": {...}}}}}

In ``values`` mode each parameter maps to its resolved value::

    {"mode": "values",
     "tables": {"geom": {"width": {"value": 120, "unit": "mm", "status": "ok"}}}}
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars.backends.jsonfile import dumps, loads, parameter_from_json, parameter_to_json
from cosmovars.errors import ModelError, UnknownFieldWarning
from cosmovars.io.apply import Definition, apply_definitions, own_tables
from cosmovars.io.csv_io import selected, table_of
from cosmovars.io.registry import Mode

if TYPE_CHECKING:
    from cosmovars.model import Parameter, ResolvedValue
    from cosmovars.store import Store

_TOP_FIELDS = {"mode", "tables"}
_TABLE_FIELDS = {"description", "parameters"}


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write the parameters of ``store`` (or of ``tables``) to ``path`` in canonical form.

    See :func:`document`.
    """
    text = dumps(document(store, mode=mode, tables=tables))
    path.write_text(text, encoding="utf-8", newline="\n")


def document(
    store: Store, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> dict[str, Any]:
    """The exported content as plain data: ``{"mode": …, "tables": {…}}``.

    In ``definitions`` mode the tables without parameters are included too, and those
    of mounts are left out unless ``tables`` names them (ADR-0015). Raises
    :class:`~cosmovars.errors.ModelError` for a table that does not exist.
    """
    if mode == "definitions" and tables is None:
        tables = own_tables(store)
    by_ref = store.snapshot().by_ref()
    refs = sorted(selected(store, by_ref, tables))
    content: dict[str, dict[str, Any]] = {}
    if mode == "definitions":
        for table in store.tables() if tables is None else tables:
            content[table] = {"description": store.table_description(table), "parameters": {}}
        for ref in refs:
            param = store.parameter(str(ref))
            content[table_of(ref)]["parameters"][ref.name] = parameter_to_json(param)
    else:
        for ref in refs:
            content.setdefault(table_of(ref), {})[ref.name] = _value_to_json(by_ref[ref])
    return {"mode": mode, "tables": content}


def import_(store: Store, path: Path, *, message: str = "") -> None:
    """Read a ``definitions`` file into ``store`` as one revision (ADR-0009).

    A parameter is replaced as a whole: a field it does not have takes its default, as
    in the files of the ``jsonfile`` backend; so is the description of a table. Parameters
    not in the file are kept. Raises
    :class:`~cosmovars.errors.ModelError` naming the first bad entry; nothing is written
    then.
    """
    tables, definitions = read_definitions(path)
    apply_definitions(store, definitions, message, tables)


def read_definitions(path: Path) -> tuple[dict[str, str], list[Definition]]:
    """Table descriptions and parameters of a ``definitions`` file, not applied."""
    where = path.name
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ModelError(f"{where}: not UTF-8 text ({exc.reason})") from None
    return definitions_from(loads(text, where), where)


def definitions_from(data: Any, where: str) -> tuple[dict[str, str], list[Definition]]:
    """Table descriptions and parameters of a parsed ``definitions`` document."""
    top = _object(data, where)
    _warn_unknown(top, _TOP_FIELDS, where)
    mode = top.get("mode", "definitions")
    if mode == "values":
        raise ModelError(f"{where}: a values export cannot be imported; use mode 'definitions'")
    if mode != "definitions":
        raise ModelError(f"{where}: mode must be 'definitions'")
    descriptions: dict[str, str] = {}
    definitions: list[Definition] = []
    for table, data in _object(top.get("tables", {}), f"{where}: tables").items():
        at = f"{where}: table {table!r}"
        obj = _object(data, at)
        _warn_unknown(obj, _TABLE_FIELDS, at)
        description = obj.get("description", "")
        if not isinstance(description, str):
            raise ModelError(f"{at}: description must be text")
        descriptions[table] = description
        for name, value in _object(obj.get("parameters", {}), f"{at}: parameters").items():
            param_at = f"{at}: parameter {name!r}"
            param = parameter_from_json(name, value, param_at)
            definitions.append(Definition(table, name, param.expression, _fields(param), param_at))
    return descriptions, definitions


def _fields(param: Parameter) -> dict[str, Any]:
    """Every field of ``param`` as :meth:`Store.set` arguments: absent means default."""
    return {
        "type": param.type,
        "unit": param.unit or "",
        "description": param.description,
        "tags": param.tags,
        "locked": param.locked,
        "tolerance": param.tolerance or "",
        "uncertainty": param.uncertainty or "",
        "min": param.min or "",
        "max": param.max or "",
        "meta": param.meta,
    }


def _value_to_json(entry: ResolvedValue) -> dict[str, Any]:
    """``value`` (``null`` in error), ``unit`` and ``status``; the rest only if present."""
    data: dict[str, Any] = {
        "value": None if entry.error is not None else entry.value,
        "unit": entry.unit,
        "status": entry.status.value,
    }
    if entry.tolerance is not None:
        data["tolerance"] = {"upper": entry.tolerance[0], "lower": entry.tolerance[1]}
    for name in ("uncertainty", "min", "max"):
        value = getattr(entry, name)
        if value is not None:
            data[name] = value
    if entry.notices:
        data["notices"] = [notice.code.value for notice in entry.notices]
    if entry.error is not None:
        data["error"] = {"code": entry.error.code.value, "message": entry.error.message}
    return data


def _object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModelError(f"{where}: must be a JSON object")
    return value


def _warn_unknown(obj: dict[str, Any], known: set[str], where: str) -> None:
    unknown = sorted(set(obj) - known)
    if unknown:
        warnings.warn(
            f"{where}: unknown field(s) {', '.join(unknown)} ignored",
            UnknownFieldWarning,
            stacklevel=4,
        )
