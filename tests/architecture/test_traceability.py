"""Traceability between docs/requirements.md and the test suite (docs/testing.md)."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass

import pytest

from tests.support import ROOT

pytestmark = pytest.mark.milestone("M0")

REQUIREMENTS = ROOT / "docs" / "requirements.md"
TESTS = ROOT / "tests"
ROW = re.compile(r"^\|\s*(REQ-[A-Z]+-\d{3})\s*\|(.*)$")
VALID_MILESTONES = re.compile(r"^(M[0-6](–M[0-6])?|Futuro|Por definir)$")
#: Milestones whose requirements may still lack a test.
UNSCHEDULED = {"Futuro", "Por definir"}


@dataclass(frozen=True)
class Requirement:
    id: str
    priority: str
    milestone: str
    verification: str


def requirements() -> dict[str, Requirement]:
    reqs = {}
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        if m := ROW.match(line):
            cells = [c.strip() for c in m.group(2).split("|")]
            # | ID | Requisito | Prioridad | Hito | Verificación | Origen |
            reqs[m.group(1)] = Requirement(m.group(1), cells[1], cells[2], cells[3])
    return reqs


def covered_ids() -> set[str]:
    """IDs passed to ``pytest.mark.req(...)`` anywhere under tests/."""
    ids: set[str] = set()
    for path in TESTS.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "req"
            ):
                ids |= {
                    a.value
                    for a in node.args
                    if isinstance(a, ast.Constant) and isinstance(a.value, str)
                }
    return ids


def test_requirements_table_is_well_formed() -> None:
    reqs = requirements()
    assert len(reqs) > 100
    for r in reqs.values():
        assert r.priority in {"MUST", "SHOULD", "COULD"}, r
        assert VALID_MILESTONES.match(r.milestone), r
        assert r.verification in {"test", "manual", "review"}, r


def test_every_testable_requirement_has_a_test() -> None:
    covered = covered_ids()
    missing = sorted(
        r.id
        for r in requirements().values()
        if r.verification == "test" and r.milestone not in UNSCHEDULED and r.id not in covered
    )
    assert not missing, f"requirements without tests: {missing}"


def test_tests_reference_existing_requirements() -> None:
    unknown = sorted(covered_ids() - set(requirements()))
    assert not unknown, f"tests reference unknown requirements: {unknown}"
