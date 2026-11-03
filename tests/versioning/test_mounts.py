"""Mounting shared stores (ADR-0015)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cosmovars import LockedParameterError, ModelError, Origin, Store

pytestmark = pytest.mark.milestone("M4")


@pytest.fixture
def corp(tmp_path: Path) -> Store:
    s = Store.open(tmp_path / "corp.sqlite3")
    s.create_table("mat")
    s.set("mat.rho_al", "2700[kg/m**3]", unit="kg/m**3")
    s.set("mat.g", "9.81", locked=True)
    s.tag("v1")
    return s


@pytest.fixture
def host(store: Store, corp: Store) -> Store:
    store.mount("corp", corp, track="v1")
    store.set("t.m", "corp.mat.rho_al * 1[m**3]", unit="kg")
    return store


@pytest.mark.req("REQ-STO-002")
def test_mount_is_pinned_and_read_only(host: Store, corp: Store) -> None:
    corp.set("mat.rho_al", "2800[kg/m**3]", unit="kg/m**3")
    assert host.value("t.m") == pytest.approx(2700)
    with pytest.raises(ModelError):
        host.create_table("corp.extra")


@pytest.mark.req("REQ-STO-003")
def test_mount_can_track_head(store: Store, corp: Store) -> None:
    store.mount("corp", corp, track="head")
    corp.set("mat.rho_al", "2800[kg/m**3]", unit="kg/m**3")
    assert store.value("corp.mat.rho_al") == pytest.approx(2800)


@pytest.mark.req("REQ-STO-004")
def test_updating_a_mount_is_an_explicit_commit(host: Store, corp: Store) -> None:
    corp.set("mat.rho_al", "2800[kg/m**3]", unit="kg/m**3")
    corp.tag("v2")
    head = host.head
    report = host.update_mount("corp", track="v2")
    assert host.head != head
    assert "t.m" in report.changed_values


@pytest.mark.req("REQ-STO-005")
def test_host_works_without_the_source(tmp_path: Path, corp: Store) -> None:
    host = Store.open(tmp_path / "host.sqlite3")
    host.mount("corp", corp, track="v1")
    (tmp_path / "corp.sqlite3").unlink()
    assert Store.open(tmp_path / "host.sqlite3").value("corp.mat.rho_al") == pytest.approx(2700)


@pytest.mark.req("REQ-STO-006", "REQ-STO-007")
def test_local_overrides_except_locked(host: Store) -> None:
    host.set("corp.mat.rho_al", "2650[kg/m**3]", unit="kg/m**3")
    with pytest.raises(LockedParameterError):
        host.set("corp.mat.g", "10")
    snap = host.snapshot()
    assert snap["corp.mat.rho_al"].origin == Origin("corp", "v1", override=True)
    assert snap["corp.mat.g"].origin == Origin("corp", "v1")
    assert str(snap["corp.mat.rho_al"].origin) == "corp@v1+local"
    assert snap["t.m"].origin is None
    assert list(host.mounts()["corp"].overrides) == ["mat.rho_al"]


@pytest.mark.req("REQ-STO-008")
def test_single_level_mounts(host: Store, tmp_path: Path) -> None:
    outer = Store()
    with pytest.raises(ModelError):
        outer.mount("host", host)
