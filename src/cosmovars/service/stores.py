"""The stores a service instance serves: every ``<name>.cvstore`` directory and every
``<name>.sqlite3`` file of one directory.

One instance serves many stores (ADR-0011, 2026-11-21): a new Redmine project only needs
its directory, not a new deployment. A store is opened the first time it is asked for
and reopened when its files change (a CLI write, a manual edit, ``git pull``), so
readers always see what is on disk. A name with both a directory and a file is an error:
the service never picks one of them silently.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cosmovars.backends.jsonfile import JsonFileBackend
from cosmovars.backends.sqlite import SQLiteBackend
from cosmovars.errors import CosmovarsError, ModelError
from cosmovars.model import Ref
from cosmovars.store import Store

#: Store names: no dots or slashes, so a name never leaves the directory.
STORE_NAME = re.compile(r"[A-Za-z0-9_-]+")

#: Most references one snapshot request may ask for.
MAX_REFS = 1000

STORE_SUFFIX = ".cvstore"
SQLITE_SUFFIX = ".sqlite3"


class UnknownStoreError(CosmovarsError, LookupError):
    """No store with that name in the served directory."""


class StoreRegistry:
    """Stores of ``root`` by name, opened lazily and reopened when they change on disk."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self._stores: dict[str, Store] = {}
        self._lock = threading.Lock()

    def get(self, name: str) -> Store:
        """The store ``name``, current with its files.

        Raises :class:`UnknownStoreError` if there is no such store, and the error of
        loading it (e.g. :class:`~cosmovars.errors.ModelError` for a broken file) if its
        files cannot be read.
        """
        if not STORE_NAME.fullmatch(name):
            raise UnknownStoreError(f"invalid store name {name!r}")
        with self._lock:
            store = self._stores.get(name)
            if store is not None and not _changed(store):
                return store
            self._stores.pop(name, None)
            paths = self._paths(name)  # never create a store on a read
            if not paths:
                raise UnknownStoreError(f"no store {name!r}")
            if len(paths) > 1:
                raise ModelError(
                    f"store {name!r} is both {paths[0].name} and {paths[1].name}; "
                    "keep only one of them"
                )
            store = self._stores[name] = Store.open(paths[0])
            return store

    def names(self) -> list[str]:
        """Names of the stores in the directory, whether opened or not."""
        names = {
            p.name.removesuffix(p.suffix)
            for suffix in (STORE_SUFFIX, SQLITE_SUFFIX)
            for p in self.root.glob(f"*{suffix}")
        }
        return sorted(n for n in names if STORE_NAME.fullmatch(n) and self._paths(n))

    def _paths(self, name: str) -> list[Path]:
        """The existing stores called ``name``: normally one, none or two otherwise."""
        directory = self.root / f"{name}{STORE_SUFFIX}"
        file = self.root / f"{name}{SQLITE_SUFFIX}"
        return [
            path
            for path, exists in (
                (directory, (directory / "store.json").is_file()),
                (file, file.is_file()),
            )
            if exists
        ]


def _changed(store: Store) -> bool:
    backend = store.backend
    if isinstance(backend, JsonFileBackend | SQLiteBackend):
        return backend.changed_on_disk()
    return True


def snapshot_payload(store: Store, refs: Sequence[str]) -> dict[str, Any]:
    """Body of ``GET /v1/stores/{store}/snapshot`` (REQ-SVC-007).

    ``values`` has one entry per reference found; a value in error has ``value: null``
    and its ``error``. References that do not exist or are malformed go to ``missing``.
    """
    snapshot = store.snapshot()
    by_ref = snapshot.by_ref()
    values: dict[str, Any] = {}
    missing: list[str] = []
    for text in refs:
        try:
            ref = Ref.parse(text)
        except CosmovarsError:
            ref = None
        entry = by_ref.get(ref) if ref is not None else None
        if ref is None or entry is None:
            missing.append(text)
            continue
        item: dict[str, Any] = {
            "value": None if entry.error is not None else entry.value,
            "unit": entry.unit,
            "status": entry.status.value,
            "expression": store.parameter(text).expression,
        }
        if entry.error is not None:
            item["error"] = {"code": entry.error.code.value, "message": entry.error.message}
        values[text] = item
    return {"revision": snapshot.revision, "values": values, "missing": missing}


def parse_refs(text: str | None) -> list[str]:
    """The ``refs`` query parameter: comma-separated, blanks and repeats dropped.

    Raises :class:`ValueError` if it is missing, empty or longer than :data:`MAX_REFS`.
    """
    refs = list(dict.fromkeys(r.strip() for r in (text or "").split(",") if r.strip()))
    if not refs:
        raise ValueError("refs is required: ?refs=table.param,ns.table.param")
    if len(refs) > MAX_REFS:
        raise ValueError(f"too many refs: at most {MAX_REFS} per request")
    return refs
