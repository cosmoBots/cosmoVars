"""Evaluation semantics and reproducibility (ADR-0016).

Only the current semantics is available, so a newer cosmovars is simulated by patching
it after the store is written: ``ENGINE_SEMANTICS``, or a constant of the catalogue, which
changes values and the fingerprint of the unit registry.
"""

from __future__ import annotations

import dataclasses
import warnings
from pathlib import Path

import pytest

from cosmovars import ModelError, SemanticsUnavailableWarning, Store, current_semantics
from cosmovars.backends import Entity
from cosmovars.semantics import ENGINE_SEMANTICS
from cosmovars.units import native

pytestmark = pytest.mark.milestone("M4", step=3)

PERSISTENT = ["p.sqlite3", "p.cvstore"]
G0 = native.CONSTANTS["g0"]


def newer_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cosmovars whose engine semantics is newer: values do not change."""
    monkeypatch.setattr("cosmovars.semantics.ENGINE_SEMANTICS", ENGINE_SEMANTICS + 1)


def newer_constants(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cosmovars with another value of ``const.g0``: values and the fingerprint change."""
    monkeypatch.setitem(native.CONSTANTS, "g0", (10.0, G0[1]))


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
    assert semantics.units == native.create().fingerprint()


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
