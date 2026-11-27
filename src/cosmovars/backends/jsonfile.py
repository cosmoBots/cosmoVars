"""Canonical file backend: one directory per store, one JSON file per table.

```text
proyA.cvstore/
├── .gitignore            written on creation: .local/ and .lock
├── .local/head           head counter of this working copy (not versioned)
├── store.json            header and default units
├── tables/<table>.json   and tables/<ns1>/<ns2>/<table>.json in a namespace
├── mounts/<name>.json    what it follows + copy of the source + overrides
├── variants/<name>.json  variant: track (head or a tag), head, overlay
└── tags/<name>.json      revision (+ variant and base) + frozen values + semantics
                          + definitions
```

No internal history: users version these files with git. The head is an integer counter
local to each working copy (``.local/head``): revision ids are local labels, and what is
shared is named by tags or by ``head``. A copy without the counter (a fresh clone) starts
at 1, or at ``None`` while the store has no tables, mounts or default units. Only the
head can be read by number; tags are read by name, and their revision is informative.
Variants and mounts follow ``head`` or a tag, never a revision id.

A fingerprint of the versioned files is taken on load; a write takes a lock file and
raises :class:`~cosmovars.errors.HeadMovedError` if the head or the fingerprint changed
(manual edit, ``git pull``), then replaces each file it touches through a temporary file
and an atomic rename, ``store.json`` only when it changes, and the counter last.

Files are written in a canonical form (sorted keys, two-space indentation, one field per
line, final newline, fields with their default value left out), so diffs stay small.
Any other layout of the same content reads the same: hand edits only need valid JSON.
"""
# Design: ADR-0009, ADR-0016.

from __future__ import annotations

import dataclasses
import os
import warnings
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from cosmovars._names import MAX_NAMESPACE_DEPTH, RESERVED_NAMES
from cosmovars._version import __version__
from cosmovars.backends.base import (
    Change,
    Entity,
    MountRef,
    MountState,
    Revision,
    StoreState,
    TableKey,
    Tag,
    VariantOverlay,
    VariantRecord,
    apply_changes,
    archived_error,
    overlay_state,
)
from cosmovars.errors import FormatVersionError, HeadMovedError, ModelError, UnknownFieldWarning
from cosmovars.model import (
    IDENTIFIER,
    TAG_NAME,
    ErrorCode,
    ErrorInfo,
    Notice,
    NoticeCode,
    Origin,
    Parameter,
    ParamType,
    Ref,
    ResolvedValue,
    Status,
    Table,
    qualified_table,
    split_table,
)
from cosmovars.semantics import FORMAT_VERSION, Semantics, StoreHeader

HEADER_FILE = "store.json"
TABLES_DIR = "tables"
TAGS_DIR = "tags"
MOUNTS_DIR = "mounts"
VARIANTS_DIR = "variants"
LOCK_FILE = ".lock"
LOCAL_DIR = ".local"
HEAD_FILE = "head"
GITIGNORE_FILE = ".gitignore"
_GITIGNORE = f"{LOCAL_DIR}/\n{LOCK_FILE}\n"

_HEADER_FIELDS = {"format_version", "semantics", "store_id", "written_by", "default_units"}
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
_TAG_FIELDS = {
    "revision",
    "created",
    "author",
    "message",
    "semantics",
    "package_version",
    "values",
    "definitions",
    "variant",
    "base",
}
_VARIANT_FIELDS = {"track", "created", "author", "message", "head", "overlay", "archived"}
_OVERLAY_FIELDS = {"parameters", "tables", "ancestors"}
_ANCESTOR_FIELDS = {"parameters", "tables"}
_STATE_FIELDS = {"tables", "default_units", "semantics", "mounts"}
_MOUNT_FIELDS = {"source", "store_id", "track", "revision", "tables", "overrides"}
_ORIGIN_FIELDS = {"mount", "at", "override"}
_VALUE_FIELDS = {
    "value",
    "unit",
    "status",
    "tolerance",
    "uncertainty",
    "min",
    "max",
    "notices",
    "error",
    "origin",
}
_NOTICE_FIELDS = {"code", "message"}
_ERROR_FIELDS = {"code", "message", "ref", "path", "field", "position"}


