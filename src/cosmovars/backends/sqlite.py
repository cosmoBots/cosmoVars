"""SQLite backend: the current definitions plus the full history in one file (ADR-0009).

Default backend of the service, and of library users who want history without git.

Tables:

- ``meta(key, value)``: the header (ADR-0016), ``head`` and ``default_units``, each value
  as JSON, with the same fields as the ``store.json`` of a jsonfile store.
- ``tables(namespace, name, description)`` and ``parameters(namespace, tbl, name,
  definition)``: the definitions at the head, so loading never replays the history.
  ``namespace`` is the path with dots (``'aero.sub'``), ``''`` for the root;
  ``definition`` is the canonical JSON of a jsonfile parameter.
- ``revisions`` and ``changes``: every revision and its changes (``before``/``after`` as
  JSON).
- ``tags(name, revision, variant, base, tag)``: each tag as JSON, with its frozen
  values. ``revision`` is a revision of the main line or, with ``variant``, of that
  variant, over ``base``; the definitions are rebuilt from the history.
- ``variants(name, variant)``: each variant as JSON (track, head, overlay), with its
  history in ``variant_revisions`` and ``variant_changes``, shaped like the main line's.
- ``mounts(name, mount)``: each mount at the head as JSON (source, store id, track,
  revision and the host's overrides); its copy of the source is in ``tables`` and
  ``parameters``, under the namespace of the mount (ADR-0015).
- ``checkpoints(revision, state)``: full definitions, as JSON (``{"tables": {qualified
  name: jsonfile table}, "default_units", "mounts"}``), written when the changes since the last one
  reach ``CHECKPOINT_MIN_CHANGES`` or the number of parameters, whichever is larger.
  ``read()`` starts from the closest of the checkpoint before the revision and the head,
  so it replays about one state's worth of changes at most (REQ-VER-008).

One connection per operation, closed at its end, so no file stays open between writes.
WAL mode. Compare-and-swap (ADR-0009): ``BEGIN IMMEDIATE`` → read head → compare →
insert → update head → ``COMMIT``; anything that fails rolls the whole revision back.

Keep the file on a local volume, never on NFS/SMB: SQLite's locks are not reliable there.
``sqlite3`` and ``json`` are imported when a store is used, not with ``cosmovars``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cosmovars._version import __version__
from cosmovars.backends.base import (
    CHECKPOINT_MIN_CHANGES,
    Change,
    Entity,
    MountState,
    Operation,
    OperationKind,
    Revision,
    StoreState,
    TableKey,
    Tag,
    VariantRecord,
    apply_changes,
    archived_error,
    tag_state,
)
from cosmovars.backends.jsonfile import (
    header_from_json,
    header_to_json,
    loads,
    mount_ref_from_json,
    mount_ref_to_json,
    parameter_from_json,
    parameter_to_json,
    semantics_from_json,
    semantics_to_json,
    state_from_json,
    state_to_json,
    tag_from_json,
    tag_to_json,
    variant_from_json,
    variant_to_json,
)
from cosmovars.errors import HeadMovedError, ModelError
from cosmovars.model import NamespacePath, Parameter, Ref, Table, qualified_table, split_table
from cosmovars.semantics import StoreHeader

if TYPE_CHECKING:
    import sqlite3

#: Larger than any revision id, for "up to the head" in queries.
_NO_LIMIT = 2**62

#: ``PRAGMA application_id`` of cosmovars stores ("cvar" in ASCII).
APPLICATION_ID = 0x63766172

#: Seconds a connection waits for another writer before giving up.
BUSY_TIMEOUT = 5.0

_SCHEMA = """
CREATE TABLE meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE tables (
    namespace TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    PRIMARY KEY (namespace, name)
);
CREATE TABLE parameters (
    namespace TEXT NOT NULL,
    tbl TEXT NOT NULL,
    name TEXT NOT NULL,
    definition TEXT NOT NULL,
    PRIMARY KEY (namespace, tbl, name)
);
CREATE TABLE revisions (
    id INTEGER PRIMARY KEY,
    parent INTEGER,
    author TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    message TEXT NOT NULL,
    semantics TEXT NOT NULL,
    operations TEXT NOT NULL
);
CREATE TABLE changes (
    revision INTEGER NOT NULL REFERENCES revisions (id),
    seq INTEGER NOT NULL,
    entity TEXT NOT NULL,
    key TEXT NOT NULL,
    before TEXT,
    after TEXT,
    PRIMARY KEY (revision, seq)
);
CREATE TABLE mounts (
    name TEXT PRIMARY KEY,
    mount TEXT NOT NULL
);
CREATE TABLE checkpoints (
    revision INTEGER PRIMARY KEY REFERENCES revisions (id),
    state TEXT NOT NULL
);
CREATE TABLE tags (
    name TEXT PRIMARY KEY COLLATE NOCASE,
    revision INTEGER NOT NULL,
    variant TEXT REFERENCES variants (name),
    base INTEGER REFERENCES revisions (id),
    tag TEXT NOT NULL
);
CREATE TABLE variants (
    name TEXT PRIMARY KEY COLLATE NOCASE,
    variant TEXT NOT NULL
);
CREATE TABLE variant_revisions (
    variant TEXT NOT NULL REFERENCES variants (name),
    id INTEGER NOT NULL,
    parent INTEGER,
    author TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    message TEXT NOT NULL,
    semantics TEXT NOT NULL,
    operations TEXT NOT NULL,
    base INTEGER,
    PRIMARY KEY (variant, id)
);
CREATE TABLE variant_changes (
    variant TEXT NOT NULL REFERENCES variants (name),
    revision INTEGER NOT NULL,
    seq INTEGER NOT NULL,
    entity TEXT NOT NULL,
    key TEXT NOT NULL,
    before TEXT,
    after TEXT,
    PRIMARY KEY (variant, revision, seq)
);
"""


class SQLiteBackend:
    """A store in one SQLite file.

    Opening a path that does not exist creates the store (header, empty head); its parent
    directory must exist. A file that is not a cosmovars store is refused.
    """

    keeps_history = True

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._seen: tuple[str, int | None] | None = None  # (store_id, head) last loaded/written

    # --- reading ----------------------------------------------------------------------
    def load(self) -> StoreState:
        """Read the header and the definitions at the head, creating the store if needed."""
        if not self.path.exists():
            self._create()
        with self._connect() as db:
            db.execute("BEGIN")  # one consistent read
            header, head, default_units = self._header(db)
            tables = self._head_tables(db)
            mounts = self._head_mounts(db)
            db.execute("COMMIT")
        self._seen = (header.store_id, head)
        return StoreState(header, head, tables, default_units, mounts)

    def _head_mounts(self, db: sqlite3.Connection) -> dict[str, MountState]:
        return {
            name: _mount_from_text(text, f"{self.path.name}: mount {name!r}")
            for name, text in db.execute("SELECT name, mount FROM mounts ORDER BY name")
        }

    def _head_tables(self, db: sqlite3.Connection) -> dict[TableKey, Table]:
        descriptions = {
            _key(ns, name): description
            for ns, name, description in db.execute(
                "SELECT namespace, name, description FROM tables"
            )
        }
        params: dict[TableKey, dict[str, Parameter]] = {key: {} for key in descriptions}
        for ns, tbl, name, definition in db.execute(
            "SELECT namespace, tbl, name, definition FROM parameters ORDER BY namespace, tbl, name"
        ):
            key = _key(ns, tbl)
            where = f"{self.path.name}: parameter {Ref(key[0], key[1], name)}"
            if key not in params:
                raise ModelError(f"{where}: its table does not exist")
            params[key][name] = parameter_from_json(name, loads(definition, where), where)
        return {
            key: Table(key[1], key[0], descriptions[key], params[key])
            for key in sorted(descriptions)
        }

    def changed_on_disk(self) -> bool:
        """Whether another writer committed since this backend last loaded or wrote.

        Every write goes through :meth:`append_revision`, which moves the head, so comparing
        the head (and the store id, in case the file was replaced) is enough.
        """
        if self._seen is None or not self.path.is_file():
            return True
        try:
            with self._connect() as db:
                header, head, _ = self._header(db)
        except (ModelError, OSError):
            return True
        return (header.store_id, head) != self._seen

    def revisions(self, since: int | None = None, until: int | None = None) -> Sequence[Revision]:
        """History in ``(since, until]``, oldest first, with the changes of each revision."""
        last = until if until is not None else _NO_LIMIT
        with self._connect() as db:
            db.execute("BEGIN")  # one consistent read
            rows = db.execute(
                "SELECT id, parent, author, timestamp, message, semantics, operations "
                "FROM revisions WHERE id > ? AND id <= ? ORDER BY id",
                (since or 0, last),
            ).fetchall()
            changes = self._changes(db, since or 0, last)
            db.execute("COMMIT")
        return tuple(self._revision(row, changes.get(row[0], [])) for row in rows)

    def read(self, revision: int) -> StoreState:
        """Definitions at ``revision``, from the closest full state: the checkpoint before
        it (or the empty store) moved forward, or the head moved back, whichever has fewer
        changes in between."""
        with self._connect() as db:
            db.execute("BEGIN")  # one consistent read
            header, head, default_units = self._header(db)
            if head is None or not 1 <= revision <= head:
                db.execute("COMMIT")
                raise ModelError(f"no revision r{revision}")
            start = db.execute(
                "SELECT COALESCE(MAX(revision), 0) FROM checkpoints WHERE revision <= ?",
                (revision,),
            ).fetchone()[0]
            if _count_changes(db, revision, head) <= _count_changes(db, start, revision):
                tables, mounts = self._head_tables(db), self._head_mounts(db)
                state = StoreState(header, head, tables, default_units, mounts)
                by_revision = self._changes(db, revision, head)
                forward = False
            else:
                state = StoreState(header, None, {})
                if start:
                    text = db.execute(
                        "SELECT state FROM checkpoints WHERE revision = ?", (start,)
                    ).fetchone()[0]
                    state = self._checkpoint(header, start, text)
                by_revision = self._changes(db, start, revision)
                forward = True
            (text,) = db.execute(
                "SELECT semantics FROM revisions WHERE id = ?", (revision,)
            ).fetchone()
            db.execute("COMMIT")
        changes = [c for rev in sorted(by_revision) for c in by_revision[rev]]
        state = apply_changes(state, changes, revision, reverse=not forward)[0]
        where = f"{self.path.name}: r{revision} semantics"
        semantics = semantics_from_json(loads(text, where), where)
        header = dataclasses.replace(state.header, semantics=semantics)
        return dataclasses.replace(state, header=header)

    def _changes(self, db: sqlite3.Connection, after: int, until: int) -> dict[int, list[Change]]:
        """The changes of the revisions in ``(after, until]``, by revision, in order."""
        found: dict[int, list[Change]] = {}
        for rev, entity, key, before, after_value in db.execute(
            "SELECT revision, entity, key, before, after FROM changes "
            "WHERE revision > ? AND revision <= ? ORDER BY revision, seq",
            (after, until),
        ):
            where = f"{self.path.name}: r{rev} {key}"
            change = _change_from_row(entity, key, before, after_value, where)
            found.setdefault(rev, []).append(change)
        return found

    def _revision(self, row: tuple[Any, ...], changes: list[Change]) -> Revision:
        rev, parent, author, timestamp, message, semantics, operations, *base = row
        where = f"{self.path.name}: r{rev}"
        sem = loads(semantics, where)
        return Revision(
            id=rev,
            parent=parent,
            author=author,
            timestamp=datetime.fromisoformat(timestamp),
            message=message,
            semantics=semantics_from_json(sem, f"{where}: semantics"),
            changes=tuple(changes),
            operations=tuple(
                Operation(OperationKind(op["kind"]), op["target"], op["detail"])
                for op in loads(operations, where)
            ),
            base=base[0] if base else None,
        )

    def _checkpoint(self, header: StoreHeader, revision: int, text: str) -> StoreState:
        where = f"{self.path.name}: checkpoint r{revision}"
        return state_from_json(header, revision, loads(text, where), where)

    # --- writing ----------------------------------------------------------------------
    def append_revision(self, expected_head: int | None, revision: Revision) -> None:
        """Compare-and-swap: write ``revision`` and move the head, or write nothing."""
        # Serialise everything first: a value JSON cannot hold fails before the database
        # is touched.
        row, rows = _revision_rows(revision)
        if not self.path.exists():
            self._create()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                header, current, default_units = self._header(db)
                if current != expected_head:
                    raise HeadMovedError(expected_head, current)
                db.execute("INSERT INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?)", row)
                for seq, (change, (key, before, after)) in enumerate(
                    zip(revision.changes, rows, strict=True)
                ):
                    db.execute(
                        "INSERT INTO changes VALUES (?, ?, ?, ?, ?, ?)",
                        (revision.id, seq, change.entity.value, key, before, after),
                    )
                    default_units = _apply(db, change, default_units)
                header = StoreHeader(
                    format_version=header.format_version,
                    semantics=revision.semantics,
                    store_id=header.store_id,
                    written_by=f"cosmovars {__version__}",
                )
                if _checkpoint_due(db):
                    tables, mounts = self._head_tables(db), self._head_mounts(db)
                    state = StoreState(header, revision.id, tables, default_units, mounts)
                    db.execute(
                        "INSERT INTO checkpoints VALUES (?, ?)",
                        (revision.id, _dumps(state_to_json(state))),
                    )
                _write_meta(db, header, revision.id, default_units)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        self._seen = (header.store_id, revision.id)

    # --- tags -------------------------------------------------------------------------
    def save_tag(self, tag: Tag) -> None:
        """Insert a new tag; one of the same name, ignoring case, raises ModelError."""
        import sqlite3

        text = _dumps(tag_to_json(tag))
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = db.execute("SELECT name FROM tags WHERE name = ?", (tag.name,)).fetchone()
                if found:
                    raise ModelError(f"tag {found[0]!r} exists")
                if tag.variant is None:
                    _check_revision(db, tag.revision)
                else:
                    found = db.execute(
                        "SELECT 1 FROM variant_revisions WHERE variant = ? AND id = ?",
                        (tag.variant, tag.revision),
                    ).fetchone()
                    if not found:
                        raise ModelError(f"no revision r{tag.revision} of variant {tag.variant!r}")
                    if tag.base is not None:
                        _check_revision(db, tag.base)
                db.execute(
                    "INSERT INTO tags VALUES (?, ?, ?, ?, ?)",
                    (tag.name, tag.revision, tag.variant, tag.base, text),
                )
                db.execute("COMMIT")
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK")
                raise ModelError(f"tag {tag.name!r} exists") from None
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def tags(self) -> Mapping[str, Tag]:
        """All tags by name."""
        with self._connect() as db:
            rows = db.execute("SELECT name, tag FROM tags ORDER BY name").fetchall()
        where = self.path.name
        return {
            name: tag_from_json(
                name, loads(text, f"{where}: tag {name!r}"), f"{where}: tag {name!r}"
            )
            for name, text in rows
        }

    def read_tag(self, name: str) -> StoreState:
        """Definitions of the tag ``name``, rebuilt from the history."""
        tag = self.tags().get(name)
        if tag is None:
            raise ModelError(f"no tag {name!r}")
        return tag_state(self, tag)

    # --- variants ---------------------------------------------------------------------
    def create_variant(self, variant: VariantRecord, revision: Revision | None = None) -> None:
        """Insert a new variant with its first ``revision``, if any, in one transaction;
        one of the same name, ignoring case, raises ModelError."""
        import sqlite3

        text = _dumps(variant_to_json(variant))
        rows = None if revision is None else _revision_rows(revision)
        if not self.path.exists():
            self._create()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                try:
                    db.execute("INSERT INTO variants VALUES (?, ?)", (variant.name, text))
                except sqlite3.IntegrityError:
                    (found,) = db.execute(
                        "SELECT name FROM variants WHERE name = ?", (variant.name,)
                    ).fetchone()
                    raise ModelError(f"variant {found!r} exists") from None
                if revision is not None:
                    assert rows is not None
                    _insert_variant_revision(db, variant.name, revision, *rows)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def variants(self) -> Mapping[str, VariantRecord]:
        """All variants by name."""
        with self._connect() as db:
            rows = db.execute("SELECT name, variant FROM variants ORDER BY name").fetchall()
        return {name: self._variant_from_row(name, text) for name, text in rows}

    def _variant_from_row(self, name: str, text: str) -> VariantRecord:
        where = f"{self.path.name}: variant {name!r}"
        return variant_from_json(name, loads(text, where), where)

    def append_variant_revision(
        self, name: str, expected_head: int | None, revision: Revision
    ) -> None:
        """Compare-and-swap on the variant's head: write ``revision`` with its changes and
        the overlay they leave, or write nothing."""
        row, rows = _revision_rows(revision)
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = db.execute(
                    "SELECT name, variant FROM variants WHERE name = ?", (name,)
                ).fetchone()
                if found is None or found[0] != name:
                    raise ModelError(f"no variant {name!r}")
                variant = self._variant_from_row(name, found[1])
                if variant.archived:
                    raise archived_error(name)
                if variant.head != expected_head:
                    raise HeadMovedError(expected_head, variant.head)
                _insert_variant_revision(db, name, revision, row, rows)
                updated = dataclasses.replace(
                    variant,
                    head=revision.id,
                    overlay=variant.overlay.with_changes(revision.changes),
                )
                db.execute(
                    "UPDATE variants SET variant = ? WHERE name = ?",
                    (_dumps(variant_to_json(updated)), name),
                )
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def archive_variant(self, name: str) -> None:
        """Mark the variant ``name`` archived, in one transaction."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                found = db.execute(
                    "SELECT name, variant FROM variants WHERE name = ?", (name,)
                ).fetchone()
                if found is None or found[0] != name:
                    raise ModelError(f"no variant {name!r}")
                variant = dataclasses.replace(self._variant_from_row(name, found[1]), archived=True)
                db.execute(
                    "UPDATE variants SET variant = ? WHERE name = ?",
                    (_dumps(variant_to_json(variant)), name),
                )
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def variant_revisions(
        self, name: str, since: int | None = None, until: int | None = None
    ) -> Sequence[Revision]:
        """History of the variant ``name`` in ``(since, until]``, oldest first."""
        last = until if until is not None else _NO_LIMIT
        with self._connect() as db:
            db.execute("BEGIN")  # one consistent read
            if db.execute("SELECT 1 FROM variants WHERE name = ?", (name,)).fetchone() is None:
                db.execute("COMMIT")
                raise ModelError(f"no variant {name!r}")
            rows = db.execute(
                "SELECT id, parent, author, timestamp, message, semantics, operations, base "
                "FROM variant_revisions WHERE variant = ? AND id > ? AND id <= ? ORDER BY id",
                (name, since or 0, last),
            ).fetchall()
            changes: dict[int, list[Change]] = {}
            for rev, entity, key, before, after in db.execute(
                "SELECT revision, entity, key, before, after FROM variant_changes "
                "WHERE variant = ? AND revision > ? AND revision <= ? ORDER BY revision, seq",
                (name, since or 0, last),
            ):
                where = f"{self.path.name}: variant {name!r} r{rev} {key}"
                changes.setdefault(rev, []).append(
                    _change_from_row(entity, key, before, after, where)
                )
            db.execute("COMMIT")
        return tuple(self._revision(row, changes.get(row[0], [])) for row in rows)

    # --- the file ---------------------------------------------------------------------
    def _create(self) -> None:
        if not self.path.parent.is_dir():
            raise ModelError(f"cannot create the store {self.path}: its parent does not exist")
        with self._connect(create=True) as db:
            db.execute("PRAGMA journal_mode = WAL")  # persistent: stored in the file
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'meta'").fetchone():
                db.execute("ROLLBACK")  # another process created it meanwhile
                return
            db.execute(f"PRAGMA application_id = {APPLICATION_ID}")
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    db.execute(statement)
            _write_meta(db, StoreHeader(), None, ())
            db.execute("COMMIT")

    @contextmanager
    def _connect(self, *, create: bool = False) -> Iterator[sqlite3.Connection]:
        """A connection in autocommit mode (transactions are explicit), always closed."""
        import sqlite3

        uri = f"{_file_uri(self.path)}?mode={'rwc' if create else 'rw'}"
        try:
            db = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT, isolation_level=None)
        except sqlite3.Error as exc:
            raise ModelError(f"cannot open the store {self.path}: {exc}") from None
        try:
            yield db
        except sqlite3.DatabaseError as exc:  # not a database, corrupt, locked too long
            raise ModelError(f"{self.path}: {exc}") from None
        finally:
            db.close()

    def _header(self, db: sqlite3.Connection) -> tuple[StoreHeader, int | None, tuple[str, ...]]:
        import sqlite3

        where = f"{self.path.name}: meta"
        try:
            rows = db.execute("SELECT key, value FROM meta").fetchall()
        except sqlite3.OperationalError:  # no meta table
            raise ModelError(f"{self.path} is not a cosmovars store") from None
        meta = {key: loads(value, where) for key, value in rows}
        header, default_units = header_from_json(meta, where, extra=frozenset({"head"}))
        head = meta.get("head")
        if head is not None and (not isinstance(head, int) or isinstance(head, bool) or head < 1):
            raise ModelError(f"{where}: head must be a positive integer or null")
        return header, head, default_units


