"""Exception hierarchy of cosmovars.

Evaluation errors are normally *values* (stored in ``ResolvedValue.error``) rather than
raised, so one broken parameter never aborts the evaluation of a store (ADR-0005).
They are raised only by convenience accessors such as ``Store.value``.
"""

from __future__ import annotations

from collections.abc import Sequence


class CosmovarsError(Exception):
    """Base class of every cosmovars error."""


# --- expressions (ADR-0003) -------------------------------------------------------------
class ExpressionError(CosmovarsError):
    """An expression cannot be accepted."""


class ExpressionSyntaxError(ExpressionError):
    """Invalid expression syntax, with the position of the problem."""

    def __init__(self, message: str, *, text: str, lineno: int, col: int) -> None:
        super().__init__(f"{message} (line {lineno}, column {col})")
        self.text = text
        self.lineno = lineno
        self.col = col


class ExpressionNotAllowedError(ExpressionError):
    """Syntactically valid Python that is outside the cosmovars expression language."""


class ExpressionTooComplexError(ExpressionError):
    """The expression exceeds a size, depth or magnitude limit."""


# --- evaluation (ADR-0005) --------------------------------------------------------------
class EvaluationError(CosmovarsError):
    """A parameter could not be resolved."""


class UnitError(EvaluationError):
    """Incompatible or unknown units."""


class CycleError(EvaluationError):
    """The parameter takes part in a dependency cycle."""

    def __init__(self, path: Sequence[str]) -> None:
        super().__init__("dependency cycle: " + " -> ".join(path))
        self.path = tuple(path)


class UnresolvedReferenceError(EvaluationError):
    """The expression references a parameter that does not exist."""

    def __init__(self, ref: str) -> None:
        super().__init__(f"unresolved reference: {ref}")
        self.ref = ref


class UpstreamError(EvaluationError):
    """A parameter this one depends on is in error.

    ``cause`` is the qualified name of that parameter (``"table.name"``), as text like
    :attr:`UnresolvedReferenceError.ref`: ``model`` imports this module, so this one
    cannot use :class:`~cosmovars.model.Ref`.
    """

    def __init__(self, cause: str) -> None:
        super().__init__(f"depends on a parameter in error: {cause}")
        self.cause = cause


# --- model ------------------------------------------------------------------------------
class ModelError(CosmovarsError):
    """Invalid model operation (names, types, reserved names...)."""


class LockedParameterError(ModelError):
    """Attempt to modify or override a ``locked`` parameter (ADR-0002, ADR-0015)."""


# --- sessions, commits and history (ADR-0005, ADR-0007, ADR-0008) -----------------------
class CommitError(CosmovarsError):
    """A commit, promote, mount update or sheet import was rejected; nothing was published."""


class ConflictError(CommitError):
    """A commit touches parameters that changed in the base since the session started."""

    def __init__(self, conflicts: Sequence[str]) -> None:
        super().__init__("conflicting parameters: " + ", ".join(conflicts))
        self.conflicts = tuple(conflicts)


class StrictCommitError(CommitError):
    """The commit would introduce errors forbidden by the ``strict`` policy."""


class HeadMovedError(CosmovarsError):
    """Compare-and-swap failure: the persisted head is not the expected one (ADR-0009).

    Raised by backends; the core catches it and retries the rebase, so it rarely reaches
    users. Deliberately not a :class:`CommitError`.
    """

    def __init__(self, expected: object, actual: object) -> None:
        super().__init__(f"head moved: expected {expected!r}, found {actual!r}")
        self.expected = expected
        self.actual = actual


# --- persistence (ADR-0009, ADR-0016) ---------------------------------------------------
class FormatVersionError(CosmovarsError):
    """The store was written with an unsupported format version."""


# --- import/export (ADR-0009) -------------------------------------------------------------
class FormatNotSupportedError(CosmovarsError, ValueError):
    """No import/export format for that name or suffix, or the format is export-only."""


class SheetError(CosmovarsError):
    """Invalid spreadsheet: formula cells, broken layout or exported from another store."""


# --- warnings ---------------------------------------------------------------------------
class CosmovarsWarning(UserWarning):
    """Base class of cosmovars warnings."""


class ReferenceRetargetedWarning(CosmovarsWarning):
    """A relative reference now resolves to another table after creating/deleting one."""


class SemanticsUnavailableWarning(CosmovarsWarning):
    """The store's pinned semantics is not available; values use the current one (ADR-0016)."""


class MissingSheetWarning(CosmovarsWarning):
    """A spreadsheet lacks the sheet of a table it was exported with: the table is kept
    as it is (deleting a sheet is too easy to do by accident, ADR-0009)."""


class UnknownFieldWarning(CosmovarsWarning):
    """A stored file has a field cosmovars does not know (e.g. a typo in a hand edit).

    The field is ignored, and dropped the next time that file is written (ADR-0009).
    """


# --- optional features (ADR-0014) -------------------------------------------------------
class FeatureNotInstalledError(CosmovarsError, ImportError):
    """An optional feature is used but its extra is not installed."""

    def __init__(self, feature: str, extra: str) -> None:
        super().__init__(
            f"{feature} requires an optional dependency: pip install cosmovars[{extra}]"
        )
        self.feature = feature
        self.extra = extra
