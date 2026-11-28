"""The ``sqlite`` backend: head tables, full history and compare-and-swap (ADR-0009)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from cosmovars import FormatVersionError, HeadMovedError, ModelError, ParamType, Store
from cosmovars.backends.sqlite import APPLICATION_ID, SQLiteBackend
from cosmovars.semantics import FORMAT_VERSION

pytestmark = pytest.mark.milestone("M2", step=3)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "p.sqlite3"


def query(path: Path, sql: str) -> list[Any]:
    with closing(sqlite3.connect(path)) as db:
        return db.execute(sql).fetchall()


def execute(path: Path, sql: str, *args: Any) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(sql, args)


@pytest.mark.req("REQ-TAB-005")
def test_nested_namespaces_are_stored_as_dotted_paths(path: Path) -> None:
    s = Store.open(path)
    s.create_table("aero.sub.perfil")
    s.set("aero.sub.perfil.cl", "1.2")
    assert query(path, "SELECT namespace, name FROM tables") == [("aero.sub", "perfil")]
    assert query(path, "SELECT namespace, tbl, name FROM parameters") == [
        ("aero.sub", "perfil", "cl")
    ]
    assert Store.open(path).value("aero.sub.perfil.cl") == 1.2


@pytest.mark.req("REQ-IO-001")
def test_every_field_and_table_round_trips(path: Path) -> None:
    s = Store.open(path)
    s.set_default_units(["mm"])
    s.create_table("geom", description="panel geometry")
    s.create_table("proy.mass")
    s.create_table("gone")
    s.set(
        "geom.ancho",
        "120[mm]",
        unit="mm",
        description="width",
        tags={"z", "a"},
        tolerance=("0.1[mm]", "-0.2[mm]"),
        uncertainty="0.05[mm]",
        min="100[mm]",
        max="200[mm]",
        meta={"source": "cad", "n": 3},
    )
    s.set("geom.n", "4", type=ParamType.INT)
    s.lock("geom.n")
    s.set("proy.mass.m", "2[kg]")
    s.set("gone.x", "1")
    s.delete_table("gone")
    s.rename("proy.mass.m", "masa")
    reopened = Store.open(path)
    assert reopened.tables() == ["geom", "proy.mass"]
    assert reopened.table_description("geom") == "panel geometry"
    for ref in ("geom.ancho", "geom.n", "proy.mass.masa"):
        assert reopened.parameter(ref) == s.parameter(ref)
    assert reopened.default_units() == ("mm",)
    assert reopened.head == s.head
    assert reopened.value("geom.ancho") == pytest.approx(120)


def test_every_revision_and_change_is_kept(path: Path) -> None:
    s = Store.open(path)
    s.create_table("geom")
    s.set("geom.a", "1[m]", unit="mm")
    with s.transaction("both"):
        s.set("geom.a", "2[m]", unit="mm")
        s.set("geom.b", "a * 2")
    assert query(path, "SELECT id, parent, message FROM revisions ORDER BY id") == [
        (1, None, ""),
        (2, 1, ""),
        (3, 2, "both"),
    ]
    rows = query(path, "SELECT entity, key, before, after FROM changes WHERE revision = 3")
    changes = [(e, k, b and json.loads(b), a and json.loads(a)) for e, k, b, a in rows]
    assert changes == [
        ("parameter", "geom.a", {"expression": "1[m]", "unit": "mm"},
         {"expression": "2[m]", "unit": "mm"}),
        ("parameter", "geom.b", None, {"expression": "a * 2"}),
    ]  # fmt: skip
    semantics, operations = query(path, "SELECT semantics, operations FROM revisions")[2]
    assert json.loads(semantics)["engine"] == s.header.semantics.engine
    assert [op["kind"] for op in json.loads(operations)] == ["set", "set"]


def test_header_lives_in_meta(path: Path) -> None:
    s = Store.open(path)
    meta = {key: json.loads(value) for key, value in query(path, "SELECT key, value FROM meta")}
    assert meta["format_version"] == FORMAT_VERSION
    assert meta["store_id"] == s.header.store_id
    assert meta["head"] is None
    assert "default_units" not in meta
    assert query(path, "PRAGMA application_id") == [(APPLICATION_ID,)]
    assert query(path, "PRAGMA journal_mode") == [("wal",)]


@pytest.mark.req("REQ-IO-009")
def test_two_stores_on_one_file_do_not_overwrite_each_other(path: Path) -> None:
    first, second = Store.open(path), Store.open(path)
    first.create_table("a")
    with pytest.raises(HeadMovedError):
        second.create_table("b")
    assert Store.open(path).tables() == ["a"]  # nothing of the failed write


def test_changed_on_disk(path: Path) -> None:
    backend = SQLiteBackend(path)
    assert backend.changed_on_disk()  # never loaded
    backend.load()
    assert not backend.changed_on_disk()
    Store.open(path).create_table("a")  # another writer
    assert backend.changed_on_disk()
    backend.load()
    assert not backend.changed_on_disk()
    Store(backend).create_table("b")  # its own write
    assert not backend.changed_on_disk()


def test_no_file_stays_open(path: Path) -> None:
    """One connection per operation: the store can be moved or removed (Windows)."""
    s = Store.open(path)
    s.create_table("a")
    assert sorted(p.name for p in path.parent.iterdir()) == ["p.sqlite3"]  # WAL folded back
    moved = path.with_name("q.sqlite3")
    path.rename(moved)
    assert Store.open(moved).tables() == ["a"]


@pytest.mark.parametrize("folder", ["with space", "50%", "a#b", "ñandú"])
def test_any_folder_name_works(tmp_path: Path, folder: str) -> None:
    """The ``file:`` URI escapes what SQLite would read as a query or an escape."""
    path = tmp_path / folder / "p.sqlite3"
    path.parent.mkdir()
    Store.open(path).create_table("a")
    assert sorted(p.name for p in path.parent.iterdir()) == ["p.sqlite3"]
    assert Store.open(path).tables() == ["a"]


def test_opening_creates_only_a_new_file(tmp_path: Path) -> None:
    with pytest.raises(ModelError, match="parent does not exist"):
        Store.open(tmp_path / "missing" / "p.sqlite3")
    (tmp_path / "text.sqlite3").write_text("not a database", encoding="utf-8")
    with pytest.raises(ModelError, match=r"text\.sqlite3"):
        Store.open(tmp_path / "text.sqlite3")
    with closing(sqlite3.connect(tmp_path / "other.sqlite3")) as db:
        db.execute("CREATE TABLE things (x)")
    with pytest.raises(ModelError, match="not a cosmovars store"):
        Store.open(tmp_path / "other.sqlite3")


@pytest.mark.req("REQ-SEM-004")
@pytest.mark.parametrize(("delta", "message"), [(1, "newer"), (-1, "migrate")])
def test_other_format_versions_are_rejected(path: Path, delta: int, message: str) -> None:
    Store.open(path).create_table("a")
    version = json.dumps(FORMAT_VERSION + delta)
    execute(path, "UPDATE meta SET value = ? WHERE key = 'format_version'", version)
    with pytest.raises(FormatVersionError, match=message):
        Store.open(path)


def test_damaged_rows_name_the_parameter(path: Path) -> None:
    s = Store.open(path)
    s.create_table("geom")
    s.set("geom.a", "1")
    execute(path, "UPDATE parameters SET definition = '{'")
    with pytest.raises(ModelError, match=r"p.sqlite3: parameter geom.a"):
        Store.open(path)


def test_a_failed_write_leaves_the_store_usable(path: Path) -> None:
    s = Store.open(path)
    s.create_table("geom")
    with pytest.raises(ModelError, match="cannot store as JSON"):
        s.set("geom.a", "1", meta={"bad": object()})
    assert Store.open(path).head == 1
    s.set("geom.a", "1")
    assert Store.open(path).value("geom.a") == 1
