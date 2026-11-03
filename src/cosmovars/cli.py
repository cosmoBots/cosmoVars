"""Command line interface: ``cosmovars <command>`` (REQ-CON-*, ADR-0007)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from cosmovars._planned import planned
from cosmovars._version import __version__

#: Subcommand → (milestone, help). Implemented progressively; see docs/roadmap.md.
COMMANDS: dict[str, tuple[str, str]] = {
    "check": ("M2", "validate a store: syntax, units, cycles, unresolved references"),
    "eval": ("M2", "evaluate and print parameters"),
    "set": ("M2", "set a parameter directly (one revision per call, REQ-OVL-007)"),
    "export": ("M2", "export definitions or values to json/csv/ods/xlsx/yaml"),
    "import": ("M2", "import definitions from json/csv/ods/xlsx/yaml (--on-conflict for sheets)"),
    "variant": ("M4", "create, list, promote or materialize variants"),
    "log": ("M4", "show the revision history"),
    "tag": ("M4", "create or list tags"),
    "mount": ("M4", "mount, update or list shared stores"),
    "migrate": ("M4", "migrate a store to the current format or semantics"),
    "serve": ("M5", "run the network service (extra 'service')"),
}


def build_parser() -> argparse.ArgumentParser:
    """Argument parser with every planned subcommand."""
    parser = argparse.ArgumentParser(prog="cosmovars", description=__doc__)
    parser.add_argument("--version", action="version", version=f"cosmovars {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")
    for name, (_, help_text) in COMMANDS.items():
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("args", nargs=argparse.REMAINDER)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.command is None:
        parser.print_help()
        return 0
    milestone, _ = COMMANDS[ns.command]
    try:
        planned(milestone, f"'cosmovars {ns.command}'")
    except NotImplementedError as exc:
        print(f"cosmovars: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