class JsonFileBackend:
    """Directory-based JSON backend.

    Opening a path that does not exist creates the store (``store.json`` and its
    ``.gitignore``); its parent directory must exist. A directory without ``store.json``
    is refused.
    """

    #: Revisions are not kept: only the head and tags (by name) can be read.
    keeps_history = False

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

    def revisions(self, since: int | None = None, until: int | None = None) -> Sequence[Revision]:
        """Not kept: the history of a jsonfile store lives in git (ModelError)."""
        raise ModelError(
            f"{self.path.name} keeps no history: a jsonfile store has only its head; "
            "use git for older versions"
        )

    def read(self, revision: int) -> StoreState:
        """The head; any other revision raises :class:`~cosmovars.errors.ModelError`
        (tags are read by name, with :meth:`read_tag`)."""
        state = self._read()
        if revision == state.head:
            return state
        raise ModelError(
            f"revision {revision} is not available: a jsonfile store keeps only its "
            f"head (r{state.head}); read tags by name, and use git for older versions"
        )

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
        _write_json(self.path / HEADER_FILE, header_to_json(StoreHeader(), ()))
        _replace(self.path / GITIGNORE_FILE, _GITIGNORE)

    def _read(self) -> StoreState:
        header_path = self.path / HEADER_FILE
        if not header_path.is_file():
            raise ModelError(f"{self.path} is not a cosmovars store: it has no {HEADER_FILE}")
        header, default_units = header_from_json(_read_json(header_path, self.path))
        tables: dict[TableKey, Table] = {}
        tables_dir = self.path / TABLES_DIR
        if tables_dir.is_dir():
            for file in sorted(tables_dir.rglob("*")):
                if file.is_dir():
                    continue
                key = self._table_key(file)
                tables[key] = table_from_json(key, _read_json(file, self.path), self._rel(file))
        mounts: dict[str, MountState] = {}
        for file in self._mount_files():
            name = file.stem
            if file.suffix != ".json" or not _valid_name(name):
                raise ModelError(
                    f"{self._rel(file)}: unexpected file; mounts are mounts/<name>.json"
                )
            if any(key[0][:1] == (name,) or key == ((), name) for key in tables):
                raise ModelError(f"{self._rel(file)}: {name!r} is also a table or a namespace")
            mount, copy = mount_from_json(name, _read_json(file, self.path), self._rel(file))
            mounts[name] = mount
            tables.update(copy)
        head = self._head(bool(tables or mounts or default_units))
        return StoreState(header, head, tables, default_units, mounts)

    def _head(self, has_content: bool) -> int | None:
        """The counter of this working copy; without one (a fresh clone), 1 if the store
        has content and ``None`` if it has none."""
        try:
            text = (self.path / LOCAL_DIR / HEAD_FILE).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            return 1 if has_content else None
        if not text.isdecimal() or int(text) < 1:
            raise ModelError(f"{LOCAL_DIR}/{HEAD_FILE}: must hold a positive integer")
        return int(text)

    def _has_content(self) -> bool:
        """Whether the versioned files hold tables, mounts or default units."""
        tables_dir = self.path / TABLES_DIR
        if tables_dir.is_dir() and any(f.is_file() for f in tables_dir.rglob("*")):
            return True
        if self._mount_files():
            return True
        return bool(header_from_json(_read_json(self.path / HEADER_FILE, self.path))[1])

    def _mount_files(self) -> list[Path]:
        folder = self.path / MOUNTS_DIR
        return sorted(f for f in folder.iterdir() if f.is_file()) if folder.is_dir() else []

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
        files += self._mount_files()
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
            current = self._head(self._has_content())
            if current != expected_head:
                raise HeadMovedError(expected_head, current)
            if self._files_fingerprint() != self._fingerprint:
                error = HeadMovedError(expected_head, current)
                error.add_note(
                    "the store files changed on disk since they were loaded "
                    "(manual edit, git pull): open the store again"
                )
                raise error
            old_mounts = self._state.mounts
            state, touched = _apply(self._state, revision.changes)
            header = StoreHeader(
                format_version=state.header.format_version,
                semantics=state.header.semantics,
                store_id=state.header.store_id,
                written_by=f"cosmovars {__version__}",
            )
            state = dataclasses.replace(state, header=header, head=revision.id)
            # A mount is one file: its reference, its copy and the host's overrides.
            names = {*old_mounts, *state.mounts}
            mounts = {key[0][0] for key in touched if key[0][:1] and key[0][0] in names}
            for change in revision.changes:
                if change.entity is Entity.MOUNT:
                    mounts.add(str(change.key))
                elif change.entity is Entity.OVERRIDE and isinstance(change.key, Ref):
                    mounts.add(change.key.path[0])
            touched = {key for key in touched if not (key[0][:1] and key[0][0] in names)}
            # Serialise everything before writing anything: a value JSON cannot hold
            # fails here and leaves the files as they were.
            texts = {key: dumps(table_to_json(state.tables[key])) for key in touched
                     if key in state.tables}  # fmt: skip
            mount_texts = {name: dumps(mount_to_json(name, state)) for name in mounts
                           if name in state.mounts}  # fmt: skip
            header_text = dumps(header_to_json(header, state.default_units))
            for key in sorted(touched):
                file = self._table_file(key)
                if key in texts:
                    file.parent.mkdir(parents=True, exist_ok=True)
                    _replace(file, texts[key])
                else:
                    file.unlink(missing_ok=True)
                    self._remove_empty_folders(file.parent)
            for name in sorted(mounts):
                file = self.path / MOUNTS_DIR / f"{name}.json"
                if name in mount_texts:
                    file.parent.mkdir(exist_ok=True)
                    _replace(file, mount_texts[name])
                else:
                    file.unlink(missing_ok=True)
            header_file = self.path / HEADER_FILE
            if header_file.read_text(encoding="utf-8") != header_text:
                _replace(header_file, header_text)
            (self.path / LOCAL_DIR).mkdir(exist_ok=True)
            _replace(self.path / LOCAL_DIR / HEAD_FILE, f"{revision.id}\n")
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

    # --- tags -------------------------------------------------------------------------
    def save_tag(self, tag: Tag) -> None:
        """Write ``tags/<name>.json`` with the frozen values and the definitions of its
        revision, which must be the head on disk. A tag of a variant keeps the definitions
        the variant shows: its overlay, which must still be at the tagged revision, over
        its base (the head on disk, or the tag it is pinned to). The file is created
        exclusively: an existing tag, ignoring case, raises ModelError."""
        data = tag_to_json(tag)
        data["definitions"] = state_to_json(self._tagged_state(tag))
        text = dumps(data)
        folder = self.path / TAGS_DIR
        folder.mkdir(exist_ok=True)
        for file in self._tag_files():
            if file.stem.casefold() == tag.name.casefold():
                raise ModelError(f"tag {file.stem!r} exists")
        try:
            with open(folder / f"{tag.name}.json", "x", encoding="utf-8", newline="\n") as out:
                out.write(text)
        except FileExistsError:  # created meanwhile, or the same name in another case
            raise ModelError(f"tag {tag.name!r} exists") from None

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name, read from ``tags/``."""
        found = {}
        for file in self._tag_files():
            if not TAG_NAME.fullmatch(file.stem):
                raise ModelError(f"{self._rel(file)}: unexpected file; tags are tags/<name>.json")
            data = _read_json(file, self.path)
            found[file.stem] = tag_from_json(file.stem, data, self._rel(file))
        return found

    def _tagged_state(self, tag: Tag) -> StoreState:
        """The definitions a new tag keeps."""
        if tag.variant is None:
            return self.read(tag.revision)
        variant = self.variants().get(tag.variant)
        if variant is None:
            raise ModelError(f"no variant {tag.variant!r}")
        if variant.head != tag.revision:
            raise HeadMovedError(tag.revision, variant.head)
        if tag.base is None:
            base = StoreState(self._read().header, None, {})
        elif variant.track == "head":
            base = self.read(tag.base)
        else:
            base = self.read_tag(str(variant.track))
        return overlay_state(base, variant.overlay)

    def read_tag(self, name: str) -> StoreState:
        """Definitions of the tag ``name``, from ``tags/<name>.json``."""
        file = self.path / TAGS_DIR / f"{name}.json"
        if file not in self._tag_files():
            raise ModelError(f"no tag {name!r}")
        data = _object(_read_json(file, self.path), self._rel(file))
        tag = tag_from_json(name, data, self._rel(file))
        head = tag.revision if tag.variant is None else tag.base
        header = self._read().header
        return state_from_json(header, head, data.get("definitions"), self._rel(file))

    def _tag_files(self) -> list[Path]:
        folder = self.path / TAGS_DIR
        return sorted(folder.glob("*.json")) if folder.is_dir() else []

    # --- variants ---------------------------------------------------------------------
    def create_variant(self, variant: VariantRecord, revision: Revision | None = None) -> None:
        """Write ``variants/<name>.json``, created exclusively; its overlay already holds
        ``revision``, which is not kept (git keeps the history). A variant follows the
        head or a tag: revision ids are local to each working copy, so pinning to one
        raises :class:`~cosmovars.errors.ModelError`."""
        if isinstance(variant.track, int):
            raise ModelError(pin_error("a variant"))
        text = dumps(variant_to_json(variant))
        folder = self.path / VARIANTS_DIR
        folder.mkdir(exist_ok=True)
        for file in self._variant_files():
            if file.stem.casefold() == variant.name.casefold():
                raise ModelError(f"variant {file.stem!r} exists")
        target = folder / f"{variant.name}.json"
        try:
            with open(target, "x", encoding="utf-8", newline="\n") as out:
                out.write(text)
        except FileExistsError:
            raise ModelError(f"variant {variant.name!r} exists") from None

    def variants(self) -> Mapping[str, VariantRecord]:
        """All variants by name, read from ``variants/``."""
        found = {}
        for file in self._variant_files():
            if not TAG_NAME.fullmatch(file.stem):
                raise ModelError(
                    f"{self._rel(file)}: unexpected file; variants are variants/<name>.json"
                )
            data = _read_json(file, self.path)
            found[file.stem] = variant_from_json(file.stem, data, self._rel(file))
        return found

    def append_variant_revision(
        self, name: str, expected_head: int | None, revision: Revision
    ) -> None:
        """Under the store's lock file: compare the head of the variant, then rewrite its
        file with the changes applied to the overlay (no history: git keeps it)."""
        file = self.path / VARIANTS_DIR / f"{name}.json"
        with _Lock(self.path / LOCK_FILE, expected_head):
            if not file.is_file():
                raise ModelError(f"no variant {name!r}")
            data = _object(_read_json(file, self.path), self._rel(file))
            variant = variant_from_json(name, data, self._rel(file))
            if variant.archived:
                raise archived_error(name)
            if variant.head != expected_head:
                raise HeadMovedError(expected_head, variant.head)
            overlay = variant.overlay.with_changes(revision.changes)
            updated = dataclasses.replace(variant, head=revision.id, overlay=overlay)
            _replace(file, dumps(variant_to_json(updated)))

    def archive_variant(self, name: str) -> None:
        """Under the store's lock file: set ``archived`` in ``variants/<name>.json``."""
        file = self.path / VARIANTS_DIR / f"{name}.json"
        with _Lock(self.path / LOCK_FILE, None):
            if not file.is_file():
                raise ModelError(f"no variant {name!r}")
            data = _object(_read_json(file, self.path), self._rel(file))
            if data.get("archived") is not True:
                data["archived"] = True
                _replace(file, dumps(data))

    def variant_revisions(
        self, name: str, since: int | None = None, until: int | None = None
    ) -> Sequence[Revision]:
        """Not kept: the history of a jsonfile store lives in git (ModelError)."""
        return self.revisions(since, until)

    def _variant_files(self) -> list[Path]:
        folder = self.path / VARIANTS_DIR
        return sorted(folder.glob("*.json")) if folder.is_dir() else []


