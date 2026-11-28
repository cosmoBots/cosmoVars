"""``cosmovars mount …``: shared stores mounted as namespaces."""
# Design: ADR-0015.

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
    _commit,
    _exit_code,
    _open,
    _print_changes,
    _resolved,
    _strict,
    _text,
    _track,
    _track_text,
)
from cosmovars.model import Ref
from cosmovars.mounts import Mount
from cosmovars.overlay import (
    CommitReport,
    OnConflict,
)


def _mount_arguments(cmd: argparse.ArgumentParser) -> None:
    actions = _actions(cmd)
    _add_store(actions.add_parser("list", help="list the mounts and their overrides"))
    add = actions.add_parser("add", help="mount a store as a read-only namespace")
    _add_store(add)
    add.add_argument("name", help="namespace of the mount")
    add.add_argument("source", help="path of the store to mount")
    _add_track(add, "the source (default: pin to its head now)")
    _add_message(add)
    update = actions.add_parser("update", help="move a mount, reporting what changes")
    _add_store(update)
    update.add_argument("name", help="namespace of the mount")
    _add_track(update, "the source (default: keep; 'head' moves to its last revision)")
    update.add_argument("--source", help="read the source from this path (it moved)")
    _add_on_conflict(update, "'ours' keeps the local override, 'theirs' takes the new source")
    _add_strict(update)
    _add_message(update)
    reset = actions.add_parser("reset", help="release the override of a mounted parameter")
    _add_store(reset)
    reset.add_argument("ref", help="the mounted parameter, e.g. parts.motor.kv")


def _mount_list(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    values = _resolved(store)
    for mount in store.mounts().values():
        print(_mount_line(mount))
        for key in sorted({*mount.overrides, *mount.orphans}, key=Ref.parse):
            ref = Ref.parse(f"{mount.name}.{key}")
            kind = "orphan" if key in mount.orphans else "override"
            print(f"    {kind} {ref} = {_text(values.get(ref))}")
    return OK


def _mount_add(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    track = None if ns.track is None else _track(ns.track)
    mount = store.mount(ns.name, ns.source, track=track, message=ns.message, author=ns.author)
    print(f"r{store.head}")
    print(_mount_line(mount))
    return _exit_code(_resolved(store))


def _mount_update(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    track = None if ns.track is None else _track(ns.track)
    on_conflict: OnConflict = ns.on_conflict

    def run() -> CommitReport:
        return store.update_mount(
            ns.name,
            track=track,
            source=ns.source,
            on_conflict=on_conflict,
            strict=_strict(ns.strict),
            message=ns.message,
            author=ns.author,
        )

    return _commit(store, run)


def _mount_reset(ns: argparse.Namespace) -> int:
    store = _open(ns.store)
    before = _resolved(store)
    store.reset(ns.ref)
    after = _resolved(store)
    print(f"r{store.head}")
    _print_changes(before, after, {})
    return _exit_code(after)


def _mount_line(mount: Mount) -> str:
    return "  ".join(
        [
            mount.name,
            mount.source or "-",
            f"track {_track_text(mount.track)}",
            f"r{mount.revision}",
            f"overrides {len(set(mount.overrides) - set(mount.orphans))}",
            f"orphans {len(mount.orphans)}",
        ]
    )
