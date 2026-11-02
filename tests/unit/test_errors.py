"""Exception and warning naming and hierarchy (ADR-0002)."""

from __future__ import annotations

import inspect

import pytest

from cosmovars import errors

pytestmark = pytest.mark.milestone("M0")

CLASSES = [
    c for _, c in inspect.getmembers(errors, inspect.isclass) if c.__module__ == errors.__name__
]


def test_naming_convention() -> None:
    """Exceptions end in ``Error``, warnings in ``Warning`` (ruff N818 covers only the first)."""
    bad = []
    for cls in CLASSES:
        suffix = "Warning" if issubclass(cls, Warning) else "Error"
        if not cls.__name__.endswith(suffix):
            bad.append(cls.__name__)
    assert not bad


def test_every_error_derives_from_the_base() -> None:
    for cls in CLASSES:
        base = errors.CosmovarsWarning if issubclass(cls, Warning) else errors.CosmovarsError
        assert issubclass(cls, base), cls


def test_rejected_commits_share_a_base() -> None:
    assert issubclass(errors.ConflictError, errors.CommitError)
    assert issubclass(errors.StrictCommitError, errors.CommitError)
    assert not issubclass(errors.HeadMovedError, errors.CommitError)  # retried internally


def test_missing_feature_is_an_import_error() -> None:
    assert issubclass(errors.FeatureNotInstalledError, ImportError)