# --- applying a revision --------------------------------------------------------------
def _revision_rows(
    revision: Revision,
) -> tuple[tuple[Any, ...], list[tuple[str, str | None, str | None]]]:
    """A revision as stored: its row in ``revisions`` (id to operations) and the ``key``,
    ``before`` and ``after`` of each change. Serialising everything before touching the
    database makes a value JSON cannot hold fail with nothing written."""
    rows = [_change_row(change) for change in revision.changes]
    operations = [
        {"kind": op.kind.value, "target": op.target, "detail": dict(op.detail)}
        for op in revision.operations
    ]
    row = (
        revision.id,
        revision.parent,
        revision.author,
        revision.timestamp.isoformat(),
        revision.message,
        _dumps(semantics_to_json(revision.semantics)),
        _dumps(operations),
    )
    return row, rows


def _check_revision(db: sqlite3.Connection, revision: int) -> None:
    """Raise :class:`~cosmovars.errors.ModelError` if the main line lacks ``revision``."""
    if not db.execute("SELECT 1 FROM revisions WHERE id = ?", (revision,)).fetchone():
        raise ModelError(f"no revision r{revision}")


def _insert_variant_revision(
    db: sqlite3.Connection,
    name: str,
    revision: Revision,
    row: tuple[Any, ...],
    rows: list[tuple[str, str | None, str | None]],
) -> None:
    """Write a revision of the variant ``name`` and its changes, as given by
    :func:`_revision_rows`."""
    db.execute(
        "INSERT INTO variant_revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (name, *row, revision.base),
    )
    db.executemany(
        "INSERT INTO variant_changes VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (name, revision.id, seq, change.entity.value, *stored)
            for seq, (change, stored) in enumerate(zip(revision.changes, rows, strict=True))
        ],
    )