# --- applying a revision --------------------------------------------------------------
def pin_error(what: str) -> str:
    """Why ``what`` cannot be pinned to a revision id of a jsonfile store."""
    return (
        f"{what} cannot be pinned to a revision id of a jsonfile store: its revision ids "
        "are local to each working copy; follow 'head' or pin to a tag"
    )


def _apply(state: StoreState, changes: Sequence[Change]) -> tuple[StoreState, set[TableKey]]:
    """The state after ``changes`` and the tables whose file must be rewritten."""
    descriptions = {key: table.description for key, table in state.tables.items()}
    for change in changes:
        if change.entity is not Entity.TABLE:
            continue
        key = change.key
        assert isinstance(key, tuple)
        if change.after is None:
            descriptions.pop(key, None)
        else:
            if change.before is None:
                _check_case_collision(key, descriptions)
            descriptions[key] = change.after
    return apply_changes(state, changes, state.head)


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
def header_to_json(header: StoreHeader, default_units: Sequence[str]) -> dict[str, Any]:
    """The header fields of ``store.json`` (also the ``meta`` table of SQLite stores,
    which adds the head)."""
    data: dict[str, Any] = {
        "format_version": header.format_version,
        "semantics": semantics_to_json(header.semantics),
        "store_id": header.store_id,
        "written_by": header.written_by,
    }
    if default_units:
        data["default_units"] = list(default_units)
    return data


