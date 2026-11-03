"""Command line interface (M2+)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cosmovars import Store
from cosmovars.cli import main


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    path = tmp_path / "p.cvstore"
    s = Store.open(path)
    s.create_table("t")
    s.set("t.a", "2[m]", unit="mm")
    return path


@pytest.mark.milestone("M2")
def test_check_ok(store_path: Path) -> None:
    assert main(["check", str(store_path)]) == 0


@pytest.mark.milestone("M2")
@pytest.mark.req("REQ-DEP-001")
def test_check_reports_cycles(store_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    s = Store.open(store_path, strict=False)
    s.set("t.b", "c")
    s.set("t.c", "b")
    assert main(["check", str(store_path)]) == 1
    assert "t.b" in capsys.readouterr().out


@pytest.mark.milestone("M2")
def test_eval_prints_value(store_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval", str(store_path), "t.a"]) == 0
    assert capsys.readouterr().out.strip() == "t.a = 2000 mm"


@pytest.mark.milestone("M2")
@pytest.mark.req("REQ-OVL-007")
def test_set_is_a_direct_write(store_path: Path) -> None:
    head = Store.open(store_path).head
    assert head is not None
    assert main(["set", str(store_path), "t.b", "a * 2", "-m", "double"]) == 0
    reopened = Store.open(store_path)
    assert reopened.parameter("t.b").expression == "a * 2"
    assert reopened.head == head + 1


@pytest.mark.milestone("M0")
def test_sessions_have_no_command() -> None:
    """Sessions live in memory and would not survive between invocations (ADR-0007)."""
    with pytest.raises(SystemExit):
        main(["session", "list"])


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-OVL-009")
def test_history_commands(store_path: Path) -> None:
    assert main(["log", str(store_path)]) == 0
    assert main(["tag", str(store_path), "v1"]) == 0
    assert main(["variant", "list", str(store_path)]) == 0


@pytest.mark.milestone("M3")
@pytest.mark.req("REQ-IO-013", "REQ-OVL-009")
def test_import_sheet_with_conflict_policy(store_path: Path, tmp_path: Path) -> None:
    sheet = tmp_path / "t.ods"
    assert main(["export", str(store_path), str(sheet)]) == 0
    assert main(["import", str(store_path), str(sheet), "--on-conflict", "ours"]) == 0
