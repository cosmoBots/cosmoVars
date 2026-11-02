"""Optional features as extras (ADR-0014)."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cosmovars import FeatureNotInstalledError
from cosmovars._features import require

pytestmark = pytest.mark.milestone("M0")

#: Top-level modules of every optional dependency (incl. dev-only ones for the service).
OPTIONAL_MODULES = ("openpyxl", "yaml", "pint", "starlette", "uvicorn", "httpx")

IMPORT_WITHOUT_EXTRAS = textwrap.dedent(
    f"""
    import importlib.abc, sys

    BLOCKED = {OPTIONAL_MODULES!r}

    class Block(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in BLOCKED:
                raise ModuleNotFoundError(name)
            return None

    sys.meta_path.insert(0, Block())
    import cosmovars, cosmovars.io, cosmovars.cli, cosmovars.units, cosmovars.service
    loaded = sorted(m for m in sys.modules if m.split(".")[0] in BLOCKED)
    assert not loaded, loaded
    print("ok")
    """
)


@pytest.mark.req("REQ-NFR-002")
def test_import_works_without_any_extra() -> None:
    """Runs in a subprocess that hides every optional dependency, even if installed."""
    result = subprocess.run(
        [sys.executable, "-c", IMPORT_WITHOUT_EXTRAS], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


@pytest.mark.req("REQ-NFR-003")
def test_require_raises_feature_not_installed_naming_the_extra() -> None:
    with pytest.raises(FeatureNotInstalledError, match=r"pip install cosmovars\[xlsx\]") as info:
        require("cosmovars_no_such_module", extra="xlsx", feature="Excel export")
    assert isinstance(info.value, ImportError)
    assert info.value.extra == "xlsx"


def _xlsx_export() -> Any:
    from cosmovars.io import xlsx_io

    return xlsx_io.export(None, Path("x.xlsx"))  # type: ignore[arg-type]


def _yaml_import() -> Any:
    from cosmovars.io import yaml_io

    return yaml_io.import_(None, Path("x.yaml"))  # type: ignore[arg-type]


def _pint_backend() -> Any:
    from cosmovars.units import get_unit_system

    return get_unit_system("pint")


def _service() -> Any:
    from cosmovars.service import create_app

    return create_app()


@pytest.mark.req("REQ-NFR-003")
@pytest.mark.parametrize(
    ("blocked", "use", "extra"),
    [
        ("openpyxl", _xlsx_export, "xlsx"),
        ("yaml", _yaml_import, "yaml"),
        ("pint", _pint_backend, "pint"),
        ("starlette.applications", _service, "service"),
    ],
)
def test_using_a_missing_feature_names_its_extra(
    monkeypatch: pytest.MonkeyPatch, blocked: str, use: Callable[[], Any], extra: str
) -> None:
    monkeypatch.setitem(sys.modules, blocked, None)  # makes the import fail
    with pytest.raises(FeatureNotInstalledError) as info:
        use()
    assert info.value.extra == extra
