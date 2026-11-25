"""cosmovars: named parameters with units and expressions, with dependency tracking.

Library entry point. Typical use (from M1 on)::

    import cosmovars as cvars

    store = cvars.Store()
    geom = store.create_table("geom")  # TableView: names relative to the table
    geom.set("width", "120[mm]", unit="mm")
    geom.set("area", "width * 80[mm]", unit="mm**2")
    store.value("geom.area")  # qualified names everywhere else

The network service (``cosmovars.service``) and optional formats are not imported here.
"""

from cosmovars._version import __version__
from cosmovars.engine import Snapshot
from cosmovars.errors import (
    CommitError,
    ConflictError,
    CosmovarsError,
    CosmovarsWarning,
    CycleError,
    EvaluationError,
    ExpressionError,
    ExpressionNotAllowedError,
    ExpressionSyntaxError,
    ExpressionTooComplexError,
    FeatureNotInstalledError,
    FormatNotSupportedError,
    FormatVersionError,
    HeadMovedError,
    LockedParameterError,
    MissingSheetWarning,
    ModelError,
    SemanticsUnavailableWarning,
    SheetError,
    StrictCommitError,
    UnitError,
    UnknownFieldWarning,
    UnresolvedReferenceError,
    UpstreamError,
)
from cosmovars.model import (
    ErrorCode,
    ErrorInfo,
    Notice,
    NoticeCode,
    Origin,
    Parameter,
    ParamType,
    Ref,
    ResolvedValue,
    Status,
    Table,
)
from cosmovars.mounts import Mount
from cosmovars.overlay import (
    CommitReport,
    Conflict,
    Diff,
    RevisionView,
    Session,
    TableView,
    Variant,
)
from cosmovars.semantics import Semantics, StoreHeader, current_semantics
from cosmovars.store import SemanticsReport, Store

__all__ = [
    "CommitError",
    "CommitReport",
    "Conflict",
    "ConflictError",
    "CosmovarsError",
    "CosmovarsWarning",
    "CycleError",
    "Diff",
    "ErrorCode",
    "ErrorInfo",
    "EvaluationError",
    "ExpressionError",
    "ExpressionNotAllowedError",
    "ExpressionSyntaxError",
    "ExpressionTooComplexError",
    "FeatureNotInstalledError",
    "FormatNotSupportedError",
    "FormatVersionError",
    "HeadMovedError",
    "LockedParameterError",
    "MissingSheetWarning",
    "ModelError",
    "Mount",
    "Notice",
    "NoticeCode",
    "Origin",
    "ParamType",
    "Parameter",
    "Ref",
    "ResolvedValue",
    "RevisionView",
    "Semantics",
    "SemanticsReport",
    "SemanticsUnavailableWarning",
    "Session",
    "SheetError",
    "Snapshot",
    "Status",
    "Store",
    "StoreHeader",
    "StrictCommitError",
    "Table",
    "TableView",
    "UnitError",
    "UnknownFieldWarning",
    "UnresolvedReferenceError",
    "UpstreamError",
    "Variant",
    "__version__",
    "current_semantics",
]
