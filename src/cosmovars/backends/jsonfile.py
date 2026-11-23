"""Canonical file backend: one directory per store, one JSON file per table (ADR-0009).

```text
proyA.cvstore/
├── store.json            header (ADR-0016), head counter and default units
├── tables/<table>.json   and tables/<ns1>/<ns2>/<table>.json in a namespace
├── mounts/<name>.json    pinned reference + copied definitions + overrides (M4)
├── variants/<name>.json  variant overlay (M4)
└── tags/<name>.json      revision + frozen values + semantics (M4)
```

No internal history: users version these files with git. The head is an integer counter
kept in ``store.json``, like in the other backends. A fingerprint of the files is taken
on load; a write takes a lock file and raises :class:`~cosmovars.errors.HeadMovedError`
if the head or the fingerprint changed (manual edit, ``git pull``), then replaces each
file it touches through a temporary file and an atomic rename, ``store.json`` last.

Files are written in a canonical form (sorted keys, two-space indentation, one field per
line, final newline, fields with their default value left out), so diffs stay small.
Any other layout of the same content reads the same: hand edits only need valid JSON.
"""

from __future__ import annotations

import os
import warnings
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from cosmovars._names import MAX_NAMESPACE_DEPTH, RESERVED_NAMES
from cosmovars._planned import planned
from cosmovars._version import __version__
from cosmovars.backends.base import Change, Entity, Revision, StoreState, TableKey, Tag
from cosmovars.errors import FormatVersionError, HeadMovedError, ModelError, UnknownFieldWarning
from cosmovars.model import IDENTIFIER, Parameter, ParamType, Ref, Table, qualified_table
from cosmovars.semantics import FORMAT_VERSION, Semantics, StoreHeader

HEADER_FILE = "store.json"
TABLES_DIR = "tables"
LOCK_FILE = ".lock"

_HEADER_FIELDS = {"format_version", "semantics", "store_id", "written_by", "head", "default_units"}
_SEMANTICS_FIELDS = {"engine", "constants", "units"}
_TABLE_FIELDS = {"description", "parameters"}
_PARAMETER_FIELDS = {
    "expression",
    "type",
    "unit",
    "description",
    "tags",
    "locked",
    "tolerance",
    "uncertainty",
    "min",
    "max",
    "meta",
}
_TOLERANCE_FIELDS = {"upper", "lower"}


