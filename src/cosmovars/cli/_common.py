"""Helpers shared by the commands: opening stores, arguments, reports and formats."""

from __future__ import annotations

import argparse
import json
import re
import sys
import warnings
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cosmovars.errors import CosmovarsError
from cosmovars.model import ErrorInfo, Parameter, Ref, ResolvedValue
from cosmovars.overlay import (
    CommitReport,
    Diff,
    ParameterSpace,
    Strict,
    Track,
)
from cosmovars.semantics import compatible, current_semantics
from cosmovars.store import Store

OK, IN_ERROR, CANNOT_RUN, CONFLICTS = 0, 1, 2, 3


_REVISION = re.compile(r"r([0-9]+)")


_STRICT: dict[str, Strict] = {"cycles": "cycles", "true": True, "false": False}


class _CannotRunError(Exception):
    """The command cannot run; the message goes to stderr with exit code 2."""


def _actions(cmd: argparse.ArgumentParser) -> argparse._SubParsersAction[Any]:
    return cmd.add_subparsers(dest="action", metavar="<action>", required=True)


def _add_store(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("store", help="path of the store (a *.cvstore directory or a *.sqlite3 file)")


def _add_message(cmd: argparse.ArgumentParser, *, author: bool = True) -> None:
    cmd.add_argument("-m", "--message", default="", help="message of the revision")
    if author:
        cmd.add_argument("--author", default="", help="author of the revision (default: none)")


def _add_on_conflict(cmd: argparse.ArgumentParser, meaning: str) -> None:
    cmd.add_argument(
        "--on-conflict",
        choices=["fail", "ours", "theirs"],
        default="fail",
        help=f"what wins where both sides changed the same parameter: {meaning} "
        "(default: fail, exit 3 listing the conflicts)",
    )


def _add_strict(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--strict",
        choices=list(_STRICT),
        help="reject new cycles (cycles), any new error (true) or none (false); "
        "default: the policy of the store",
    )


def _add_track(cmd: argparse.ArgumentParser, what: str) -> None:
    cmd.add_argument(
        "--track",
        metavar="head|rN|TAG",
        help=f"follow the head of {what}, or pin to a revision or tag",
    )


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


def _check_writable(store: Store, path: str) -> None:
    """Refuse a write to a store pinned to a semantics that is not available, naming the
    command that adopts the current one."""
    if not compatible(store.header.semantics, current_semantics()):
        raise _CannotRunError(
            f"{path} is pinned to a semantics that is not available: it takes no writes "
            f"until it adopts the current one with 'cosmovars adopt-semantics {path}'"
        )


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


def _commit(store: Store, run: Callable[[], CommitReport]) -> int:
    """Run an operation that publishes a revision and print its report: the revision,
    every value of the main line that changed and the new errors; exit 1 if any value is
    in error."""
    head = store.head
    before = _resolved(store)
    report = run()
    after = _resolved(store)
    if report.revision == head:
        print("no new revision")
    else:
        print(f"r{report.revision}" + (" (rebased)" if report.rebased else ""))
    _print_changes(before, after, report.new_errors)
    return _exit_code(after)


def _print_changes(
    before: Mapping[Ref, ResolvedValue],
    after: Mapping[Ref, ResolvedValue],
    new_errors: Mapping[str, ErrorInfo],
) -> None:
    """``value ref: before -> after`` for every value a reader sees change, then
    ``error ref: message`` for every new error."""
    for ref in sorted(before.keys() | after.keys()):
        old, new = _text(before.get(ref)), _text(after.get(ref))
        if old != new:
            print(f"value {ref}: {old} -> {new}")
    for name, error in new_errors.items():
        print(f"error {name}: {error.message}")


def _print_diff(
    diff: Diff, before: Mapping[Ref, ResolvedValue], after: Mapping[Ref, ResolvedValue]
) -> None:
    for name, (old, new) in diff.definitions.items():
        if old is None:
            print(f"added   {name}: {_definition(new)}")
        elif new is None:
            print(f"deleted {name}")
        elif _definition(old) != _definition(new):
            print(f"changed {name}: {_definition(old)} -> {_definition(new)}")
        else:
            print(f"changed {name}: {_definition(new)} (other fields)")
    for table, (old_text, new_text) in diff.tables.items():
        change = "added" if old_text is None else "deleted" if new_text is None else "described"
        print(f"table   {table}: {change}")
    for orphan in diff.orphans:
        print(f"orphan  {orphan}")
    for ref in sorted(Ref.parse(text) for text in diff.values):
        print(f"value   {ref}: {_text(before.get(ref))} -> {_text(after.get(ref))}")


def _definition(param: Parameter | None) -> str:
    """What a definition says in a line: its expression and declared unit."""
    if param is None:
        return "(none)"
    return param.expression if param.unit is None else f"{param.expression} (unit {param.unit})"


def _resolved(space: ParameterSpace) -> dict[Ref, ResolvedValue]:
    return dict(space.snapshot().by_ref())


def _entries(space: ParameterSpace) -> list[tuple[str, ResolvedValue]]:
    """Every resolved value, in reference order (root namespace first)."""
    by_ref = _resolved(space)
    return [(str(ref), by_ref[ref]) for ref in sorted(by_ref)]


def _exit_code(values: Mapping[Ref, ResolvedValue]) -> int:
    return IN_ERROR if any(e.error is not None for e in values.values()) else OK


def _point(text: str) -> int | str:
    """A revision id (``r42`` → 42) or a tag name."""
    found = _REVISION.fullmatch(text)
    return text if found is None else int(found[1])


def _revision_id(text: str) -> int:
    point = _point(text)
    if isinstance(point, str):
        raise _CannotRunError(f"{text!r} is not a revision: write it as r42")
    return point


def _track(text: str) -> Track:
    """``head``, a revision id (``r42``) or a tag name."""
    return "head" if text == "head" else _point(text)


def _strict(text: str | None) -> Strict | None:
    return None if text is None else _STRICT[text]


def _time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _first_line(text: str) -> str:
    return text.splitlines()[0] if text else ""


def _track_text(track: Track) -> str:
    return f"r{track}" if isinstance(track, int) else track


def _table(ref: str) -> str:
    """Qualified table of a reference text: everything before the last dot."""
    return ref.rpartition(".")[0]


def _text(entry: ResolvedValue | None) -> str:
    """A resolved value as a line shows it; ``(none)`` where the parameter does not exist."""
    return "(none)" if entry is None else _format(entry)


def _raw(value: object, entry: ResolvedValue | None) -> str:
    """A bare value with the unit of ``entry`` (the parameter as it resolves now)."""
    if value is None:
        return "(none)"
    text = _format_value(value)
    unit = None if entry is None else entry.unit
    return f"{text} {unit}" if unit else text


def _format(entry: ResolvedValue) -> str:
    if entry.error is not None:
        return f"error: {entry.error.message}"
    text = _format_value(entry.value)
    return f"{text} {entry.unit}" if entry.unit else text


def _format_value(value: object) -> str:
    """Integral floats without ``.0``; other floats with 15 significant digits, which hide
    the noise of binary arithmetic (``5.5107``, not ``5.510699999999999``). Files keep
    every digit; this is for reading."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    if isinstance(value, float):
        return format(value, ".15g")
    return repr(value)
