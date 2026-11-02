"""Persistent variants (ADR-0007)."""

from __future__ import annotations

import pytest

from cosmovars import Store

pytestmark = pytest.mark.milestone("M4")


@pytest.fixture
def base(store: Store) -> Store:
    store.create_table("u")
    store.set("t.a", "1")
    store.set("t.b", "a * 10")
    store.set("u.x", "t.b + 1")
    return store


@pytest.mark.req("REQ-OVL-005")
def test_variant_spans_tables_and_sessions_can_be_saved(base: Store) -> None:
    v = base.variant("ligero")
    with v.session() as s:
        s.set("t.a", "2")
        s.set("u.x", "t.b + 2")
        s.commit()
    assert (v.value("u.x"), base.value("u.x")) == (22, 11)
    with base.session() as s:
        s.set("t.a", "5")
        saved = s.save_as_variant("pesado")
    assert saved.value("t.b") == 50
    assert sorted(base.variants()) == ["ligero", "pesado"]


@pytest.mark.req("REQ-OVL-010", "REQ-CON-005")
def test_tracking_versus_pinned_variant(base: Store) -> None:
    tracking = base.variant("track")
    pinned = base.variant("pin", track=base.head)  # type: ignore[arg-type]
    for v in (tracking, pinned):
        with v.session() as s:
            s.set("u.x", "t.b + 100")
            s.commit()
    base.set("t.a", "3")
    assert tracking.value("u.x") == 130  # re-evaluated lazily on read
    assert pinned.value("u.x") == 110


@pytest.mark.req("REQ-OVL-011")
def test_orphaned_overrides_are_kept(base: Store) -> None:
    v = base.variant("v")
    with v.session() as s:
        s.set("u.x", "0")
        s.commit()
    base.delete("u.x")
    assert v.orphans() == ["u.x"]
    assert v.value("u.x") == 0


@pytest.mark.req("REQ-OVL-012")
def test_promote(base: Store) -> None:
    v = base.variant("v")
    with v.session() as s:
        s.set("t.a", "4")
        s.commit()
    v.promote(message="adopt v")
    assert base.value("t.b") == 40


@pytest.mark.req("REQ-OVL-013")
def test_materialize_into_namespace(base: Store) -> None:
    v = base.variant("v")
    with v.session() as s:
        s.set("t.a", "4")
        s.commit()
    v.materialize("alt")
    with v.session() as s:
        s.set("t.a", "9")
        s.commit()
    assert base.value("alt.t.b") == 40  # independent from the variant
    assert base.value("t.b") == 10


@pytest.mark.req("REQ-OVL-014")
def test_variant_has_its_own_history(base: Store) -> None:
    v = base.variant("v")
    for i in (2, 3):
        with v.session() as s:
            s.set("t.a", str(i))
            s.commit()
    assert len(v.log()) == 2
