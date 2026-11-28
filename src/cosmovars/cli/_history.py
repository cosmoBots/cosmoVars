"""History commands: log, diff, revert, tag and adopt-semantics."""
# Design: ADR-0008, ADR-0016.

from __future__ import annotations

import argparse

from cosmovars.backends.base import Operation, Revision, Tag
from cosmovars.cli._common import (
    OK,
    _actions,
    _add_message,
    _add_on_conflict,
    _add_store,
    _commit,
    _exit_code,
    _first_line,
    _open,
    _point,
    _print_diff,
    _raw,
    _resolved,
    _revision_id,
    _text,
    _time,
)
from cosmovars.model import Ref
from cosmovars.overlay import (
    CommitReport,
    OnConflict,
)
from cosmovars.semantics import Semantics, current_semantics


def _log_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument(
        "--variant", help="the history of this variant (default: the main line; experimental)"
    )
    cmd.add_argument("--limit", type=int, help="only the last N revisions (default: all)")


def _diff_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("a", metavar="FROM", help="revision (rN) or tag")
    cmd.add_argument("b", metavar="TO", help="revision (rN) or tag")


def _revert_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    cmd.add_argument("revision", metavar="rN", help="the revision to undo")
    _add_on_conflict(cmd, "'ours' undoes it anyway, 'theirs' keeps what the head changed since")
    _add_message(cmd)


def _tag_arguments(cmd: argparse.ArgumentParser) -> None:
    actions = _actions(cmd)
    _add_store(actions.add_parser("list", help="list the tags"))
    create = actions.add_parser("create", help="tag a revision, or a variant as it reads now")
    _add_store(create)
    create.add_argument("name", help="name of the tag")
    target = create.add_mutually_exclusive_group()
    target.add_argument("--revision", metavar="rN", help="revision to tag (default: the head)")
    target.add_argument("--variant", help="tag this variant as it reads now (experimental)")
    _add_message(create)


def _adopt_arguments(cmd: argparse.ArgumentParser) -> None:
    _add_store(cmd)
    _add_message(cmd)


def _log(ns: argparse.Namespace) -> int:
    """One line per revision, newest first, with its operations indented below."""
    store = _open(ns.store)
    tags: dict[int, list[str]] = {}
    for tag in store.tags().values():
        if tag.variant == ns.variant:
            tags.setdefault(tag.revision, []).append(tag.name)
    if ns.variant is None:
        revisions = store.log(limit=ns.limit)
    else:
        revisions = store.variant(ns.variant).log(limit=ns.limit)
    for revision in revisions:
        print(_revision_line(revision, tags.get(revision.id, [])))
        for operation in revision.operations:
            print(f"    {_operation(operation)}")
    return OK


def _diff(ns: argparse.Namespace) -> int:
    """Definitions, tables and values that differ from ``FROM`` to ``TO``; always 0."""
    store = _open(ns.store)
    a, b = _point(ns.a), _point(ns.b)
    _print_diff(store.diff(a, b), _resolved(store.at(a)), _resolved(store.at(b)))
    return OK


def _tag_list(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    tags = list(store.tags().values())
    width = max((len(tag.name) for tag in tags), default=0)
    for tag in tags:
        print(_tag_line(tag, width))
    return OK


def _revert(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    revision = _revision_id(ns.revision)
    on_conflict: OnConflict = ns.on_conflict

    def run() -> CommitReport:
        return store.revert(revision, message=ns.message, on_conflict=on_conflict, author=ns.author)

    return _commit(store, run)


def _tag_create(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    if ns.variant is not None:
        tag = store.variant(ns.variant).tag(ns.name, message=ns.message, author=ns.author)
    else:
        revision = None if ns.revision is None else _revision_id(ns.revision)
        tag = store.tag(ns.name, revision=revision, message=ns.message, author=ns.author)
    print(_tag_line(tag, len(tag.name)))
    return OK


def _adopt_semantics(ns: argparse.Namespace) -> int:
    """Adopt the current semantics; print what changes in the head and in the tags."""
    store = _open(ns.store)
    head = store.head
    report = store.adopt_semantics(current_semantics(), message=ns.message, author=ns.author)
    if report.previous == report.semantics:
        print(f"already pinned to {_semantics(report.semantics)}: no new revision")
        return _exit_code(_resolved(store))
    print(f"r{report.revision}" if report.revision != head else "no new revision")
    print(f"semantics {_semantics(report.previous)} -> {_semantics(report.semantics)}")
    values = _resolved(store)
    for ref, (old, _) in report.changed_values.items():
        entry = values.get(Ref.parse(ref))
        print(f"value {ref}: {_raw(old, entry)} -> {_text(entry)}")
    for name, changes in report.tags.items():
        for ref, (old, new) in changes.items():
            entry = values.get(Ref.parse(ref))
            print(f"tag {name}: {ref}: {_raw(old, entry)} -> {_raw(new, entry)}")
    return _exit_code(values)


def _revision_line(revision: Revision, tags: list[str]) -> str:
    parts = [f"r{revision.id}"]
    if revision.base is not None:
        parts.append(f"over r{revision.base}")
    parts += [_time(revision.timestamp), revision.author or "-"]
    if revision.message:
        parts.append(_first_line(revision.message))
    if tags:
        parts.append(f"[{', '.join(sorted(tags))}]")
    return "  ".join(parts)


def _operation(operation: Operation) -> str:
    text = f"{operation.kind.value} {operation.target}".rstrip()
    to = operation.detail.get("to")
    return text if to is None else f"{text} -> {to}"


def _tag_line(tag: Tag, width: int) -> str:
    where = f"r{tag.revision}"
    if tag.variant is not None:
        where = f"{tag.variant} {where} over r{tag.base}"
    parts = [tag.name.ljust(width), where, _time(tag.created), tag.author or "-"]
    if tag.message:
        parts.append(_first_line(tag.message))
    return "  ".join(parts)


def _semantics(semantics: Semantics) -> str:
    return f"(engine {semantics.engine}, {semantics.constants}, units {semantics.units})"