def header_from_json(
    data: Any, where: str = HEADER_FILE, *, extra: frozenset[str] = frozenset()
) -> tuple[StoreHeader, tuple[str, ...]]:
    """Header and default units, checking the format version; errors name ``where``.
    ``extra`` names more fields the caller reads itself (no unknown-field warning)."""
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
    _warn_unknown(obj, _HEADER_FIELDS | extra, where)
    semantics = semantics_from_json(obj.get("semantics"), f"{where}: semantics")
    header = StoreHeader(
        format_version=version,
        semantics=semantics,
        store_id=_typed(obj, "store_id", str, where),
        written_by=_typed(obj, "written_by", str, where),
    )
    default_units = _str_list(obj.get("default_units", []), f"{where}: default_units")
    return header, tuple(default_units)


def table_to_json(table: Table) -> dict[str, Any]:
    return {
        "description": table.description,
        "parameters": {name: parameter_to_json(p) for name, p in table.parameters.items()},
    }


def table_from_json(key: TableKey, data: Any, where: str) -> Table:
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


def state_to_json(state: StoreState) -> dict[str, Any]:
    """The definitions of a state: ``{"tables": {qualified name: table}, "default_units",
    "semantics"}`` (SQLite checkpoints and the definitions of a jsonfile tag)."""
    data: dict[str, Any] = {
        "tables": {qualified_table(key): table_to_json(t) for key, t in state.tables.items()},
        "default_units": list(state.default_units),
        "semantics": semantics_to_json(state.header.semantics),
    }
    if state.mounts:
        data["mounts"] = {
            name: {
                **mount_ref_to_json(mount.ref),
                "overrides": {str(r): parameter_to_json(p) for r, p in mount.overrides.items()},
            }
            for name, mount in state.mounts.items()
        }
    return data