def _change_row(change: Change) -> tuple[str, str | None, str | None]:
    """``key``, ``before`` and ``after`` of a change as stored in ``changes``."""
    if change.entity is Entity.PARAMETER:
        key = str(change.key)
        values: list[Any] = [
            None if p is None else parameter_to_json(p) for p in (change.before, change.after)
        ]
    elif change.entity is Entity.TABLE:
        assert isinstance(change.key, tuple)
        key = qualified_table(change.key)
        values = [change.before, change.after]
    elif change.entity is Entity.SETTING and change.key == "default_units":
        key = change.key
        values = [None if v is None else list(v) for v in (change.before, change.after)]
    elif change.entity is Entity.SETTING and change.key == "semantics":
        key = change.key
        values = [
            None if v is None else semantics_to_json(v) for v in (change.before, change.after)
        ]
    elif change.entity is Entity.OVERRIDE and isinstance(change.key, Ref):
        # The kind is stored in ``before``: "aero.alas" may name a table or a parameter.
        # A variant only releases overrides (``after`` is null); a mount also sets them
        # (ADR-0015).
        key = str(change.key)
        old, new = (None if p is None else parameter_to_json(p)
                    for p in (change.before, change.after))  # fmt: skip
        values = [
            {"kind": "parameter", "definition": old},
            None if new is None else {"kind": "parameter", "definition": new},
        ]
    elif change.entity is Entity.MOUNT:
        key = str(change.key)
        values = [
            None if v is None else mount_ref_to_json(v) for v in (change.before, change.after)
        ]
    elif change.entity is Entity.OVERRIDE:
        assert isinstance(change.key, tuple)
        key = qualified_table(change.key)
        values = [{"kind": "table", "description": change.before}, None]
    else:
        raise ModelError(f"the sqlite backend cannot store {change.entity} {change.key!r}")
    before, after = (None if v is None else _dumps(v) for v in values)
    return key, before, after


