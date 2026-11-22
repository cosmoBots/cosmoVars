"""Shared fixtures and milestone gating (docs/testing.md).

Every test declares ``@pytest.mark.milestone("Mx")`` (directly or via ``pytestmark``).
Tests of milestones after ``[tool.cosmovars] current-milestone`` become
``xfail(strict=True, raises=NotImplementedError)``: they must fail *because the feature
is still planned*, and they must start passing as soon as it is implemented. Tests that
cannot fail with ``NotImplementedError`` (e.g. HTTP endpoints that do not exist yet) use
``milestone("Mx", any_failure=True)``.

A milestone done in steps (docs/roadmap.md) marks its tests ``milestone("Mx", step=n)``:
those of the next milestone with ``n <= [tool.cosmovars] current-step`` run normally.
"""

from __future__ import annotations

from typing import Any

import pytest

import cosmovars
from cosmovars.units import get_unit_system
from tests.support import CURRENT_MILESTONE, CURRENT_STEP, MILESTONES


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    current = MILESTONES.index(CURRENT_MILESTONE)
    for item in items:
        marker = item.get_closest_marker("milestone")
        if marker is None:
            raise pytest.UsageError(f"{item.nodeid}: missing @pytest.mark.milestone")
        (name,) = marker.args
        if name not in MILESTONES:
            raise pytest.UsageError(f"{item.nodeid}: unknown milestone {name!r}")
        position = MILESTONES.index(name)
        step = marker.kwargs.get("step")
        if position == current + 1 and step is not None and step <= CURRENT_STEP:
            continue
        if position > current:
            raises = None if marker.kwargs.get("any_failure") else NotImplementedError
            item.add_marker(
                pytest.mark.xfail(raises=raises, strict=True, reason=f"planned for {name}")
            )


@pytest.fixture
def store() -> cosmovars.Store:
    """Empty in-memory store with a table ``t``."""
    s = cosmovars.Store()
    s.create_table("t")
    return s


@pytest.fixture
def units() -> Any:
    """The unit system (the native engine, ADR-0004)."""
    return get_unit_system()
