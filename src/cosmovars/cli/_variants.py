"""``cosmovars variant …``: persistent variants (ADR-0007)."""

from __future__ import annotations

import argparse

from cosmovars.cli._common import (
    OK,
    _actions,
    _add_message,
    _add_on_conflict,
    _add_store,
    _add_strict,
    _add_track,
    _CannotRunError,
    _commit,
    _exit_code,
    _open,
    _print_changes,
    _print_diff,
    _resolved,
    _strict,
    _track,
    _track_text,
)
from cosmovars.overlay import (
    CommitReport,
    OnConflict,
    Variant,
)


def _variant_arguments(cmd: argparse.ArgumentParser) -> None:
    actions = _actions(cmd)
    listing = actions.add_parser("list", help="list the variants")
    _add_store(listing)
    listing.add_argument("--archived", action="store_true", help="include archived ones")
    create = actions.add_parser("create", help="create a variant")
    _add_store(create)
    create.add_argument("name", help="name of the variant")
    _add_track(create, "the main line (default: head)")
    _add_message(create)
    diff = actions.add_parser("diff", help="what a variant changes over its base")
    _add_store(diff)
    diff.add_argument("name", help="name of the variant")
    reset = actions.add_parser("reset", help="drop an override: follow the base again")
    _add_store(reset)
    reset.add_argument("name", help="name of the variant")
    reset.add_argument("ref", nargs="?", help="parameter whose override to drop")
    reset.add_argument("--table", help="table whose override to drop (instead of a parameter)")
    promote = actions.add_parser("promote", help="apply a variant to the main line")
    _add_store(promote)
    promote.add_argument("name", help="name of the variant")
    _add_on_conflict(promote, "'ours' is the variant, 'theirs' the main line")
    _add_strict(promote)
    _add_message(promote)
    materialize = actions.add_parser(
        "materialize", help="copy the tables a variant affects into a new namespace"
    )
    _add_store(materialize)
    materialize.add_argument("name", help="name of the variant")
    materialize.add_argument("namespace", help="new namespace for the copies")
    _add_strict(materialize)
    _add_message(materialize)
    archive = actions.add_parser("archive", help="make a variant read-only and hide it")
    _add_store(archive)
    archive.add_argument("name", help="name of the variant")


def _variant_list(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    for name in store.variants(archived=ns.archived):
        print(_variant_line(store.variant(name)))
    return OK


def _variant_diff(ns: argparse.Namespace) -> int:
    """What the variant changes over the revision of the main line it reads; always 0."""
    store = _open(ns.store)
    variant = store.variant(ns.name)
    base = variant.base_revision
    before = {} if base is None else _resolved(store if base == store.head else store.at(base))
    _print_diff(variant.diff(), before, _resolved(variant))
    return OK


def _variant_create(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    track = "head" if ns.track is None else _track(ns.track)
    variant = store.create_variant(ns.name, track=track, message=ns.message, author=ns.author)
    print(_variant_line(variant))
    return OK


def _variant_reset(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    variant = store.variant(ns.name)
    if (ns.ref is None) == (ns.table is None):
        raise _CannotRunError("give either a parameter or --table")
    before = _resolved(variant)
    if ns.ref is not None:
        variant.reset(ns.ref)
    else:
        variant.reset_table(ns.table)
    after = _resolved(variant)
    print(f"{variant.name} r{variant.head}")
    _print_changes(before, after, {})
    return _exit_code(after)


def _variant_promote(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    variant = store.variant(ns.name)
    on_conflict: OnConflict = ns.on_conflict

    def run() -> CommitReport:
        return variant.promote(
            ns.message, on_conflict=on_conflict, strict=_strict(ns.strict), author=ns.author
        )

    return _commit(store, run)


def _variant_materialize(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    variant = store.variant(ns.name)

    def run() -> CommitReport:
        return variant.materialize(
            ns.namespace, message=ns.message, strict=_strict(ns.strict), author=ns.author
        )

    return _commit(store, run)


def _variant_archive(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    variant = store.variant(ns.name)
    variant.archive()
    print(f"{variant.name} archived")
    return OK


def _variant_line(variant: Variant) -> str:
    base = variant.base_revision
    parts = [
        variant.name,
        f"track {_track_text(variant.track)}",
        "over -" if base is None else f"over r{base}",
        "head -" if variant.head is None else f"head r{variant.head}",
    ]
    if variant.archived:
        parts.append("archived")
    return "  ".join(parts)
