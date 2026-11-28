"""Command line interface: ``cosmovars <command>``.

Exit codes: 0 when everything resolves, 1 when some parameter is in error, 2 when the
command cannot run (bad arguments, a path that is not a store, an unknown reference,
revision, tag, variant or mount, history a jsonfile store does not keep, or a write the
``strict`` policy rejects), 3 when ``import``, ``revert``, ``variant promote`` or
``mount update`` find conflicts and ``--on-conflict`` is ``fail``.

Revisions are written ``r42`` and tags by their name. The commands that write print the
new revision and every value that changed. Every command but ``import`` needs an existing
store; ``import`` creates it when its path does not exist.
"""
# Design: REQ-CON-*, ADR-0007.

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence

from cosmovars._version import __version__
from cosmovars.cli._common import (
    CANNOT_RUN,
    CONFLICTS,
    OK,
    _CannotRunError,
    _warnings_to_stderr,
)
from cosmovars.cli._files import (
    _check,
    _check_arguments,
    _eval,
    _eval_arguments,
    _export,
    _export_arguments,
    _find,
    _find_arguments,
    _import,
    _import_arguments,
    _serve,
    _serve_arguments,
    _set,
    _set_arguments,
)
from cosmovars.cli._history import (
    _adopt_arguments,
    _adopt_semantics,
    _diff,
    _diff_arguments,
    _log,
    _log_arguments,
    _revert,
    _revert_arguments,
    _tag_arguments,
    _tag_create,
    _tag_list,
)
from cosmovars.cli._mounts import (
    _mount_add,
    _mount_arguments,
    _mount_list,
    _mount_reset,
    _mount_update,
)
from cosmovars.cli._variants import (
    _variant_archive,
    _variant_arguments,
    _variant_create,
    _variant_diff,
    _variant_list,
    _variant_promote,
    _variant_reset,
)
from cosmovars.errors import ConflictError, CosmovarsError

#: Command → help. ``tag``, ``variant`` and ``mount`` take an action before the store.
COMMANDS: dict[str, str] = {
    "check": "validate a store: syntax, units, cycles, unresolved references",
    "eval": "evaluate and print parameters, now, at a revision or tag, or in a variant",
    "find": "search parameters by reference, description and tags",
    "set": "set a parameter directly (one revision per call)",
    "export": "export definitions or values to json/csv/ods/xlsx/yaml",
    "import": "import definitions from json/csv/ods/xlsx/yaml (--on-conflict for sheets)",
    "log": "show the revision history of the main line or of a variant",
    "diff": "compare two revisions or tags",
    "revert": "undo a revision with a new one",
    "tag": "list or create tags",
    "variant": "create, list, compare, promote or archive variants (experimental)",
    "mount": "mount, update or list shared stores, and release overrides (experimental)",
    "adopt-semantics": (
        "pin a store to the semantics of this cosmovars, reporting what changes (experimental)"
    ),
    "serve": "serve the stores of a directory over HTTP (extra 'service'; experimental)",
}


#: What a conflict means, for the stderr of each command that can find one.
_CONFLICTS = {
    "import": "changed in the store and in the file",
    "revert": "changed by the reverted revision and in the head since",
    "variant promote": "changed in the variant and in the main line",
    "mount update": "overridden here and changed in the source",
}


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with every command."""
    parser = argparse.ArgumentParser(prog="cosmovars", description=__doc__)
    parser.add_argument("--version", action="version", version=f"cosmovars {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    for name, help_text in COMMANDS.items():
        cmd = sub.add_parser(name, help=help_text, description=help_text)
        _ARGUMENTS[name](cmd)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.command is None:
        parser.print_help()
        return OK
    key = ns.command if getattr(ns, "action", None) is None else f"{ns.command} {ns.action}"
    with _warnings_to_stderr():
        try:
            return _HANDLERS[key](ns)
        except ConflictError as exc:
            print(f"conflicts ({_CONFLICTS[key]}):", file=sys.stderr)
            for ref in exc.conflicts:
                print(f"  {ref}", file=sys.stderr)
            return CONFLICTS
        except (_CannotRunError, CosmovarsError) as exc:
            print(f"cosmovars: {exc}", file=sys.stderr)
            return CANNOT_RUN


_ARGUMENTS: dict[str, Callable[[argparse.ArgumentParser], None]] = {
    "check": _check_arguments,
    "eval": _eval_arguments,
    "find": _find_arguments,
    "set": _set_arguments,
    "export": _export_arguments,
    "import": _import_arguments,
    "log": _log_arguments,
    "diff": _diff_arguments,
    "revert": _revert_arguments,
    "tag": _tag_arguments,
    "variant": _variant_arguments,
    "mount": _mount_arguments,
    "adopt-semantics": _adopt_arguments,
    "serve": _serve_arguments,
}


#: ``command`` or ``command action`` → handler.
_HANDLERS: dict[str, Callable[[argparse.Namespace], int]] = {
    "check": _check,
    "eval": _eval,
    "find": _find,
    "set": _set,
    "export": _export,
    "import": _import,
    "log": _log,
    "diff": _diff,
    "revert": _revert,
    "tag list": _tag_list,
    "tag create": _tag_create,
    "variant list": _variant_list,
    "variant create": _variant_create,
    "variant diff": _variant_diff,
    "variant reset": _variant_reset,
    "variant promote": _variant_promote,
    "variant archive": _variant_archive,
    "mount list": _mount_list,
    "mount add": _mount_add,
    "mount update": _mount_update,
    "mount reset": _mount_reset,
    "adopt-semantics": _adopt_semantics,
    "serve": _serve,
}