def state_from_json(header: StoreHeader, head: int | None, data: Any, where: str) -> StoreState:
    """The inverse of :func:`state_to_json`."""
    obj = _object(data, where)
    _warn_unknown(obj, _STATE_FIELDS, where)
    tables = {}
    for name, table in _object(obj.get("tables", {}), f"{where}: tables").items():
        key = split_table(name)
        tables[key] = table_from_json(key, table, f"{where}: table {name!r}")
    units = _str_list(obj.get("default_units", []), f"{where}: default_units")
    if "semantics" in obj:
        semantics = semantics_from_json(obj["semantics"], f"{where}: semantics")
        header = dataclasses.replace(header, semantics=semantics)
    mounts = {}
    for name, item in _object(obj.get("mounts", {}), f"{where}: mounts").items():
        at = f"{where}: mount {name!r}"
        mount = _object(item, at)
        _warn_unknown(mount, _MOUNT_FIELDS - {"tables"}, at)
        overrides = {}
        for text, param in _object(mount.get("overrides", {}), f"{at}: overrides").items():
            ref = Ref.parse(text)
            overrides[ref] = parameter_from_json(ref.name, param, f"{at}: {text}")
        mounts[name] = MountState(mount_ref_from_json(mount, at), overrides)
    return StoreState(header, head, tables, tuple(units), mounts)


