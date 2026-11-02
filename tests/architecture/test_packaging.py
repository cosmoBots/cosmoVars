"""Packaging metadata, supported Python versions and the CLI entry point."""

from __future__ import annotations

import sys
from importlib.metadata import entry_points, version

import pytest

import cosmovars
from cosmovars.cli import COMMANDS, main
from tests.support import PYPROJECT

pytestmark = pytest.mark.milestone("M0")


def test_version_matches_metadata() -> None:
    assert cosmovars.__version__ == version("cosmovars") == PYPROJECT["project"]["version"]


@pytest.mark.req("REQ-NFR-004")
def test_supported_python() -> None:
    assert PYPROJECT["project"]["requires-python"] == ">=3.12"
    assert sys.version_info >= (3, 12)


def test_declared_extras() -> None:
    assert set(PYPROJECT["project"]["optional-dependencies"]) == {
        "xlsx",
        "yaml",
        "pint",
        "service",
        "all",
    }


def test_cli_entry_point() -> None:
    (ep,) = entry_points(group="console_scripts", name="cosmovars")
    assert ep.value == "cosmovars.cli:main"


def test_cli_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == f"cosmovars {cosmovars.__version__}"


@pytest.mark.parametrize("command", sorted(COMMANDS))
def test_planned_cli_commands_exit_cleanly(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Until implemented, a command reports its milestone instead of a traceback."""
    milestone, _ = COMMANDS[command]
    assert main([command]) == 2
    assert f"milestone {milestone}" in capsys.readouterr().err
