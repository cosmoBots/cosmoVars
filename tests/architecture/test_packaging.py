"""Packaging metadata, supported Python versions and the CLI entry point."""

from __future__ import annotations

import subprocess
import sys
from importlib.metadata import entry_points, version

import pytest

import cosmovars
from cosmovars.cli import _HANDLERS, COMMANDS, main
from tests.support import PYPROJECT

pytestmark = pytest.mark.milestone("M0")


def test_version_matches_metadata() -> None:
    """``_version.py`` is the only source; the installed metadata must agree with it."""
    assert PYPROJECT["project"]["dynamic"] == ["version"]
    assert "version" not in PYPROJECT["project"]
    assert PYPROJECT["tool"]["hatch"]["version"]["path"] == "src/cosmovars/_version.py"
    assert cosmovars.__version__ == version("cosmovars")


def test_import_does_not_read_distribution_metadata() -> None:
    """``importlib.metadata`` alone costs ~0.5 s on Windows (see test_footprint.py)."""
    code = "import sys, cosmovars; print('importlib.metadata' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


@pytest.mark.milestone("M2", step=3)
def test_import_does_not_load_sqlite3() -> None:
    """``sqlite3`` is imported when a SQLite store is opened, not with the package."""
    code = "import sys, cosmovars, cosmovars.cli; print('sqlite3' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


@pytest.mark.req("REQ-NFR-004")
def test_supported_python() -> None:
    assert PYPROJECT["project"]["requires-python"] == ">=3.12"
    assert sys.version_info >= (3, 12)


def test_declared_extras() -> None:
    assert set(PYPROJECT["project"]["optional-dependencies"]) == {
        "xlsx",
        "yaml",
        "astropy",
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


@pytest.mark.parametrize("command", sorted(set(COMMANDS) - set(_HANDLERS)))
def test_planned_cli_commands_exit_cleanly(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Until implemented, a command reports its milestone instead of a traceback."""
    milestone, _ = COMMANDS[command]
    assert main([command]) == 2
    assert f"milestone {milestone}" in capsys.readouterr().err