def mount_ref_to_json(ref: MountRef) -> dict[str, Any]:
    return {
        "source": ref.source,
        "store_id": ref.store_id,
        "track": ref.track,
        "revision": ref.revision,
    }


def mount_ref_from_json(obj: Mapping[str, Any], where: str) -> MountRef:
    track = obj.get("track")
    if not isinstance(track, (int, str)) or isinstance(track, bool):
        raise ModelError(f"{where}: track must be an integer or text")
    return MountRef(
        source=_typed(obj, "source", str, where),
        store_id=_typed(obj, "store_id", str, where),
        track=track,
        revision=_typed(obj, "revision", int, where),
    )


def mount_to_json(name: str, state: StoreState) -> dict[str, Any]:
    """The file of the mount ``name`` of ``state``: what it follows, its copy of the
    source (tables by their name inside the mount) and the host's overrides (references
    inside the mount)."""
    mount = state.mounts[name]
    tables = {
        qualified_table((key[0][1:], key[1])): table_to_json(table)
        for key, table in sorted(state.tables.items())
        if key[0][:1] == (name,)
    }
    overrides = {
        str(Ref(ref.path[1:], ref.table, ref.name)): parameter_to_json(param)
        for ref, param in sorted(mount.overrides.items())
    }
    data = {**mount_ref_to_json(mount.ref), "tables": tables}
    if overrides:
        data["overrides"] = overrides
    return data


def mount_from_json(name: str, data: Any, where: str) -> tuple[MountState, dict[TableKey, Table]]:
    """The inverse of :func:`mount_to_json`: the mount and its copy, with full keys."""
    obj = _object(data, where)
    _warn_unknown(obj, _MOUNT_FIELDS, where)
    tables: dict[TableKey, Table] = {}
    for text, table in _object(obj.get("tables", {}), f"{where}: tables").items():
        inner = split_table(text)
        key = ((name, *inner[0]), inner[1])
        tables[key] = table_from_json(key, table, f"{where}: table {text!r}")
    overrides = {}
    for text, param in _object(obj.get("overrides", {}), f"{where}: overrides").items():
        inner_ref = Ref.parse(text)
        ref = Ref((name, *inner_ref.path), inner_ref.table, inner_ref.name)
        overrides[ref] = parameter_from_json(ref.name, param, f"{where}: {text}")
    return MountState(mount_ref_from_json(obj, where), overrides), tables


def semantics_to_json(semantics: Semantics) -> dict[str, Any]:
    return {"engine": semantics.engine, "constants": semantics.constants, "units": semantics.units}


def semantics_from_json(data: Any, where: str) -> Semantics:
    sem = _object(data, where)
    _warn_unknown(sem, _SEMANTICS_FIELDS, where)
    return Semantics(
        engine=_typed(sem, "engine", int, where),
        constants=_typed(sem, "constants", str, where),
        units=_units_edition(sem, where),
    )


def _units_edition(sem: Mapping[str, Any], where: str) -> int | str:
    """``units``: a native edition (a positive integer) or the fingerprint of a unit
    system of the caller's own (text)."""
    units = sem.get("units")
    if isinstance(units, str):
        return units
    if isinstance(units, int) and not isinstance(units, bool) and units >= 1:
        return units
    raise ModelError(f"{where}: units must be a positive integer or text")


def variant_to_json(variant: VariantRecord) -> dict[str, Any]:
    """A variant without its name (the file or row that holds it gives the name)."""
    overlay = variant.overlay
    data: dict[str, Any] = {
        "track": variant.track,
        "created": variant.created.isoformat(),
        "head": variant.head,
        "overlay": {
            **_overlay_entities(overlay.params, overlay.tables),
            "ancestors": _overlay_entities(overlay.ancestors, overlay.table_ancestors),
        },
    }
    if variant.archived:
        data["archived"] = True
    if variant.author:
        data["author"] = variant.author
    if variant.message:
        data["message"] = variant.message
    return data


