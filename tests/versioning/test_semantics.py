"""Evaluation semantics and reproducibility (ADR-0016).

Only the current semantics is available, so a newer cosmovars is simulated by patching
it after the store is written: ``ENGINE_EDITION``, or a constant of the catalogue, which
changes values and the fingerprint of the unit registry.
"""

from __future__ import annotations

import dataclasses
import json
import warnings
from pathlib import Path

import pytest

from cosmovars import (
    ModelError,
    SemanticsUnavailableWarning,
    Store,
    StrictCommitError,
    current_semantics,
    semantics,
)
from cosmovars.backends import Entity
from cosmovars.units import native
from tests import support

pytestmark = pytest.mark.milestone("M4", step=3)

PERSISTENT = ["p.sqlite3", "p.cvstore"]
G0 = native.CONSTANTS["g0"]


def newer_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cosmovars whose engine edition is newer and not compatible: values do not change
    here, but the store is pinned to an edition it does not declare."""
    support.newer_engine(monkeypatch)


def newer_constants(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cosmovars with another edition of constants, where ``const.g0`` changes."""
    monkeypatch.setitem(native.CONSTANTS, "g0", (10.0, G0[1]))
    monkeypatch.setattr("cosmovars.semantics.CONSTANTS_EDITION", "cosmovars-test")


def create(path: Path) -> Store:
    """A new store at ``path`` with an empty table ``t`` (r1)."""
    store = Store.open(path)
    store.create_table("t")
    return store


def reopen(path: Path) -> Store:
    """Open a store pinned to a semantics that is not available."""
    with pytest.warns(SemanticsUnavailableWarning, match="not available"):
        return Store.open(path)


