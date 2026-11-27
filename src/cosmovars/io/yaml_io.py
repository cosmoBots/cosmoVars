"""YAML import/export (optional extra ``yaml``).

The document has the shape of the JSON format (:mod:`cosmovars.io.json_io`)::

    mode: definitions
    tables:
      geom:
        description: ''
        parameters:
          alto:
            expression: ancho * 2
            unit: mm
          nombre:
            expression: '"panel"'
            type: str

Reading uses a safe loader with the YAML 1.2 core rules: only ``true``/``false`` are
booleans and only decimal numbers are numbers, so ``no``, ``010``, ``1:30`` or
``2026-11-22`` stay text. A number where text is expected becomes text, as in a
spreadsheet (``expression: 150`` is ``"150"``); ``true``, ``false`` or an empty value
there is an error asking for quotes. Duplicate keys are an error, as in JSON.

Quotes are YAML syntax: ``expression: "panel"`` is the reference ``panel``; the text
literal is written ``'"panel"'``, as the export does.
"""
# Design: ADR-0009, ADR-0014.

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from cosmovars._features import require
from cosmovars.errors import ModelError
from cosmovars.io.apply import apply_definitions
from cosmovars.io.json_io import definitions_from, document
from cosmovars.io.registry import Mode
from cosmovars.io.sheets import cell_text

if TYPE_CHECKING:
    from cosmovars.store import Store

#: Fields of a parameter that hold text, and the text fields of its tolerance.
_TEXT_FIELDS = ("expression", "unit", "type", "description", "uncertainty", "min", "max")
_TOLERANCE_FIELDS = ("upper", "lower")

# YAML 1.2 core schema; ints before floats, since the float pattern matches ints too.
_NULL = re.compile(r"^(?:~|null|Null|NULL|)$")
_BOOL = re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$")
_INT = re.compile(r"^[-+]?[0-9]+$")
_FLOAT = re.compile(
    r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
    r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$"
)
_DIGITS = list("-+0123456789")


def export(
    store: Store, path: Path, *, mode: Mode = "definitions", tables: list[str] | None = None
) -> None:
    """Write ``store`` (or some tables) to ``path``; see :func:`~cosmovars.io.json_io.document`.

    Keys are sorted, nested in block style; texts on several lines use ``|``.
    """
    yaml = require("yaml", extra="yaml", feature="YAML import/export")
    text = yaml.dump(
        document(store, mode=mode, tables=tables),
        Dumper=_dumper(yaml),
        sort_keys=True,
        default_flow_style=False,
        allow_unicode=True,
        width=1_000_000,  # never fold long texts
    )
    path.write_text(text, encoding="utf-8", newline="\n")


def import_(store: Store, path: Path, *, message: str = "") -> None:
    """Read a ``definitions`` file into ``store`` as one revision, like the JSON format.

    Raises :class:`~cosmovars.errors.ModelError` naming the first bad entry; nothing is
    written then.
    """
    tables, definitions = definitions_from(_normalized(read(path), path.name), path.name)
    apply_definitions(store, definitions, message, tables)


def read(path: Path) -> Any:
    """Parse ``path`` with the YAML 1.2 core rules; a UTF-8 BOM is accepted."""
    yaml = require("yaml", extra="yaml", feature="YAML import/export")
    where = path.name
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ModelError(f"{where}: not UTF-8 text ({exc.reason})") from None
    try:
        return yaml.load(text, Loader=_loader(yaml))
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark or exc.context_mark
        at = f"{where}:{mark.line + 1}:{mark.column + 1}" if mark else where
        raise ModelError(f"{at}: {exc.problem or exc.context}") from None
    except (yaml.YAMLError, ValueError) as exc:
        raise ModelError(f"{where}: {exc}") from None


# --- typing of hand-written files -------------------------------------------------------
def _normalized(top: Any, where: str) -> Any:
    """``top`` with numbers in text fields turned into text; other mistakes rejected."""
    if not isinstance(top, dict):
        raise ModelError(f"{where}: must be a mapping")
    tables = top.get("tables")
    if not isinstance(tables, dict):
        return top  # definitions_from reports it
    for table, data in tables.items():
        at = f"{where}: table {_key(table, where)!r}"
        parameters = data.get("parameters") if isinstance(data, dict) else None
        if not isinstance(parameters, dict):
            continue
        for name, param in parameters.items():
            param_at = f"{at}: parameter {_key(name, at)!r}"
            if not isinstance(param, dict):
                continue
            _texts(param, _TEXT_FIELDS, param_at)
            if isinstance(param.get("tolerance"), dict):
                _texts(param["tolerance"], _TOLERANCE_FIELDS, f"{param_at}: tolerance")
            if isinstance(param.get("tags"), list):
                param["tags"] = [_text(tag, f"{param_at}: tags") for tag in param["tags"]]
    return top


def _key(key: Any, where: str) -> str:
    if not isinstance(key, str):
        raise ModelError(f"{where}: name {key!r} must be text")
    return key


def _texts(obj: dict[str, Any], fields: tuple[str, ...], where: str) -> None:
    for field in fields:
        if field in obj:
            obj[field] = _text(obj[field], f"{where}: {field}")


def _text(value: Any, where: str) -> Any:
    if isinstance(value, bool) or value is None:
        shown = "an empty value" if value is None else cell_text(value)
        raise ModelError(f"{where}: {shown} is not text; write it in quotes")
    if isinstance(value, int | float):
        return cell_text(float(value) if isinstance(value, int) else value)
    return value  # text, or something definitions_from rejects with its message


# --- loader and dumper ------------------------------------------------------------------
@functools.cache
def _loader(yaml: Any) -> Any:
    """``SafeLoader`` with the YAML 1.2 core resolvers and no duplicate keys."""

    class Loader(yaml.SafeLoader):  # type: ignore[misc]
        yaml_implicit_resolvers: ClassVar[dict[str, Any]] = {}

        def construct_mapping(self, node: Any, deep: bool = False) -> Any:
            seen: set[Any] = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                try:
                    duplicate = key in seen
                    seen.add(key)
                except TypeError:
                    continue  # unhashable: the base class reports it
                if duplicate:
                    raise yaml.constructor.ConstructorError(
                        None, None, f"duplicate key {key!r}", key_node.start_mark
                    )
            return super().construct_mapping(node, deep)

    tag = "tag:yaml.org,2002:"
    Loader.add_implicit_resolver(tag + "null", _NULL, ["~", "n", "N", ""])
    Loader.add_implicit_resolver(tag + "bool", _BOOL, list("tTfF"))
    Loader.add_implicit_resolver(tag + "int", _INT, _DIGITS)
    Loader.add_implicit_resolver(tag + "float", _FLOAT, [*_DIGITS, "."])
    Loader.add_constructor(tag + "int", lambda loader, node: int(loader.construct_scalar(node)))
    return Loader


@functools.cache
def _dumper(yaml: Any) -> Any:
    """``SafeDumper`` that quotes any text YAML 1.1 or 1.2 would read as something else."""

    class Dumper(yaml.SafeDumper):  # type: ignore[misc]
        def ignore_aliases(self, data: Any) -> bool:
            return True  # never &id001 anchors, even for repeated objects

    tag = "tag:yaml.org,2002:"
    Dumper.add_implicit_resolver(tag + "int", _INT, _DIGITS)
    Dumper.add_implicit_resolver(tag + "float", _FLOAT, [*_DIGITS, "."])

    def text(dumper: Any, value: str) -> Any:
        style = "|" if "\n" in value else None
        return dumper.represent_scalar(tag + "str", value, style=style)

    Dumper.add_representer(str, text)
    return Dumper