def variant_from_json(name: str, data: Any, where: str) -> VariantRecord:
    """The inverse of :func:`variant_to_json`."""
    obj = _object(data, where)
    _warn_unknown(obj, _VARIANT_FIELDS, where)
    track = obj.get("track")
    if isinstance(track, bool) or not isinstance(track, int | str):
        raise ModelError(f"{where}: track must be 'head', a revision id or a tag name")
    try:
        created = datetime.fromisoformat(_typed(obj, "created", str, where))
    except ValueError:
        raise ModelError(f"{where}: created must be an ISO 8601 date and time") from None
    head = obj.get("head")
    if head is not None and (not isinstance(head, int) or isinstance(head, bool) or head < 1):
        raise ModelError(f"{where}: head must be a positive integer or null")
    archived = _typed(obj, "archived", bool, where, False)
    overlay = _object(obj.get("overlay", {}), f"{where}: overlay")
    _warn_unknown(overlay, _OVERLAY_FIELDS, f"{where}: overlay")
    params, tables = _overlay_entities_from(overlay, f"{where}: overlay")
    place = f"{where}: overlay: ancestors"
    ancestors_data = _object(overlay.get("ancestors", {}), place)
    _warn_unknown(ancestors_data, _ANCESTOR_FIELDS, place)
    ancestors, table_ancestors = _overlay_entities_from(ancestors_data, place)
    if ancestors.keys() != params.keys() or table_ancestors.keys() != tables.keys():
        raise ModelError(f"{place}: there must be one for each parameter and table")
    return VariantRecord(
        name=name,
        track=track,
        created=created,
        author=_typed(obj, "author", str, where, ""),
        message=_typed(obj, "message", str, where, ""),
        head=head,
        overlay=VariantOverlay(params, tables, ancestors, table_ancestors),
        archived=archived,
    )


def _overlay_entities(
    params: Mapping[Ref, Parameter | None], tables: Mapping[TableKey, str | None]
) -> dict[str, Any]:
    """``{"parameters", "tables"}`` of an overlay: definitions and descriptions, or null."""
    return {
        "parameters": {
            str(ref): None if p is None else parameter_to_json(p)
            for ref, p in sorted(params.items())
        },
        "tables": {
            qualified_table(key): description for key, description in sorted(tables.items())
        },
    }


def _overlay_entities_from(
    data: Mapping[str, Any], where: str
) -> tuple[dict[Ref, Parameter | None], dict[TableKey, str | None]]:
    """The inverse of :func:`_overlay_entities`."""
    params: dict[Ref, Parameter | None] = {}
    for text, value in _object(data.get("parameters", {}), f"{where}: parameters").items():
        ref = Ref.parse(text)
        place = f"{where}: parameter {text!r}"
        params[ref] = None if value is None else parameter_from_json(ref.name, value, place)
    tables: dict[TableKey, str | None] = {}
    for text, value in _object(data.get("tables", {}), f"{where}: tables").items():
        if value is not None and not isinstance(value, str):
            raise ModelError(f"{where}: table {text!r} must be a description or null")
        tables[split_table(text)] = value
    return params, tables


def tag_to_json(tag: Tag) -> dict[str, Any]:
    """A tag without its name (the file or row that holds it gives the name)."""
    data: dict[str, Any] = {
        "revision": tag.revision,
        "created": tag.created.isoformat(),
        "author": tag.author,
        "message": tag.message,
        "semantics": semantics_to_json(tag.semantics),
        "package_version": tag.package_version,
        "values": {str(ref): resolved_to_json(v) for ref, v in sorted(tag.values.items())},
    }
    if tag.variant is not None:
        data["variant"] = tag.variant
        if tag.base is not None:
            data["base"] = tag.base
    return data


def tag_from_json(name: str, data: Any, where: str) -> Tag:
    """A tag from :func:`tag_to_json` (``definitions`` are read by the backend)."""
    obj = _object(data, where)
    _warn_unknown(obj, _TAG_FIELDS, where)
    revision = _typed(obj, "revision", int, where)
    try:
        created = datetime.fromisoformat(_typed(obj, "created", str, where))
    except ValueError:
        raise ModelError(f"{where}: created must be an ISO 8601 date and time") from None
    values = {}
    for ref, value in _object(obj.get("values", {}), f"{where}: values").items():
        values[Ref.parse(ref)] = resolved_from_json(value, f"{where}: value {ref!r}")
    return Tag(
        name=name,
        revision=revision,
        variant=_typed(obj, "variant", str, where, None),
        base=_typed(obj, "base", int, where, None),
        values=values,
        semantics=semantics_from_json(obj.get("semantics"), f"{where}: semantics"),
        package_version=_typed(obj, "package_version", str, where),
        created=created,
        author=_typed(obj, "author", str, where, ""),
        message=_typed(obj, "message", str, where, ""),
    )