def open_quietly(path: Path) -> Store:
    """Open a store, failing on any warning."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return Store.open(path)


@pytest.mark.req("REQ-SEM-001")
@pytest.mark.parametrize("name", PERSISTENT)
def test_header_holds_the_complete_semantics(tmp_path: Path, name: str) -> None:
    assert Store().header.semantics == current_semantics()
    Store.open(tmp_path / name)
    semantics = open_quietly(tmp_path / name).header.semantics
    assert semantics == current_semantics()
    assert "unset" not in (semantics.constants, semantics.units)
    assert (semantics.engine, semantics.units, semantics.constants) == (1, 3, "cosmovars-1")


@pytest.mark.req("REQ-SEM-006")
@pytest.mark.parametrize("name", PERSISTENT)
def test_adopting_new_semantics_is_an_explicit_commit(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / name
    create(path).set("t.a", "1")
    old = open_quietly(path).header.semantics
    newer_engine(monkeypatch)
    store = reopen(path)
    head = store.head
    report = store.adopt_semantics(current_semantics(), message="adopt engine 2")
    assert store.head == report.revision != head
    assert store.header.semantics == current_semantics() == report.semantics
    assert report.previous == old
    assert report.changed_values == {}
    assert open_quietly(path).header.semantics == current_semantics()
    if name.endswith(".sqlite3"):
        last = store.log()[0]
        assert last.message == "adopt engine 2"
        assert last.semantics == current_semantics()
        assert [(c.entity, c.key, c.before, c.after) for c in last.changes] == [
            (Entity.SETTING, "semantics", old, current_semantics())
        ]


@pytest.mark.req("REQ-SEM-007")
def test_unavailable_semantics_warns_and_checks_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    first = create(path)
    first.set("t.g", "const.g0")
    first.set("t.b", "2[m]")
    first.tag("v1")
    newer_constants(monkeypatch)
    store = reopen(path)
    assert store.value("t.g") == 10.0  # evaluated with the current semantics
    assert store.at("v1").value("t.g") == G0[0]  # frozen: no warning, not evaluated
    report = store.adopt_semantics(current_semantics())
    assert report.changed_values == {}  # the store already showed the current values
    assert report.tags == {"v1": {"t.g": (G0[0], 10.0)}}


@pytest.mark.req("REQ-SEM-007")
def test_unavailable_semantics_takes_no_writes_until_adopted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    create(path).set("t.a", "1")
    newer_engine(monkeypatch)
    store = reopen(path)
    with pytest.raises(ModelError, match="adopt_semantics"):
        store.set("t.a", "2")
    session = store.session()
    session.set("t.a", "3")
    with pytest.raises(ModelError, match="adopt_semantics"):
        session.commit()
    assert store.head == 2
    assert store.value("t.a") == 1
    assert store.tag("v1").semantics == current_semantics()  # what computed its values
    store.adopt_semantics(current_semantics())
    store.set("t.a", "2")
    assert store.log()[0].semantics == current_semantics()


@pytest.mark.req("REQ-SEM-006")
def test_only_the_current_semantics_can_be_adopted(store: Store) -> None:
    store.set("t.a", "1")
    other = dataclasses.replace(current_semantics(), constants="CODATA-2026")
    with pytest.raises(ModelError, match="not available"):
        store.adopt_semantics(other)
    assert store.head == 2
    assert store.header.semantics == current_semantics()


@pytest.mark.req("REQ-SEM-006")
def test_adopting_the_pinned_semantics_creates_no_revision(store: Store) -> None:
    store.set("t.a", "1")
    report = store.adopt_semantics(current_semantics())
    assert report.revision == store.head == 2
    assert report.previous == report.semantics == current_semantics()
    assert report.tags == {}


def test_adopting_inside_a_transaction_is_refused(store: Store) -> None:
    with pytest.raises(ModelError, match="transaction"), store.transaction():
        store.adopt_semantics(current_semantics())


@pytest.mark.req("REQ-SEM-002")
def test_revisions_keep_their_own_semantics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reading a revision older than an adoption gives its own semantics, rebuilt from
    the head backwards or from a checkpoint forwards; it is not available, so ``at``
    warns, and a tag of it records the semantics that computed its values."""
    monkeypatch.setattr("cosmovars.backends.sqlite.CHECKPOINT_MIN_CHANGES", 1)
    path = tmp_path / "p.sqlite3"
    first = create(path)
    for n in range(3):
        first.set("t.a", str(n))
    old = first.header.semantics
    newer_engine(monkeypatch)
    store = reopen(path)
    store.adopt_semantics(current_semantics())
    for n in range(3):
        store.set("t.b", str(n))
    semantics = [store.backend.read(n).header.semantics for n in range(1, 9)]
    assert semantics == [old] * 4 + [current_semantics()] * 4
    assert [r.semantics for r in reversed(store.log())] == semantics
    with pytest.warns(SemanticsUnavailableWarning, match="r3"):
        assert store.at(3).value("t.a") == 1
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert store.at(6).value("t.b") == 0
    with pytest.warns(SemanticsUnavailableWarning):
        tag = store.tag("v3", revision=3)
    assert tag.semantics == current_semantics()


@pytest.mark.req("REQ-SEM-003")
def test_jsonfile_tags_keep_the_semantics_of_their_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.cvstore"
    first = create(path)
    first.set("t.a", "1")
    first.tag("v1")
    old = first.header.semantics
    newer_engine(monkeypatch)
    store = reopen(path)
    store.adopt_semantics(current_semantics())
    assert store.backend.read_tag("v1").header.semantics == old
    pinned = store.create_variant("x", track="v1")
    with pytest.warns(SemanticsUnavailableWarning, match="the tag 'v1'"):
        assert pinned.value("t.a") == 1


