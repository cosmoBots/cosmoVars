"""Command line interface: ``cosmovars <command>`` (REQ-CON-*, ADR-0007).

Exit codes: 0 when everything resolves, 1 when some parameter is in error, 2 when the
command cannot run (bad arguments, a path that is not a store, an unknown reference), 3
when an import finds conflicts and ``--on-conflict`` is ``fail``.
"""

from __future__ import annotations

import argparse
import json
import sys
import warnings
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from cosmovars._features import require
from cosmovars._planned import planned
from cosmovars._version import __version__
from cosmovars.errors import ConflictError, CosmovarsError, FeatureNotInstalledError
from cosmovars.io import FORMATS
from cosmovars.io import export as export_file
from cosmovars.io import import_ as import_file
from cosmovars.model import ParamType, Ref, ResolvedValue
from cosmovars.service.app import create_app
from cosmovars.store import Store

#: Subcommand → (milestone, help). Implemented progressively; see docs/roadmap.md.
COMMANDS: dict[str, tuple[str, str]] = {
    "check": ("M2", "validate a store: syntax, units, cycles, unresolved references"),
    "eval": ("M2", "evaluate and print parameters"),
    "find": ("M2", "search parameters by reference, description and tags"),
    "set": ("M2", "set a parameter directly (one revision per call, REQ-OVL-007)"),
    "export": ("M2", "export definitions or values to json/csv/ods/xlsx/yaml"),
    "import": ("M2", "import definitions from json/csv/ods/xlsx/yaml (--on-conflict for sheets)"),
    "variant": ("M4", "create, list, promote or materialize variants"),
    "log": ("M4", "show the revision history"),
    "tag": ("M4", "create or list tags"),
    "mount": ("M4", "mount, update or list shared stores"),
    "migrate": ("M4", "migrate a store to the current format or semantics"),
    "serve": ("M2", "serve the stores of a directory over HTTP (extra 'service')"),
}

OK, IN_ERROR, CANNOT_RUN, CONFLICTS = 0, 1, 2, 3


