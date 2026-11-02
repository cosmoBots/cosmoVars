"""Candidate unit engine backed by pint (optional extra ``pint``; M1 spike)."""

from __future__ import annotations

from cosmovars._features import require
from cosmovars._planned import planned
from cosmovars.units.base import UnitSystem


def create() -> UnitSystem:
    """Create a pint-backed unit system."""
    require("pint", extra="pint", feature="pint unit backend")
    planned("M1", "pint unit system")