def _count_changes(db: sqlite3.Connection, after: int, until: int) -> int:
    """Number of changes of the revisions in ``(after, until]``."""
    found: int = db.execute(
        "SELECT COUNT(*) FROM changes WHERE revision > ? AND revision <= ?", (after, until)
    ).fetchone()[0]
    return found


def _checkpoint_due(db: sqlite3.Connection) -> bool:
    """Whether the changes since the last checkpoint call for a new one (with the changes
    of the revision being written already inserted)."""
    last = db.execute("SELECT COALESCE(MAX(revision), 0) FROM checkpoints").fetchone()[0]
    since = _count_changes(db, last, _NO_LIMIT)
    if since < CHECKPOINT_MIN_CHANGES:
        return False
    params: int = db.execute("SELECT COUNT(*) FROM parameters").fetchone()[0]
    return since >= params


def _change_from_row(
    entity: str, key: str, before: str | None, after: str | None, where: str
) -> Change:
    """A change as stored in ``changes`` (the inverse of :func:`_change_row`)."""
    kind = Entity(entity)
    values = [None if v is None else loads(v, where) for v in (before, after)]
    if kind is Entity.PARAMETER:
        ref = Ref.parse(key)
        params = [None if v is None else parameter_from_json(ref.name, v, where) for v in values]
        return Change(kind, ref, params[0], params[1])
    if kind is Entity.TABLE:
        return Change(kind, split_table(key), values[0], values[1])
    if kind is Entity.OVERRIDE:
        before = values[0]
        if not isinstance(before, dict) or before.get("kind") not in ("parameter", "table"):
            raise ModelError(f"{where}: an override is of a parameter or of a table")
        if before["kind"] == "table":
            return Change(kind, split_table(key), before.get("description"), None)
        ref = Ref.parse(key)
        sides = []
        for side in values:
            definition = side.get("definition") if isinstance(side, dict) else None
            sides.append(
                None if definition is None else parameter_from_json(ref.name, definition, where)
            )
        return Change(kind, ref, sides[0], sides[1])
    if kind is Entity.MOUNT:
        refs = [None if v is None else mount_ref_from_json(_dict(v, where), where) for v in values]
        return Change(kind, key, refs[0], refs[1])
    if key == "semantics":
        sems = [None if v is None else semantics_from_json(v, where) for v in values]
        return Change(kind, key, sems[0], sems[1])
    return Change(kind, key, *(None if v is None else tuple(v) for v in values))