class _CannotRunError(Exception):
    """The command cannot run; the message goes to stderr with exit code 2."""


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with every planned subcommand."""
    parser = argparse.ArgumentParser(prog="cosmovars", description=__doc__)
    parser.add_argument("--version", action="version", version=f"cosmovars {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    for name, (_, help_text) in COMMANDS.items():
        cmd = sub.add_parser(name, help=help_text)
        if name == "serve":
            cmd.add_argument(
                "directory", help="directory with the <name>.cvstore and <name>.sqlite3 stores"
            )
            cmd.add_argument("--host", default="127.0.0.1", help="default: %(default)s")
            cmd.add_argument("--port", type=int, default=8000, help="default: %(default)s")
        elif name in _HANDLERS:
            cmd.add_argument(
                "store", help="path of the store (a *.cvstore directory or a *.sqlite3 file)"
            )
            if name == "eval":
                cmd.add_argument("ref", nargs="?", help="parameter to print (default: all)")
            elif name == "find":
                cmd.add_argument(
                    "text", nargs="?", help="words to find in references and descriptions"
                )
                cmd.add_argument(
                    "--tag", action="append", default=[], help="required tag (repeatable)"
                )
            elif name == "set":
                _add_set_arguments(cmd)
            elif name == "export":
                _add_export_arguments(cmd)
            elif name == "import":
                _add_import_arguments(cmd)
        else:
            cmd.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def _add_set_arguments(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("ref", help="parameter to set (table.name or ns.table.name)")
    cmd.add_argument("expression", help="its expression, e.g. '120[mm]' or 'width * 2'")
    cmd.add_argument("--unit", help="declared unit; '' removes it (default: keep)")
    cmd.add_argument(
        "--type", choices=[t.value for t in ParamType], help="data type (default: keep)"
    )
    cmd.add_argument("-m", "--message", default="", help="message of the revision")


def _add_export_arguments(cmd: argparse.ArgumentParser) -> None:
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


def _add_import_arguments(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("file", help="file to read; its suffix picks the format")
    cmd.add_argument("--format", choices=list(FORMATS), help="format (default: by suffix)")
    cmd.add_argument("-m", "--message", default="", help="message of the revision")
    cmd.add_argument(
        "--on-conflict",
        choices=["fail", "ours", "theirs"],
        help="for a sheet exported from this store: what wins where the store and the "
        "sheet changed the same parameter, 'ours' being the sheet (default: fail)",
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.command is None:
        parser.print_help()
        return OK
    handler = _HANDLERS.get(ns.command)
    try:
        if handler is None:
            milestone, _ = COMMANDS[ns.command]
            planned(milestone, f"'cosmovars {ns.command}'")
        return handler(ns)
    except (NotImplementedError, _CannotRunError) as exc:
        print(f"cosmovars: {exc}", file=sys.stderr)
        return CANNOT_RUN


# --- commands -------------------------------------------------------------------------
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
    if ns.ref is None:
        entries = _entries(store)
    else:
        try:
            entry = store.snapshot()[ns.ref]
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
    """Write one parameter as a revision and print it; exit 1 if it ends in error.

    Never creates tables: a typo in the table name exits with 2.
    """
    store = _open(ns.store)
    kind = None if ns.type is None else ParamType(ns.type)
    try:
        with store.transaction(ns.message):
            store.set(ns.ref, ns.expression, unit=ns.unit, type=kind)
    except CosmovarsError as exc:
        raise _CannotRunError(f"{ns.ref}: {exc}") from None
    entry = store.snapshot()[ns.ref]
    print(f"{ns.ref} = {_format(entry)}")
    return IN_ERROR if entry.error is not None else OK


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
    """Apply a file as one revision; exit 1 if any value of the store ends in error.

    Creates the tables the file names and keeps the parameters it does not mention. A
    sheet exported from this store is imported three-way (ADR-0009): conflicts exit with
    3 under ``--on-conflict fail``, listed on stderr, and nothing is written.
    """
    store = _open(ns.store)
    with _warnings_to_stderr():
        try:
            report = import_file(
                store,
                ns.file,
                format=ns.format,
                message=ns.message,
                on_conflict=ns.on_conflict or "fail",
            )
        except ConflictError as exc:
            print("conflicts (changed in the store and in the file):", file=sys.stderr)
            for ref in exc.conflicts:
                print(f"  {ref}", file=sys.stderr)
            return CONFLICTS
        except (CosmovarsError, OSError) as exc:
            raise _CannotRunError(str(exc)) from None
    if ns.on_conflict is not None and report is None:
        print(
            "warning: --on-conflict ignored: the file was not imported three-way",
            file=sys.stderr,
        )
    entries = _entries(store)
    print(f"{len(entries)} parameters in {len(store.tables())} tables after the import")
    return IN_ERROR if any(e.error is not None for _, e in entries) else OK


def _serve(ns: argparse.Namespace) -> int:
    """Run the service on every store of a directory until interrupted (ADR-0011).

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


_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "check": _check,
    "eval": _eval,
    "find": _find,
    "set": _set,
    "export": _export,
    "import": _import,
    "serve": _serve,
}


# --- helpers --------------------------------------------------------------------------
def _open(path_text: str) -> Store:
    """Open an existing store; never create one (a typo would make an empty store)."""
    path = Path(path_text)
    if not (path.is_file() if path.suffix == ".sqlite3" else path.is_dir()):
        raise _CannotRunError(f"{path} is not a store (a *.cvstore directory or *.sqlite3 file)")
    with _warnings_to_stderr():
        try:
            return Store.open(path)
        except CosmovarsError as exc:
            raise _CannotRunError(f"{path}: {exc}") from None


@contextmanager
def _warnings_to_stderr() -> Iterator[None]:
    """Print the warnings raised inside the block, also when it fails."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            yield
        finally:
            for warning in caught:
                print(f"cosmovars: warning: {warning.message}", file=sys.stderr)


def _entries(store: Store) -> list[tuple[str, ResolvedValue]]:
    """Every resolved value, in reference order (root namespace first)."""
    by_ref: dict[Ref, ResolvedValue] = dict(store.snapshot().by_ref())
    return [(str(ref), by_ref[ref]) for ref in sorted(by_ref)]


def _table(ref: str) -> str:
    """Qualified table of a reference text: everything before the last dot."""
    return ref.rpartition(".")[0]


def _format(entry: ResolvedValue) -> str:
    if entry.error is not None:
        return f"error: {entry.error.message}"
    text = _format_value(entry.value)
    return f"{text} {entry.unit}" if entry.unit else text


def _format_value(value: object) -> str:
    """Integral floats without ``.0``; other floats with every significant digit."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    return repr(value)


if __name__ == "__main__":
    sys.exit(main())