# --- editions (ADR-0016, 2026-11-26) -----------------------------------------------------
def compatible_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cosmovars whose engine edition is newer and reads the current one."""
    support.newer_engine(monkeypatch, compatible=True)


@pytest.mark.req("REQ-SEM-009")
@pytest.mark.parametrize("name", PERSISTENT)
def test_a_compatible_edition_opens_quietly_and_a_write_moves_the_header_up(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / name
    create(path).set("t.a", "1")
    old = open_quietly(path).header.semantics
    compatible_engine(monkeypatch)
    store = open_quietly(path)
    assert store.header.semantics == old  # reading changes nothing
    assert open_quietly(path).header.semantics == old
    store.set("t.a", "2")
    new = dataclasses.replace(old, engine=old.engine + 1)
    assert store.header.semantics == new == current_semantics()
    assert open_quietly(path).header.semantics == new
    if name == "p.sqlite3":  # jsonfile keeps no history
        revision = store.log()[0]
        assert revision.semantics == new
        setting = [c for c in revision.changes if c.entity is Entity.SETTING]
        assert [(c.key, c.before, c.after) for c in setting] == [("semantics", old, new)]
        store.set("t.a", "3")  # already up: no more settings
        assert all(c.entity is not Entity.SETTING for c in store.log()[0].changes)


@pytest.mark.req("REQ-SEM-009")
def test_a_failed_write_leaves_the_header_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    store = Store(strict=True)
    store.create_table("t")
    old = store.header.semantics
    compatible_engine(monkeypatch)
    with pytest.raises(StrictCommitError):
        store.set("t.a", "1 / 0")  # rejected after the header moved up in the work
    assert store.header.semantics == old
    assert store.head == 1


@pytest.mark.req("REQ-SEM-009")
def test_a_write_in_a_variant_records_the_current_semantics_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.sqlite3"
    create(path).create_variant("v")
    old = open_quietly(path).header.semantics
    compatible_engine(monkeypatch)
    store = open_quietly(path)
    store.variant("v").set("t.a", "1")
    assert store.variant("v").log()[0].semantics == current_semantics()
    assert store.header.semantics == old  # the main line moves it on its next write


@pytest.mark.req("REQ-SEM-009")
def test_compatibility_of_each_component(monkeypatch: pytest.MonkeyPatch) -> None:
    now = current_semantics()
    assert semantics.compatible(now, now)
    newer = dataclasses.replace(now, engine=now.engine + 1)
    assert not semantics.compatible(newer, now)  # written by a later cosmovars
    assert not semantics.compatible(dataclasses.replace(now, constants="other"), now)
    later = semantics.UNITS_EDITION + 1
    assert not semantics.compatible(dataclasses.replace(now, units=later), now)
    monkeypatch.setattr(semantics, "UNITS_EDITION", later)
    monkeypatch.setattr(semantics, "UNITS_COMPATIBLE", semantics.UNITS_COMPATIBLE | {later})
    assert semantics.compatible(now, current_semantics())
    own = dataclasses.replace(now, units="mine:abc")  # a unit system of the caller's own
    assert semantics.compatible(own, own)
    assert not semantics.compatible(own, dataclasses.replace(now, units="mine:def"))
    assert not semantics.compatible(own, now)
    up = semantics.upgraded(dataclasses.replace(now, constants="kept"), current_semantics())
    assert (up.units, up.constants) == (later, "kept")


@pytest.mark.req("REQ-SEM-009")
def test_a_store_of_units_edition_1_opens_quietly_and_moves_up(tmp_path: Path) -> None:
    """Editions 2 and 3 only add units (information, astronomy, levels): a store of
    edition 1 reads the same, and its first write records the current edition."""
    path = tmp_path / "p.cvstore"
    create(path).set("t.x", "2[m]")
    header_file = path / "store.json"
    data = json.loads(header_file.read_text(encoding="utf-8"))
    data["semantics"]["units"] = 1
    header_file.write_text(json.dumps(data), encoding="utf-8")
    store = open_quietly(path)
    assert store.header.semantics.units == 1
    store.set("t.size", "1[MiB]", unit="kB")
    assert store.value("t.size") == pytest.approx(1048.576)
    assert open_quietly(path).header.semantics.units == semantics.UNITS_EDITION


@pytest.mark.req("REQ-SEM-009")
def test_a_native_unit_system_given_to_a_store_has_the_native_edition() -> None:
    assert Store(units=native.create()).header.semantics == current_semantics()


@pytest.mark.req("REQ-SEM-009")
def test_a_source_of_a_compatible_edition_can_be_mounted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = create(tmp_path / "lib.sqlite3")
    source.set("t.a", "1")
    compatible_engine(monkeypatch)
    host = Store()
    host.mount("lib", tmp_path / "lib.sqlite3")
    assert host.value("lib.t.a") == 1
    other = Store()
    other.create_table("t")
    other.set("t.a", "1")
    monkeypatch.setattr("cosmovars.semantics.CONSTANTS_EDITION", "cosmovars-test")
    with pytest.raises(ModelError, match="semantics"):
        Store().mount("other", other)