class JsonFileBackend:
    """Directory-based JSON backend.

    Opening a path that does not exist creates the store (``store.json`` with an empty
    head); its parent directory must exist. A directory without ``store.json`` is refused.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._state: StoreState | None = None  # what this backend last loaded or wrote
        self._fingerprint: str | None = None

    # --- reading ----------------------------------------------------------------------
    def load(self) -> StoreState:
        """Read the store, creating it if the path does not exist."""
        if not self.path.exists():
            self._create()
        state = self._read()
        self._state, self._fingerprint = state, self._files_fingerprint()
        return state

    def revisions(self, since: int | None = None) -> Sequence[Revision]:
        return ()  # history lives in the user's git repository

    def read(self, revision: int) -> StoreState:
        """Only the head: any other revision raises :class:`~cosmovars.errors.ModelError`."""
        state = self._read()
        if revision != state.head:
            raise ModelError(
                f"revision {revision} is not available: a jsonfile store keeps only its "
                f"head (r{state.head}); use git for older versions"
            )
        return state

    def changed_on_disk(self) -> bool:
        """Whether the files differ from what this backend last loaded or wrote (another
        writer, a manual edit, ``git pull``). A reader reopens the store when it is true."""
        if self._fingerprint is None:
            return True
        try:
            return self._files_fingerprint() != self._fingerprint
        except OSError:  # files removed or being replaced
            return True

    def _create(self) -> None:
        try:
            self.path.mkdir()
        except FileNotFoundError:
            raise ModelError(
                f"cannot create the store {self.path}: its parent does not exist"
            ) from None
        _write_json(self.path / HEADER_FILE, header_to_json(StoreHeader(), None, ()))

    def _read(self) -> StoreState:
        header_path = self.path / HEADER_FILE
        if not header_path.is_file():
            raise ModelError(f"{self.path} is not a cosmovars store: it has no {HEADER_FILE}")
        header, head, default_units = header_from_json(_read_json(header_path, self.path))
        tables: dict[TableKey, Table] = {}
        tables_dir = self.path / TABLES_DIR
        if tables_dir.is_dir():
            for file in sorted(tables_dir.rglob("*")):
                if file.is_dir():
                    continue
                key = self._table_key(file)
                tables[key] = _table_from_json(key, _read_json(file, self.path), self._rel(file))
        return StoreState(header=header, head=head, tables=tables, default_units=default_units)

    def _table_key(self, file: Path) -> TableKey:
        parts = file.relative_to(self.path / TABLES_DIR).parts
        names = [*parts[:-1], file.stem]
        if (
            file.suffix != ".json"
            or len(names) > MAX_NAMESPACE_DEPTH + 1
            or not all(map(_valid_name, names))
        ):
            raise ModelError(
                f"{self._rel(file)}: unexpected file; tables are tables/<table>.json "
                "or tables/<namespace>/.../<table>.json"
            )
        return (tuple(names[:-1]), names[-1])

    def _rel(self, file: Path) -> str:
        return file.relative_to(self.path).as_posix()

    def _files_fingerprint(self) -> str:
        """Hash of every stored file (name and bytes), to notice edits made by others."""
        import hashlib  # lazily, like json: not with ``import cosmovars``

        digest = hashlib.sha256()
        files = [self.path / HEADER_FILE]
        tables_dir = self.path / TABLES_DIR
        if tables_dir.is_dir():
            files += sorted(f for f in tables_dir.rglob("*") if f.is_file())
        for file in files:
            digest.update(self._rel(file).encode() + b"\0")
            digest.update(file.read_bytes() + b"\0")
        return digest.hexdigest()

    # --- writing ----------------------------------------------------------------------
    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Compare-and-swap, then rewrite the files the revision touches."""
        if self._state is None:
            self.load()
        assert self._state is not None
        with _Lock(self.path / LOCK_FILE, expected_head):
            current = header_from_json(_read_json(self.path / HEADER_FILE, self.path))[1]
            if current != expected_head:
                raise HeadMovedError(expected_head, current)
            if self._files_fingerprint() != self._fingerprint:
                error = HeadMovedError(expected_head, current)
                error.add_note(
                    "the store files changed on disk since they were loaded "
                    "(manual edit, git pull): open the store again"
                )
                raise error
            state, touched = _apply(self._state, revision.changes)
            header = StoreHeader(
                format_version=state.header.format_version,
                semantics=state.header.semantics,
                store_id=state.header.store_id,
                written_by=f"cosmovars {__version__}",
            )
            state = StoreState(header, revision.id, state.tables, state.default_units)
            # Serialise everything before writing anything: a value JSON cannot hold
            # fails here and leaves the files as they were.
            texts = {key: dumps(_table_to_json(state.tables[key])) for key in touched
                     if key in state.tables}  # fmt: skip
            header_text = dumps(header_to_json(header, revision.id, state.default_units))
            for key in sorted(touched):
                file = self._table_file(key)
                if key in texts:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    _replace(file, texts[key])
                else:
                    file.unlink(missing_ok=True)
                    self._remove_empty_folders(file.parent)
            _replace(self.path / HEADER_FILE, header_text)
            self._state, self._fingerprint = state, self._files_fingerprint()

    def _table_file(self, key: TableKey) -> Path:
        path, name = key
        return self.path.joinpath(TABLES_DIR, *path, f"{name}.json")

    def _remove_empty_folders(self, folder: Path) -> None:
        """Remove the namespace folders left empty, from ``folder`` up to ``tables/``."""
        top = self.path / TABLES_DIR
        while folder != top and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent

    # --- tags (M4) --------------------------------------------------------------------
    def save_tag(self, tag: Tag) -> None:
        planned("M4", "JsonFileBackend.save_tag")

    def tags(self) -> Mapping[str, Tag]:
        planned("M4", "JsonFileBackend.tags")