def _apply(
    db: sqlite3.Connection, change: Change, default_units: tuple[str, ...]
) -> tuple[str, ...]:
    """Bring the head tables up to ``change``; returns the default units after it."""
    if change.entity is Entity.PARAMETER:
        ref = change.key
        assert isinstance(ref, Ref)
        where = (_column(ref.path), ref.table, ref.name)
        if change.after is None:
            db.execute("DELETE FROM parameters WHERE namespace = ? AND tbl = ? AND name = ?", where)
        else:
            db.execute(
                "INSERT OR REPLACE INTO parameters VALUES (?, ?, ?, ?)",
                (*where, _dumps(parameter_to_json(change.after))),
            )
    elif change.entity is Entity.TABLE:
        assert isinstance(change.key, tuple)
        namespace, name = _column(change.key[0]), change.key[1]
        if change.after is None:
            db.execute("DELETE FROM parameters WHERE namespace = ? AND tbl = ?", (namespace, name))
            db.execute("DELETE FROM tables WHERE namespace = ? AND name = ?", (namespace, name))
        else:
            db.execute(
                "INSERT OR REPLACE INTO tables VALUES (?, ?, ?)", (namespace, name, change.after)
            )
    elif change.entity is Entity.MOUNT:
        name = str(change.key)
        if change.after is None:
            db.execute("DELETE FROM mounts WHERE name = ?", (name,))
        else:
            found = db.execute("SELECT mount FROM mounts WHERE name = ?", (name,)).fetchone()
            overrides = {} if found is None else _mount_from_text(found[0], name).overrides
            db.execute(
                "INSERT OR REPLACE INTO mounts VALUES (?, ?)",
                (name, _mount_text(MountState(change.after, overrides))),
            )
    elif change.entity is Entity.OVERRIDE:
        ref = change.key
        assert isinstance(ref, Ref)
        name = ref.path[0]
        found = db.execute("SELECT mount FROM mounts WHERE name = ?", (name,)).fetchone()
        if found is None:
            raise ModelError(f"an override of {ref} without the mount {name!r}")
        mount = _mount_from_text(found[0], name)
        overrides = dict(mount.overrides)
        if change.after is None:
            overrides.pop(ref, None)
        else:
            overrides[ref] = change.after
        db.execute(
            "UPDATE mounts SET mount = ? WHERE name = ?",
            (_mount_text(MountState(mount.ref, overrides)), name),
        )
    elif change.key == "default_units":  # _change_row already refused anything else
        default_units = tuple(change.after)
    return default_units


