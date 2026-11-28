"""Commands on the current state of a store and on files: check, eval, find, set,
export, import and serve."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cosmovars._features import require
from cosmovars.cli._common import (
    IN_ERROR,
    OK,
    _add_message,
    _add_store,
    _CannotRunError,
    _check_writable,
    _entries,
    _format,
    _open,
    _point,
    _print_changes,
    _resolved,
    _table,
)
from cosmovars.errors import ConflictError, CosmovarsError, FeatureNotInstalledError
from cosmovars.io import FORMATS
from cosmovars.io import export as export_file
from cosmovars.io import import_ as import_file
from cosmovars.model import ParamType, Ref
from cosmovars.overlay import (
    ParameterSpace,
)
from cosmovars.service.app import create_app
from cosmovars.store import Store


def _check_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)


def _eval_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("ref", nargs="?", help="parameter to print (default: all)")
    cmd.add_argument("--at", metavar="rN|TAG", help="read a revision or a tag (default: now)")
    cmd.add_argument(
        "--variant", help="read this variant (with --at, its revision rN; experimental)"
    )


def _find_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("text", nargs="?", help="words to find in references and descriptions")
    cmd.add_argument("--tag", action="append", default=[], help="required tag (repeatable)")


def _set_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("ref", help="parameter to set (table.name or ns.table.name)")
    cmd.add_argument("expression", help="its expression, e.g. '120[mm]' or 'width * 2'")
    cmd.add_argument("--unit", help="declared unit; '' removes it (default: keep)")
    cmd.add_argument(
        "--type", choices=[t.value for t in ParamType], help="data type (default: keep)"
    )
    cmd.add_argument(
        "--variant", help="write in this variant instead of the main line (experimental)"
    )
    _add_message(cmd, author=False)
    cmd.add_argument(
        "--author", default="", help="author of the revision of the variant (needs --variant)"
    )


def _export_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("file", help="file to write; its suffix picks the format")
    cmd.add_argument("--format", choices=list(FORMATS), help="format (default: by suffix)")
    cmd.add_argument(
        "--mode",
        choices=["definitions", "values"],
        default="definitions",
        help="expressions or evaluated values (default: %(default)s)",
    )
    cmd.add_argument(
        "--table",
        action="append",
        dest="tables",
        metavar="TABLE",
        help="qualified table to export; repeatable (default: all)",
    )


def _import_arguments(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "store",
        help="path of the store (a *.cvstore directory or a *.sqlite3 file); "
        "created if it does not exist",
    )
    cmd.add_argument("file", help="file to read; its suffix picks the format")
    cmd.add_argument("--format", choices=list(FORMATS), help="format (default: by suffix)")
    _add_message(cmd, author=False)
    cmd.add_argument(
        "--on-conflict",
        choices=["fail", "ours", "theirs"],
        help="for a sheet exported from this store: what wins where the store and the "
        "sheet changed the same parameter, 'ours' being the sheet (default: fail)",
    )


def _serve_arguments(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "directory", help="directory with the <name>.cvstore and <name>.sqlite3 stores"
    )
    cmd.add_argument("--host", default="127.0.0.1", help="default: %(default)s")
    cmd.add_argument("--port", type=int, default=8000, help="default: %(default)s")


def _check(ns: argparse.Namespace) -> int:
    """One line per parameter in error or with notices; exit 1 if any is in error."""
    store = _open(ns.store)
    entries = _entries(store)
    errors = 0
    for ref, entry in entries:
        if entry.error is not None:
            errors += 1
            print(f"{ref}: error: {entry.error.code.value}: {entry.error.message}")
        for notice in entry.notices:
            print(f"{ref}: notice: {notice.code.value}: {notice.message}")
    tables = len(store.tables())
    print(f"{len(entries)} parameters in {tables} tables, {errors} in error")
    return IN_ERROR if errors else OK


def _eval(ns: argparse.Namespace) -> int:
    """``ref = value unit`` for one parameter or all of them; exit 1 if any is in error."""
    store = _open(ns.store)
    space: ParameterSpace = store
    at = None if ns.at is None else _point(ns.at)
    if ns.variant is not None:
        variant = store.variant(ns.variant)
        if isinstance(at, str):
            raise _CannotRunError(f"--at {at} with --variant: read a tag with --at alone")
        space = variant if at is None else variant.at(at)
    elif at is not None:
        space = store.at(at)
    if ns.ref is None:
        entries = _entries(space)
    else:
        try:
            entry = space.snapshot()[ns.ref]
        except (KeyError, CosmovarsError):
            raise _CannotRunError(f"no parameter {ns.ref!r} in {ns.store}") from None
        entries = [(ns.ref, entry)]
    for ref, entry in entries:
        print(f"{ref} = {_format(entry)}")
    return IN_ERROR if any(e.error is not None for _, e in entries) else OK


def _find(ns: argparse.Namespace) -> int:
    """``ref = value unit`` for every match, like ``eval``; exit 1 if any is in error."""
    store = _open(ns.store)
    by_ref = store.snapshot().by_ref()
    entries = [(ref, by_ref[Ref.parse(ref)]) for ref in store.find(ns.text, tags=ns.tag)]
    for ref, entry in entries:
        print(f"{ref} = {_format(entry)}")
    return IN_ERROR if any(e.error is not None for _, e in entries) else OK


def _set(ns: argparse.Namespace) -> int:
    """Write one parameter as a revision and print it with every value that changed;
    exit 1 if the parameter ends in error.

    Never creates tables: a typo in the table name exits with 2. With ``--variant`` the
    revision is one of the variant, with its message and author.
    """
    store = _open(ns.store)
    _check_writable(store, ns.store)
    kind = None if ns.type is None else ParamType(ns.type)
    space: ParameterSpace = store if ns.variant is None else _variant(store, ns.variant)
    head = store.head
    before = _resolved(space)
    try:
        if ns.variant is None:
            if ns.author:
                raise _CannotRunError(
                    "--author needs --variant: direct writes to the main line have no author"
                )
            with store.transaction(ns.message):
                store.set(ns.ref, ns.expression, unit=ns.unit, type=kind)
        else:
            with store.variant(ns.variant).session() as session:
                session.set(ns.ref, ns.expression, unit=ns.unit, type=kind)
                session.commit(ns.message, author=ns.author)
    except CosmovarsError as exc:
        raise _CannotRunError(f"{ns.ref}: {exc}") from None
    after = _resolved(space)
    if ns.variant is not None:
        print(f"{ns.variant} r{store.variant(ns.variant).head}")
    else:
        print("no new revision" if store.head == head else f"r{store.head}")
    _print_changes(before, after, {})
    return IN_ERROR if space.snapshot()[ns.ref].error is not None else OK


def _variant(store: Store, name: str) -> ParameterSpace:
    try:
        return store.variant(name)
    except CosmovarsError as exc:
        raise _CannotRunError(str(exc)) from None


def _export(ns: argparse.Namespace) -> int:
    """Write a file; exit 1 if any exported value is in error (the file is written anyway)."""
    store = _open(ns.store)
    try:
        export_file(store, ns.file, mode=ns.mode, format=ns.format, tables=ns.tables)
    except (CosmovarsError, OSError) as exc:
        raise _CannotRunError(str(exc)) from None
    wanted = None if ns.tables is None else set(ns.tables)
    exported = [e for ref, e in _entries(store) if wanted is None or _table(ref) in wanted]
    return IN_ERROR if any(e.error is not None for e in exported) else OK


def _import(ns: argparse.Namespace) -> int:
    """Apply a file as one revision and print it with every value that changed; exit 1 if
    any value of the store ends in error.

    Creates the tables the file names and keeps the parameters it does not mention. A
    store path that does not exist is created, once the file has been read without
    errors. A sheet exported from this store is imported three-way: conflicts exit with
    3 under ``--on-conflict fail``, listed on stderr, and nothing is written.
    """
    path = Path(ns.store)
    new = not path.exists()
    if new:
        _check_new_store(path)
        try:  # read the file into a scratch store first: a bad file creates nothing
            import_file(Store(), ns.file, format=ns.format)
        except (CosmovarsError, OSError) as exc:
            raise _CannotRunError(str(exc)) from None
    store = _open(ns.store) if not new else Store.open(path)
    _check_writable(store, ns.store)
    head = store.head
    before = _resolved(store)
    try:
        report = import_file(
            store,
            ns.file,
            format=ns.format,
            message=ns.message,
            on_conflict=ns.on_conflict or "fail",
        )
    except ConflictError:
        raise
    except (CosmovarsError, OSError) as exc:
        raise _CannotRunError(str(exc)) from None
    if ns.on_conflict is not None and report is None:
        print(
            "warning: --on-conflict ignored: the file was not imported three-way",
            file=sys.stderr,
        )
    after = _resolved(store)
    if new:
        print(f"new store {path}")
    print("no new revision" if store.head == head else f"r{store.head}")
    _print_changes(before, after, {})
    return IN_ERROR if any(e.error is not None for e in after.values()) else OK


def _check_new_store(path: Path) -> None:
    """A path ``import`` may create a store at: ``*.cvstore`` or ``*.sqlite3``, in a
    directory that exists."""
    if path.suffix not in (".cvstore", ".sqlite3"):
        raise _CannotRunError(
            f"{path} is not a store path (a *.cvstore directory or *.sqlite3 file)"
        )
    if not path.parent.is_dir():
        raise _CannotRunError(f"{path.parent} is not a directory")


def _serve(ns: argparse.Namespace) -> int:
    """Run the service on every store of a directory until interrupted.

    No authentication until M5: keep the default host, or a private network.
    """
    directory = Path(ns.directory)
    if not directory.is_dir():
        raise _CannotRunError(f"{directory} is not a directory")
    try:
        app = create_app(directory)
        _run_server(app, ns.host, ns.port)
    except FeatureNotInstalledError as exc:
        raise _CannotRunError(str(exc)) from None
    return OK


def _run_server(app: object, host: str, port: int) -> None:
    uvicorn = require("uvicorn", extra="service", feature="the service")
    uvicorn.run(app, host=host, port=port, workers=1)