# --- applying a revision --------------------------------------------------------------
def _apply(state: StoreState, changes: Sequence[Change]) -> tuple[StoreState, set[TableKey]]:
    """The state after ``changes`` and the tables whose file must be rewritten."""
    tables = {key: dict(table.parameters) for key, table in state.tables.items()}
    descriptions = {key: table.description for key, table in state.tables.items()}
    default_units = state.default_units
    touched: set[TableKey] = set()
    for change in changes:
        if change.entity is Entity.PARAMETER:
            ref = change.key
            assert isinstance(ref, Ref)
            key = ref.table_key
            if change.after is None:
                tables[key].pop(ref.name, None)
            else:
                tables[key][ref.name] = change.after
            touched.add(key)
        elif change.entity is Entity.TABLE:
            key = change.key  # type: ignore[assignment]
            if change.after is None:
                tables.pop(key, None)
                descriptions.pop(key, None)
            else:
                if change.before is None:
                    _check_case_collision(key, descriptions)
                tables.setdefault(key, {})
                descriptions[key] = change.after
            touched.add(key)
        elif change.entity is Entity.SETTING and change.key == "default_units":
            default_units = tuple(change.after)
        else:
            raise ModelError(f"the jsonfile backend cannot store {change.entity} {change.key!r}")
    new_tables = {
        key: Table(key[1], key[0], descriptions[key], params) for key, params in tables.items()
    }
    return StoreState(state.header, state.head, new_tables, default_units), touched


def _check_case_collision(key: TableKey, existing: Mapping[TableKey, str]) -> None:
    """Two files or folders whose names differ only in case are one on Windows and macOS."""
    mine = _entries(key)
    for other in existing:
        for entry in _entries(other):
            for own in mine:
                if entry != own and _fold(entry) == _fold(own):
                    raise ModelError(
                        f"table {qualified_table(key)!r} differs from "
                        f"{qualified_table(other)!r} only in case: "
                        "a jsonfile store cannot hold both"
                    )


def _entries(key: TableKey) -> list[tuple[str, ...]]:
    """The namespace folders and the file of a table, as paths below ``tables/``."""
    path, name = key
    return [path[: depth + 1] for depth in range(len(path))] + [(*path, f"{name}.json")]


