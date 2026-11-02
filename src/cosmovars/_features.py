"""Lazy loading of optional dependencies (ADR-0014)."""

from __future__ import annotations

import importlib
from types import ModuleType

from cosmovars.errors import FeatureNotInstalled


def require(module: str, *, extra: str, feature: str | None = None) -> ModuleType:
    """Import ``module`` or raise :class:`FeatureNotInstalled` naming the ``extra``.

    Optional feature modules must call this from inside functions, never at import time,
    so ``import cosmovars`` keeps working without any extra installed.
    """
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise FeatureNotInstalled(feature or module, extra) from exc
