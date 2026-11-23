"""Evaluation semantics and reproducibility (ADR-0016)."""

from __future__ import annotations

import dataclasses

import pytest

from cosmovars import Semantics, SemanticsUnavailableWarning, Store

pytestmark = pytest.mark.milestone("M4")


@pytest.mark.req("REQ-SEM-006")
def test_adopting_new_semantics_is_an_explicit_commit(store: Store) -> None:
    store.set("t.a", "1")
    head = store.head
    newer = dataclasses.replace(store.header.semantics, constants="CODATA-2026")
    report = store.adopt_semantics(newer, message="adopt CODATA-2026")
    assert store.head != head
    assert store.header.semantics == newer
    assert hasattr(report, "changed_values")


# pytest.warns turns the NotImplementedError of adopt_semantics into "did not warn".
@pytest.mark.milestone("M4", step=3, any_failure=True)
@pytest.mark.req("REQ-SEM-007")
def test_unavailable_semantics_warns_and_checks_tags(store: Store) -> None:
    store.set("t.a", "1")
    store.tag("v1")
    with pytest.warns(SemanticsUnavailableWarning):
        store.adopt_semantics(Semantics(engine=999))
