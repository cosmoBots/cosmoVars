"""Mounting shared stores (ADR-0015)."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from cosmovars import (
    ConflictError,
    LockedParameterError,
    ModelError,
    Origin,
    Store,
)
from cosmovars import io as cvio
from cosmovars.backends import Entity, OperationKind
from cosmovars.model import Ref

pytestmark = pytest.mark.milestone("M4", step=8)
HOSTS = ["host.sqlite3", "host.cvstore"]


@pytest.fixture
def corp(tmp_path: Path) -> Store:
    s = Store.open(tmp_path / "corp.sqlite3")
    with s.transaction("seed"):
        s.create_table("mat")
        s.set("mat.rho_al", "2700[kg/m**3]", unit="kg/m**3")
        s.set("mat.g", "9.81[m/s**2]", unit="m/s**2", locked=True)
        s.create_table("parts.beam")
        s.set("parts.beam.mass", "root.mat.rho_al * 2[m**3]", unit="kg")
    s.tag("v1")
    return s


@pytest.fixture
def host(store: Store, corp: Store) -> Store:
    store.mount("corp", corp, track="v1")
    store.set("t.m", "root.corp.mat.rho_al * 1[m**3]", unit="kg")
    return store


def last_changes(store: Store) -> list[tuple[Entity, object]]:
    return [(c.entity, c.key) for c in store.backend.revisions()[-1].changes]


# --- mounting and reading ----------------------------------------------------------------
@pytest.mark.req("REQ-STO-002")
def test_mount_is_pinned_and_read_only(host: Store, corp: Store) -> None:
    corp.set("mat.rho_al", "2800[kg/m**3]")
    assert host.value("t.m") == pytest.approx(2700)
    assert host.value("corp.mat.rho_al") == pytest.approx(2700)
    refused: list[Callable[[], object]] = [
        lambda: host.create_table("corp.extra"),
        lambda: host.create_table("corp"),
        lambda: host.delete_table("corp.mat"),
        lambda: host.rename_table("corp.mat", "other"),
        lambda: host.set_table_description("corp.mat", "x"),
        lambda: host.set("corp.mat.new", "1"),
        lambda: host.delete("corp.mat.rho_al"),
        lambda: host.rename("corp.mat.rho_al", "rho"),
        lambda: host.lock("corp.mat.rho_al"),
        lambda: host.unlock("corp.mat.g"),
        lambda: host.set("corp.mat.rho_al", "1[kg/m**3]", locked=True),
    ]
    for action in refused:
        with pytest.raises(ModelError):
            action()


@pytest.mark.req("REQ-STO-002")
def test_mount_is_one_revision_with_its_reference_first(host: Store) -> None:
    revision = host.backend.revisions()[-2]  # the one before t.m
    assert [op.kind for op in revision.operations] == [OperationKind.MOUNT]
    assert revision.operations[0].detail == {"track": "v1", "revision": "1"}
    first = revision.changes[0]
    assert (first.entity, first.key, first.before) == (Entity.MOUNT, "corp", None)
    assert first.after.track == "v1"
    assert first.after.revision == 1
    kinds = {c.entity for c in revision.changes}
    assert kinds == {Entity.MOUNT, Entity.TABLE, Entity.PARAMETER}


@pytest.mark.req("REQ-STO-002")
def test_root_inside_a_mount_is_the_root_of_the_mount(host: Store) -> None:
    host.create_table("mat")
    host.set("mat.rho_al", "1[kg/m**3]", unit="kg/m**3")
    assert host.value("corp.parts.beam.mass") == pytest.approx(5400)
    assert host.parameter("corp.parts.beam.mass").expression == "root.mat.rho_al * 2[m**3]"


@pytest.mark.req("REQ-STO-002")
def test_mounts_lists_what_each_mount_follows(host: Store, corp: Store) -> None:
    mount = host.mounts()["corp"]
    assert (mount.name, mount.track, mount.revision, mount.at) == ("corp", "v1", 1, "v1")
    assert mount.store_id == corp.header.store_id
    assert Path(mount.source) == (Path(corp.backend.path)).resolve()  # type: ignore[attr-defined]
    assert sorted(mount.definitions) == ["mat", "parts.beam"]
    assert mount.definitions["mat"].parameters["rho_al"].expression == "2700[kg/m**3]"
    assert (dict(mount.overrides), mount.orphans) == ({}, ())


@pytest.mark.req("REQ-STO-002", "REQ-STO-008")
def test_mounting_is_refused_where_it_cannot_hold(host: Store, corp: Store) -> None:
    v = corp.create_variant("v")
    v.set("mat.rho_al", "1[kg/m**3]")
    v.tag("vt")
    with pytest.raises(ModelError, match="variant"):
        host.mount("other", corp, track="vt")
    with pytest.raises(ModelError, match="no tag"):
        host.mount("other", corp, track="v9")
    with pytest.raises(ModelError, match="mounted already"):
        host.mount("corp", corp)
    with pytest.raises(ModelError, match="table or a namespace"):
        host.mount("t", corp)
    with pytest.raises(ModelError, match="itself"):
        host.mount("me", host)
    with pytest.raises(ModelError, match="no revision"):
        host.mount("empty", Store())
    with pytest.raises(ModelError, match="no store"):
        host.mount("lost", Path("nowhere.sqlite3"))
    with pytest.raises(ModelError), host.transaction():
        host.mount("other", corp)


@pytest.mark.req("REQ-STO-008")
def test_single_level_mounts(host: Store) -> None:
    outer = Store()
    with pytest.raises(ModelError, match="do not nest"):
        outer.mount("host", host)


# --- following the source ---------------------------------------------------------------
@pytest.mark.req("REQ-STO-003", "REQ-CON-005")
def test_mount_can_track_head(store: Store, corp: Store) -> None:
    store.mount("corp", corp, track="head")
    assert store.snapshot()["corp.mat.rho_al"].origin == Origin("corp", "r1")
    corp.set("mat.rho_al", "2800[kg/m**3]")
    assert store.value("corp.mat.rho_al") == pytest.approx(2700)  # never moves on a read
    store.update_mount("corp")
    assert store.value("corp.mat.rho_al") == pytest.approx(2800)
    mount = store.mounts()["corp"]
    assert (mount.track, mount.revision, mount.at) == ("head", 2, "r2")


@pytest.mark.req("REQ-STO-003")
def test_updating_a_pinned_mount_without_track_changes_nothing(host: Store, corp: Store) -> None:
    corp.set("mat.rho_al", "2800[kg/m**3]")
    head = host.head
    report = host.update_mount("corp")
    assert (host.head, report.revision, report.changed_values) == (head, head, {})


@pytest.mark.req("REQ-STO-004")
def test_updating_a_mount_is_an_explicit_commit(host: Store, corp: Store) -> None:
    corp.set("mat.rho_al", "2800[kg/m**3]")
    corp.tag("v2")
    head = host.head
    report = host.update_mount("corp", track="v2", message="corp v2")
    assert host.head == report.revision == (head or 0) + 1
    assert report.changed_values["t.m"][1] == pytest.approx(2800)
    assert "corp.parts.beam.mass" in report.changed_values
    revision = host.backend.revisions()[-1]
    assert revision.message == "corp v2"
    assert revision.operations[0].kind is OperationKind.UPDATE_MOUNT
    assert last_changes(host)[:2] == [
        (Entity.MOUNT, "corp"),
        (Entity.PARAMETER, Ref(("corp",), "mat", "rho_al")),
    ]


# --- overrides ----------------------------------------------------------------------------
@pytest.mark.req("REQ-STO-006", "REQ-STO-007")
def test_local_overrides_except_locked(host: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    with pytest.raises(LockedParameterError):
        host.set("corp.mat.g", "10[m/s**2]")
    snap = host.snapshot()
    assert snap["corp.mat.rho_al"].origin == Origin("corp", "v1", override=True)
    assert snap["corp.mat.g"].origin == Origin("corp", "v1")
    assert snap["corp.parts.beam.mass"].origin == Origin("corp", "v1")
    assert snap["corp.parts.beam.mass"].value == pytest.approx(5300)
    assert str(snap["corp.mat.rho_al"].origin) == "corp@v1+local"
    assert snap["t.m"].origin is None
    assert list(host.mounts()["corp"].overrides) == ["mat.rho_al"]
    assert last_changes(host) == [(Entity.OVERRIDE, Ref(("corp",), "mat", "rho_al"))]


@pytest.mark.req("REQ-STO-006")
def test_an_override_equal_to_the_source_is_none(host: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    host.set("corp.mat.rho_al", "2700[kg/m**3]")
    assert host.mounts()["corp"].overrides == {}
    assert host.snapshot()["corp.mat.rho_al"].origin == Origin("corp", "v1")


@pytest.mark.req("REQ-STO-006")
def test_reset_releases_an_override(host: Store) -> None:
    with pytest.raises(ModelError, match="does not override"):
        host.reset("corp.mat.rho_al")
    with pytest.raises(ModelError, match="not a mounted"):
        host.reset("t.m")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    host.reset("corp.mat.rho_al")
    assert host.value("t.m") == pytest.approx(2700)
    assert host.mounts()["corp"].overrides == {}
    assert host.backend.revisions()[-1].operations[0].kind is OperationKind.RESET


@pytest.mark.req("REQ-STO-006")
def test_update_keeps_overrides_the_source_did_not_change(host: Store, corp: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    corp.set("parts.beam.mass", "root.mat.rho_al * 3[m**3]")
    host.update_mount("corp", track="head")
    assert host.value("corp.mat.rho_al") == pytest.approx(2650)
    assert host.value("corp.parts.beam.mass") == pytest.approx(7950)


@pytest.mark.req("REQ-STO-006")
def test_update_releases_an_override_the_source_now_has(host: Store, corp: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    corp.set("mat.rho_al", "2650[kg/m**3]")
    host.update_mount("corp", track="head")
    assert host.mounts()["corp"].overrides == {}


@pytest.mark.req("REQ-STO-006")
@pytest.mark.parametrize(("on_conflict", "expected"), [("ours", 2650), ("theirs", 2800)])
def test_update_with_conflicting_overrides(
    host: Store, corp: Store, on_conflict: str, expected: float
) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    corp.set("mat.rho_al", "2800[kg/m**3]")
    head = host.head
    with pytest.raises(ConflictError):
        host.update_mount("corp", track="head")
    assert host.head == head
    host.update_mount("corp", track="head", on_conflict=on_conflict)  # type: ignore[arg-type]
    assert host.value("corp.mat.rho_al") == pytest.approx(expected)
    assert bool(host.mounts()["corp"].overrides) == (on_conflict == "ours")


@pytest.mark.req("REQ-STO-006")
def test_update_with_an_override_the_source_locked(host: Store, corp: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    corp.lock("mat.rho_al")
    with pytest.raises(LockedParameterError):
        host.update_mount("corp", track="head", on_conflict="ours")
    host.update_mount("corp", track="head", on_conflict="theirs")
    assert host.value("corp.mat.rho_al") == pytest.approx(2700)
    with pytest.raises(LockedParameterError):
        host.set("corp.mat.rho_al", "2650[kg/m**3]")


@pytest.mark.req("REQ-STO-006", "REQ-STO-007")
def test_orphan_overrides(host: Store, corp: Store) -> None:
    with corp.transaction():
        corp.create_table("extra")
        corp.set("extra.x", "1")
    host.update_mount("corp", track="head")
    host.set("corp.extra.x", "2")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    with corp.transaction():
        corp.delete_table("extra")
        corp.set("parts.beam.mass", "4[kg]")
        corp.delete("mat.rho_al")
    host.update_mount("corp")
    mount = host.mounts()["corp"]
    assert mount.orphans == ("extra.x", "mat.rho_al")
    assert "extra" not in mount.definitions
    assert host.value("corp.extra.x") == 2
    assert host.snapshot()["corp.extra.x"].origin == Origin("corp", "r3", override=True)
    assert "corp.extra" in host.tables()
    host.reset("corp.extra.x")
    assert "corp.extra" not in host.tables()
    host.reset("corp.mat.rho_al")
    with pytest.raises(ModelError):
        host.parameter("corp.mat.rho_al")


# --- persistence and history --------------------------------------------------------------
@pytest.mark.req("REQ-STO-005", "REQ-STO-007")
@pytest.mark.parametrize("name", HOSTS)
def test_host_works_without_the_source(tmp_path: Path, corp: Store, name: str) -> None:
    host = Store.open(tmp_path / name)
    host.create_table("t")
    host.mount("corp", corp, track="v1")
    host.set("t.m", "root.corp.mat.rho_al * 1[m**3]", unit="kg")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    (tmp_path / "corp.sqlite3").unlink()
    reopened = Store.open(tmp_path / name)
    assert reopened.value("t.m") == pytest.approx(2650)
    assert reopened.value("corp.parts.beam.mass") == pytest.approx(5300)
    assert reopened.snapshot()["corp.mat.rho_al"].origin == Origin("corp", "v1", override=True)
    assert reopened.mounts() == host.mounts()
    assert reopened.mounts()["corp"].source == "corp.sqlite3"
    with pytest.raises(ModelError, match="no store"):
        reopened.update_mount("corp")


def test_jsonfile_keeps_a_mount_in_one_file(tmp_path: Path, corp: Store) -> None:
    host = Store.open(tmp_path / "host.cvstore")
    host.mount("corp", corp, track="v1")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    assert not (tmp_path / "host.cvstore" / "tables" / "corp").exists()
    data = json.loads((tmp_path / "host.cvstore" / "mounts" / "corp.json").read_text("utf-8"))
    assert (data["source"], data["track"], data["revision"]) == ("corp.sqlite3", "v1", 1)
    assert data["store_id"] == corp.header.store_id
    assert sorted(data["tables"]) == ["mat", "parts.beam"]
    assert data["tables"]["mat"]["parameters"]["rho_al"]["expression"] == "2700[kg/m**3]"
    assert data["overrides"]["mat.rho_al"]["expression"] == "2650[kg/m**3]"


def test_a_jsonfile_source_is_followed_or_pinned_to_a_tag(tmp_path: Path) -> None:
    """Revision ids of a jsonfile store are local to each working copy: a mount of one
    follows its head or a tag, and without ``track`` it follows the head."""
    lib = Store.open(tmp_path / "lib.cvstore")
    lib.create_table("mat")
    lib.set("mat.rho", "2700")
    lib.tag("v1")
    lib.set("mat.rho", "2800")
    host = Store()
    with pytest.raises(ModelError, match="local to each working copy"):
        host.mount("now", lib, track=lib.head)
    host.mount("now", lib)
    host.mount("old", lib, track="v1")
    assert {name: m.track for name, m in host.mounts().items()} == {"now": "head", "old": "v1"}
    assert (host.value("now.mat.rho"), host.value("old.mat.rho")) == (2800, 2700)
    lib.set("mat.rho", "2900")
    host.update_mount("now")
    assert host.value("now.mat.rho") == 2900


def test_sqlite_rebuilds_mounts_from_history(tmp_path: Path, corp: Store) -> None:
    host = Store.open(tmp_path / "host.sqlite3")
    host.create_table("t")
    host.mount("corp", corp, track="head")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    corp.set("mat.rho_al", "2650[kg/m**3]")
    host.update_mount("corp")
    old = host.at(3)
    assert old.value("corp.mat.rho_al") == pytest.approx(2650)
    assert old.snapshot()["corp.mat.rho_al"].origin == Origin("corp", "r1", override=True)
    assert host.at(1).tables() == ["t"]
    assert host.at(4).snapshot()["corp.mat.rho_al"].origin == Origin("corp", "r2")


@pytest.mark.req("REQ-STO-007")
@pytest.mark.parametrize("name", HOSTS)
def test_tags_freeze_the_origin(tmp_path: Path, corp: Store, name: str) -> None:
    host = Store.open(tmp_path / name)
    host.mount("corp", corp, track="v1")
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    host.tag("h1")
    values = Store.open(tmp_path / name).tags()["h1"].values
    assert values[Ref(("corp",), "mat", "rho_al")].origin == Origin("corp", "v1", override=True)
    assert values[Ref(("corp",), "mat", "g")].origin == Origin("corp", "v1")


def test_update_mount_from_a_moved_source(tmp_path: Path, corp: Store) -> None:
    host = Store.open(tmp_path / "host.sqlite3")
    host.mount("corp", corp, track="head")
    (tmp_path / "lib").mkdir()
    (tmp_path / "corp.sqlite3").rename(tmp_path / "lib" / "corp.sqlite3")
    other = Store.open(tmp_path / "other.sqlite3")
    other.create_table("mat")
    with pytest.raises(ModelError, match="not the store mounted"):
        host.update_mount("corp", source=tmp_path / "other.sqlite3")
    host.update_mount("corp", source=tmp_path / "lib" / "corp.sqlite3")
    assert host.mounts()["corp"].source == "lib/corp.sqlite3"


def test_revert(host: Store) -> None:
    mounted = host.head - 1  # type: ignore[operator]
    with pytest.raises(ModelError, match="update_mount"):
        host.revert(mounted)
    host.set("corp.mat.rho_al", "2650[kg/m**3]")
    host.revert(host.head)  # type: ignore[arg-type]
    assert host.value("t.m") == pytest.approx(2700)
    assert host.mounts()["corp"].overrides == {}


# --- sessions, variants and formats -------------------------------------------------------
@pytest.mark.req("REQ-STO-006")
def test_sessions_override_mounted_parameters(host: Store) -> None:
    session = host.session()
    session.set("corp.mat.rho_al", "2650[kg/m**3]")
    assert session.value("t.m") == pytest.approx(2650)
    assert host.value("t.m") == pytest.approx(2700)
    with pytest.raises(ModelError):
        session.delete("corp.mat.rho_al")
    session.commit()
    assert list(host.mounts()["corp"].overrides) == ["mat.rho_al"]
    assert host.snapshot()["corp.mat.rho_al"].origin == Origin("corp", "v1", override=True)


def test_variants_override_mounted_parameters_and_materialize_them(host: Store) -> None:
    v = host.create_variant("light")
    v.set("corp.mat.rho_al", "2600[kg/m**3]")
    assert v.value("t.m") == pytest.approx(2600)
    assert host.value("t.m") == pytest.approx(2700)
    assert host.mounts()["corp"].overrides == {}
    v.materialize("alt")
    assert host.value("alt.corp.parts.beam.mass") == pytest.approx(5200)
    assert host.value("alt.t.m") == pytest.approx(2600)
    beam = host.parameter("alt.corp.parts.beam.mass")
    assert beam.expression == "root.alt.corp.mat.rho_al * 2[m**3]"
    with pytest.raises(ModelError, match="exists"):
        v.materialize("corp")


def test_definitions_exports_leave_mounts_out(host: Store, tmp_path: Path) -> None:
    path = tmp_path / "defs.json"
    cvio.export(host, path)
    assert list(json.loads(path.read_text("utf-8"))["tables"]) == ["t"]
    cvio.export(host, path, mode="values")
    assert sorted(json.loads(path.read_text("utf-8"))["tables"]) == [
        "corp.mat",
        "corp.parts.beam",
        "t",
    ]
    cvio.export(host, path, tables=["corp.mat"])
    data = json.loads(path.read_text("utf-8"))
    data["tables"]["corp.mat"]["parameters"]["rho_al"]["expression"] = "2650[kg/m**3]"
    path.write_text(json.dumps(data), encoding="utf-8")
    cvio.import_(host, path)
    assert list(host.mounts()["corp"].overrides) == ["mat.rho_al"]