def resolved_to_json(entry: ResolvedValue) -> dict[str, Any]:
    """A resolved value without loss, for frozen values: every field but ``depends_on``;
    the empty ones left out."""
    data: dict[str, Any] = {"value": entry.value, "status": entry.status.value}
    if entry.unit is not None:
        data["unit"] = entry.unit
    if entry.tolerance is not None:
        data["tolerance"] = {"upper": entry.tolerance[0], "lower": entry.tolerance[1]}
    for name in ("uncertainty", "min", "max"):
        value = getattr(entry, name)
        if value is not None:
            data[name] = value
    if entry.notices:
        data["notices"] = [{"code": n.code.value, "message": n.message} for n in entry.notices]
    error = entry.error
    if error is not None:
        data["error"] = {"code": error.code.value, "message": error.message}
        if error.ref is not None:
            data["error"]["ref"] = error.ref
        if error.path:
            data["error"]["path"] = list(error.path)
        if error.field is not None:
            data["error"]["field"] = error.field
        if error.position is not None:
            data["error"]["position"] = list(error.position)
    origin = entry.origin
    if origin is not None:
        data["origin"] = {"mount": origin.mount, "at": origin.at}
        if origin.override:
            data["origin"]["override"] = True
    return data


def resolved_from_json(data: Any, where: str) -> ResolvedValue:
    """The inverse of :func:`resolved_to_json`."""
    obj = _object(data, where)
    _warn_unknown(obj, _VALUE_FIELDS, where)
    tolerance = None
    if "tolerance" in obj:
        tol = _object(obj["tolerance"], f"{where}: tolerance")
        _warn_unknown(tol, _TOLERANCE_FIELDS, f"{where}: tolerance")
        tolerance = (tol.get("upper"), tol.get("lower"))
    notices = []
    for item in obj.get("notices", []):
        notice = _object(item, f"{where}: notices")
        _warn_unknown(notice, _NOTICE_FIELDS, f"{where}: notices")
        code = _enum(NoticeCode, _typed(notice, "code", str, f"{where}: notices"), where)
        notices.append(Notice(code, _typed(notice, "message", str, f"{where}: notices")))
    error = None
    if "error" in obj:
        err = _object(obj["error"], f"{where}: error")
        _warn_unknown(err, _ERROR_FIELDS, f"{where}: error")
        position = err.get("position")
        error = ErrorInfo(
            code=_enum(ErrorCode, _typed(err, "code", str, f"{where}: error"), where),
            message=_typed(err, "message", str, f"{where}: error"),
            ref=_typed(err, "ref", str, f"{where}: error", None),
            path=tuple(_str_list(err.get("path", []), f"{where}: error path")),
            field=_typed(err, "field", str, f"{where}: error", None),
            position=None if position is None else (int(position[0]), int(position[1])),
        )
    origin = None
    if "origin" in obj:
        at = f"{where}: origin"
        org = _object(obj["origin"], at)
        _warn_unknown(org, _ORIGIN_FIELDS, at)
        origin = Origin(
            _typed(org, "mount", str, at),
            _typed(org, "at", str, at),
            _typed(org, "override", bool, at, False),
        )
    return ResolvedValue(
        value=obj.get("value"),
        unit=_typed(obj, "unit", str, where, None),
        status=_enum(Status, _typed(obj, "status", str, where), where),
        error=error,
        tolerance=tolerance,
        uncertainty=obj.get("uncertainty"),
        min=obj.get("min"),
        max=obj.get("max"),
        notices=tuple(notices),
        origin=origin,
    )


def _enum[E: (Status, ErrorCode, NoticeCode)](kind: type[E], value: str, where: str) -> E:
    try:
        return kind(value)
    except ValueError:
        raise ModelError(f"{where}: unknown {kind.__name__} {value!r}") from None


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