def _fold(entry: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(part.casefold() for part in entry)


def _valid_name(name: str) -> bool:
    return IDENTIFIER.fullmatch(name) is not None and name not in RESERVED_NAMES


# --- JSON <-> model -------------------------------------------------------------------
def header_to_json(
    header: StoreHeader, head: int | None, default_units: Sequence[str]
) -> dict[str, Any]:
    """The header fields of ``store.json`` (also the ``meta`` table of SQLite stores)."""
    data: dict[str, Any] = {
        "format_version": header.format_version,
        "semantics": {
            "engine": header.semantics.engine,
            "constants": header.semantics.constants,
            "units": header.semantics.units,
        },
        "store_id": header.store_id,
        "written_by": header.written_by,
        "head": head,
    }
    if default_units:
        data["default_units"] = list(default_units)
    return data


def header_from_json(
    data: Any, where: str = HEADER_FILE
) -> tuple[StoreHeader, int | None, tuple[str, ...]]:
    """Header, head and default units, checking the format version; errors name ``where``."""
    obj = _object(data, where)
    version = obj.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise FormatVersionError(f"{where}: missing or invalid format_version")
    if version != FORMAT_VERSION:
        newer = version > FORMAT_VERSION
        raise FormatVersionError(
            f"{where}: format_version {version} is "
            + ("newer than this cosmovars supports" if newer else "old; migrate it first")
            + f" (supported: {FORMAT_VERSION})"
        )
    _warn_unknown(obj, _HEADER_FIELDS, where)
    sem = _object(obj.get("semantics"), f"{where}: semantics")
    _warn_unknown(sem, _SEMANTICS_FIELDS, f"{where}: semantics")
    semantics = Semantics(
        engine=_typed(sem, "engine", int, f"{where}: semantics"),
        constants=_typed(sem, "constants", str, f"{where}: semantics"),
        units=_typed(sem, "units", str, f"{where}: semantics"),
    )
    header = StoreHeader(
        format_version=version,
        semantics=semantics,
        store_id=_typed(obj, "store_id", str, where),
        written_by=_typed(obj, "written_by", str, where),
    )
    head = obj.get("head")
    if head is not None and (not isinstance(head, int) or isinstance(head, bool) or head < 1):
        raise ModelError(f"{where}: head must be a positive integer or null")
    default_units = _str_list(obj.get("default_units", []), f"{where}: default_units")
    return header, head, tuple(default_units)


def _table_to_json(table: Table) -> dict[str, Any]:
    return {
        "description": table.description,
        "parameters": {name: parameter_to_json(p) for name, p in table.parameters.items()},
    }


def _table_from_json(key: TableKey, data: Any, where: str) -> Table:
    obj = _object(data, where)
    _warn_unknown(obj, _TABLE_FIELDS, where)
    description = obj.get("description", "")
    if not isinstance(description, str):
        raise ModelError(f"{where}: description must be text")
    params = _object(obj.get("parameters", {}), f"{where}: parameters")
    parameters = {
        name: parameter_from_json(name, value, f"{where}: parameter {name!r}")
        for name, value in params.items()
    }
    return Table(key[1], key[0], description, parameters)


def parameter_to_json(param: Parameter) -> dict[str, Any]:
    """Only the fields that differ from their default, besides the expression."""
    data: dict[str, Any] = {"expression": param.expression}
    if param.type is not ParamType.FLOAT:
        data["type"] = param.type.value
    if param.unit is not None:
        data["unit"] = param.unit
    if param.description:
        data["description"] = param.description
    if param.tags:
        data["tags"] = sorted(param.tags)
    if param.locked:
        data["locked"] = True
    if param.tolerance is not None:
        data["tolerance"] = {"upper": param.tolerance[0], "lower": param.tolerance[1]}
    for name in ("uncertainty", "min", "max"):
        value = getattr(param, name)
        if value is not None:
            data[name] = value
    if param.meta:
        data["meta"] = dict(param.meta)
    return data


def parameter_from_json(name: str, data: Any, where: str) -> Parameter:
    """A parameter from its JSON object; absent fields take their default."""
    obj = _object(data, where)
    _warn_unknown(obj, _PARAMETER_FIELDS, where)
    if "expression" not in obj:
        raise ModelError(f"{where}: missing expression")
    type_name = _typed(obj, "type", str, where, ParamType.FLOAT.value)
    try:
        param_type = ParamType(type_name)
    except ValueError:
        allowed = ", ".join(t.value for t in ParamType)
        raise ModelError(f"{where}: unknown type {type_name!r} (use {allowed})") from None
    tolerance = None
    if "tolerance" in obj:
        tol = _object(obj["tolerance"], f"{where}: tolerance")
        _warn_unknown(tol, _TOLERANCE_FIELDS, f"{where}: tolerance")
        tolerance = (
            _typed(tol, "upper", str, f"{where}: tolerance"),
            _typed(tol, "lower", str, f"{where}: tolerance"),
        )
    try:
        return Parameter(
            name=name,
            expression=_typed(obj, "expression", str, where),
            type=param_type,
            unit=_typed(obj, "unit", str, where, None),
            description=_typed(obj, "description", str, where, ""),
            tags=frozenset(_str_list(obj.get("tags", []), f"{where}: tags")),
            locked=_typed(obj, "locked", bool, where, False),
            tolerance=tolerance,
            uncertainty=_typed(obj, "uncertainty", str, where, None),
            min=_typed(obj, "min", str, where, None),
            max=_typed(obj, "max", str, where, None),
            meta=_object(obj.get("meta", {}), f"{where}: meta"),
        )
    except ModelError as exc:
        raise ModelError(f"{where}: {exc}") from None


_MISSING: Any = object()


def _typed(
    obj: Mapping[str, Any], key: str, kind: type, where: str, default: Any = _MISSING
) -> Any:
    """``obj[key]`` checked to be of ``kind`` (``default`` if absent and one is given)."""
    if key not in obj:
        if default is _MISSING:
            raise ModelError(f"{where}: missing {key}")
        return default
    value = obj[key]
    # bool is an int in Python, not in JSON: keep them apart.
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ModelError(f"{where}: {key} must be {_KIND_NAMES[kind]}")
    return value


_KIND_NAMES = {str: "text", int: "an integer", bool: "true or false"}


def _object(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModelError(f"{where}: must be a JSON object")
    return value


def _str_list(value: Any, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ModelError(f"{where}: must be a list of text")
    return value


def _warn_unknown(obj: Mapping[str, Any], known: set[str], where: str) -> None:
    unknown = sorted(set(obj) - known)
    if unknown:
        warnings.warn(
            f"{where}: unknown field(s) {', '.join(unknown)} ignored; they are dropped "
            "when this file is next written",
            UnknownFieldWarning,
            stacklevel=2,
        )


# --- files ----------------------------------------------------------------------------
def _read_json(file: Path, root: Path) -> Any:
    where = file.relative_to(root).as_posix()
    try:
        text = file.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ModelError(f"{where}: not UTF-8 text ({exc.reason})") from None
    return loads(text, where)


def loads(text: str, where: str) -> Any:
    """Parse JSON text, rejecting duplicate keys; :class:`ModelError` names ``where``."""
    import json  # when a store is used, not with ``import cosmovars``

    try:
        return json.loads(text, object_pairs_hook=_no_duplicates)
    except json.JSONDecodeError as exc:
        raise ModelError(f"{where}:{exc.lineno}:{exc.colno}: {exc.msg}") from None
    except _DuplicateKeyError as exc:
        raise ModelError(f"{where}: duplicate key {exc.args[0]!r}") from None


class _DuplicateKeyError(Exception):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Plain ``json`` keeps the last of two equal keys silently: a pasted parameter."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError(key)
        result[key] = value
    return result


def dumps(data: Any) -> str:
    """Canonical form: sorted keys, two-space indentation, final newline."""
    import json

    try:
        return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    except TypeError as exc:
        raise ModelError(f"cannot store as JSON: {exc}") from None


def _write_json(file: Path, data: Any) -> None:
    _replace(file, dumps(data))


def _replace(file: Path, text: str) -> None:
    """Write through a temporary file and an atomic rename; bytes, so always LF."""
    tmp = file.with_name(f".{file.name}.tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, file)


class _Lock:
    """Exclusive lock file for the duration of a write (``O_CREAT | O_EXCL``)."""

    def __init__(self, path: Path, expected_head: int | None) -> None:
        self.path = path
        self.expected_head = expected_head

    def __enter__(self) -> None:
        try:
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            error = HeadMovedError(self.expected_head, "locked")
            error.add_note(
                f"another writer holds {self.path}; if no other process is writing "
                "(e.g. after a crash), delete that file"
            )
            raise error from None

    def __exit__(self, *exc: object) -> None:
        self.path.unlink(missing_ok=True)