def _mount_text(mount: MountState) -> str:
    """A mount as stored in ``mounts``: its reference and the host's overrides."""
    overrides = {str(ref): parameter_to_json(p) for ref, p in sorted(mount.overrides.items())}
    return _dumps({**mount_ref_to_json(mount.ref), "overrides": overrides})


def _mount_from_text(text: str, where: str) -> MountState:
    """The inverse of :func:`_mount_text`."""
    data = _dict(loads(text, where), where)
    overrides = {}
    for key, definition in _dict(data.get("overrides", {}), where).items():
        ref = Ref.parse(key)
        overrides[ref] = parameter_from_json(ref.name, definition, where)
    return MountState(mount_ref_from_json(data, where), overrides)


def _dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModelError(f"{where}: must be a JSON object")
    return value


def _write_meta(
    db: sqlite3.Connection, header: StoreHeader, head: int | None, default_units: Sequence[str]
) -> None:
    data = {**header_to_json(header, default_units), "head": head}
    db.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?, ?)",
        [(key, _dumps(value)) for key, value in data.items()],
    )
    if "default_units" not in data:
        db.execute("DELETE FROM meta WHERE key = 'default_units'")


def _dumps(data: Any) -> str:
    """Compact JSON with sorted keys: the same text for the same value."""
    import json  # only when writing, not with ``import cosmovars``

    try:
        return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except TypeError as exc:
        raise ModelError(f"cannot store as JSON: {exc}") from None


def _file_uri(path: Path) -> str:
    """The ``file:`` URI of ``path`` for :func:`sqlite3.connect`.

    Not :meth:`Path.as_uri`: since Python 3.14 it imports ``urllib.request`` (http,
    email, ssl…), some 50 modules to open a file. SQLite decodes ``%HH`` and ends the
    path at ``?`` or ``#``, so only those three characters need escaping.
    """
    text = path.resolve().as_posix()
    for char, escaped in (("%", "%25"), ("?", "%3F"), ("#", "%23")):
        text = text.replace(char, escaped)
    return f"file:{text}" if text.startswith("/") else f"file:/{text}"  # Windows: C:/…


def _key(namespace: str, name: str) -> TableKey:
    return (tuple(namespace.split(".")) if namespace else (), name)


def _column(path: NamespacePath) -> str:
    """A namespace path as stored in the ``namespace`` columns."""
    return ".".join(path)
