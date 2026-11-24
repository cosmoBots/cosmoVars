"""Persistence backends and their compare-and-swap contract (ADR-0009, ADR-0016)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from cosmovars import (
    FormatVersionError,
    HeadMovedError,
    ModelError,
    SemanticsUnavailableWarning,
    Store,
)
from cosmovars.backends import Backend, Change, Entity, Revision
from cosmovars.backends.jsonfile import JsonFileBackend
from cosmovars.backends.memory import MemoryBackend
from cosmovars.backends.sqlite import SQLiteBackend
from cosmovars.semantics import ENGINE_SEMANTICS, FORMAT_VERSION, current_semantics

pytestmark = pytest.mark.milestone("M2")

BACKENDS: dict[str, Callable[[Path], Backend]] = {
    "memory": lambda _: MemoryBackend(),
    "jsonfile": lambda tmp: JsonFileBackend(tmp / "p.cvstore"),
    "sqlite": lambda tmp: SQLiteBackend(tmp / "p.sqlite3"),
}
#: Steps of M2 (docs/roadmap.md): ``jsonfile`` in step 1, ``sqlite`` in step 3. The
#: in-memory backend waits for M4: its ``load()`` of a store with history.
STEP_1 = pytest.mark.milestone("M2", step=1)
STEP_3 = pytest.mark.milestone("M2", step=3)
M4 = pytest.mark.milestone("M4")
ALL = [
    pytest.param("memory", marks=M4),
    pytest.param("jsonfile", marks=STEP_1),
    pytest.param("sqlite", marks=STEP_3),
]
PERSISTENT = [pytest.param("jsonfile", marks=STEP_1), pytest.param("sqlite", marks=STEP_3)]


def revision(id: int, parent: int | None) -> Revision:
    return Revision(id, parent, "test", datetime.now(UTC), "", current_semantics(),
                    [Change(Entity.TABLE, ((), f"t{id}"), None, "")])  # fmt: skip


def open_store(kind: str, tmp: Path) -> Store:
    return Store.open(tmp / ("p.sqlite3" if kind == "sqlite" else "p.cvstore"))


@pytest.mark.req("REQ-IO-009")
@pytest.mark.parametrize("kind", ALL)
def test_compare_and_swap_rejects_stale_head(kind: str, tmp_path: Path) -> None:
    backend = BACKENDS[kind](tmp_path)
    head = backend.load().head
    backend.append_revision(head, revision(1, head))
    with pytest.raises(HeadMovedError):
        backend.append_revision(head, revision(2, head))
    assert backend.load().head == 1


@pytest.mark.req("REQ-IO-001")
@pytest.mark.parametrize("kind", PERSISTENT)
def test_store_round_trip(kind: str, tmp_path: Path) -> None:
    s = open_store(kind, tmp_path)
    s.create_table("proy.geom")
    s.set("proy.geom.ancho", "120[mm]", unit="mm", tags={"geom"})
    reopened = open_store(kind, tmp_path)
    assert reopened.parameter("proy.geom.ancho") == s.parameter("proy.geom.ancho")
    assert reopened.value("proy.geom.ancho") == pytest.approx(120)


@STEP_1
@pytest.mark.req("REQ-IO-002")
def test_json_layout_is_one_file_per_table(tmp_path: Path) -> None:
    s = open_store("jsonfile", tmp_path)
    s.create_table("a")
    s.create_table("ns.b")
    root = tmp_path / "p.cvstore"
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*.json"))
    assert files == ["store.json", "tables/a.json", "tables/ns/b.json"]
    text = (root / "tables" / "a.json").read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert "\n  " in text  # indented, diff-friendly


@STEP_1
@pytest.mark.req("REQ-IO-009")
def test_jsonfile_detects_external_edits(tmp_path: Path) -> None:
    backend = JsonFileBackend(tmp_path / "p.cvstore")
    backend.append_revision(None, revision(1, None))
    head = backend.load().head
    assert head == 1
    table = next((tmp_path / "p.cvstore" / "tables").glob("*.json"))
    table.write_text(table.read_text(encoding="utf-8") + "\n", encoding="utf-8")  # git pull
    with pytest.raises(HeadMovedError):
        backend.append_revision(head, revision(2, head))
    assert backend.read(1).head == 1
    with pytest.raises(ModelError):
        backend.read(0)


@STEP_3
@pytest.mark.req("REQ-IO-007")
def test_sqlite_write_is_transactional(tmp_path: Path) -> None:
    backend = SQLiteBackend(tmp_path / "p.sqlite3")
    bad = Revision(1, None, "test", datetime.now(UTC), "", current_semantics(),
                   [Change(Entity.SETTING, "broken", None, object())])  # fmt: skip
    with pytest.raises(Exception):  # noqa: B017, PT011 - any serialisation failure
        backend.append_revision(None, bad)
    assert backend.load().head is None
    assert SQLiteBackend(tmp_path / "p.sqlite3").load().head is None  # nothing persisted


@pytest.mark.req("REQ-SEM-001")
@pytest.mark.parametrize("kind", PERSISTENT)
def test_header_is_written(kind: str, tmp_path: Path) -> None:
    s = open_store(kind, tmp_path)
    header = open_store(kind, tmp_path).header
    assert header == s.header
    assert header.format_version == FORMAT_VERSION
    assert header.semantics.engine == ENGINE_SEMANTICS
    assert header.written_by.startswith("cosmovars ")


@STEP_1
@pytest.mark.req("REQ-SEM-004")
def test_newer_format_is_rejected(tmp_path: Path) -> None:
    open_store("jsonfile", tmp_path).create_table("a")
    header_file = tmp_path / "p.cvstore" / "store.json"
    data = json.loads(header_file.read_text(encoding="utf-8"))
    data["format_version"] = FORMAT_VERSION + 1
    header_file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(FormatVersionError):
        open_store("jsonfile", tmp_path).tables()


@STEP_3
@pytest.mark.req("REQ-SEM-005")
def test_store_keeps_its_pinned_semantics(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A newer engine reads ``ENGINE_SEMANTICS`` at call time (``current_semantics``)."""
    open_store("sqlite", tmp_path).create_table("a")
    monkeypatch.setattr("cosmovars.semantics.ENGINE_SEMANTICS", ENGINE_SEMANTICS + 1)
    assert current_semantics().engine == ENGINE_SEMANTICS + 1  # the patch is effective
    with pytest.warns(SemanticsUnavailableWarning):
        store = open_store("sqlite", tmp_path)
    assert store.header.semantics.engine == ENGINE_SEMANTICS
