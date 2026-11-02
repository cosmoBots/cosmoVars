"""cosmovars: named parameters with units and expressions, with dependency tracking.

Library entry point. Typical use (from M1 on)::

    import cosmovars as cv

    store = cv.Store()
    store.create_table("geom")
    store.set("geom.width", "120[mm]")
    store.set("geom.area", "width * 80[mm]")
    store.value("geom.area")

The network service (``cosmovars.service``) and optional formats are not imported here.
"""

from cosmovars._version import __version__
from cosmovars.engine import Snapshot
from cosmovars.errors import (
    ConflictError,
    CosmovarsError,
    CosmovarsWarning,
    CycleError,
    EvaluationError,
    ExpressionError,
    ExpressionNotAllowed,
    ExpressionSyntaxError,
    ExpressionTooComplex,
    FeatureNotInstalled,
    FormatVersionError,
    HeadMoved,
    LockedParameterError,
    ModelError,
    ReferenceRetargeted,
    SheetError,
    StrictCommitError,
    UnitError,
    UnresolvedReference,
    UpstreamError,
)
from cosmovars.model import Parameter, ParamType, Ref, ResolvedValue, Status, Table
from cosmovars.mounts import Mount
from cosmovars.overlay import CommitReport, Conflict, Diff, Session, Variant
from cosmovars.semantics import Semantics, StoreHeader
from cosmovars.store import Store

__all__ = [
    "CommitReport",
    "Conflict",
    "ConflictError",
    "CosmovarsError",
    "CosmovarsWarning",
    "CycleError",
    "Diff",
    "EvaluationError",
    "ExpressionError",
    "ExpressionNotAllowed",
    "ExpressionSyntaxError",
    "ExpressionTooComplex",
    "FeatureNotInstalled",
    "FormatVersionError",
    "HeadMoved",
    "LockedParameterError",
    "ModelError",
    "Mount",
    "ParamType",
    "Parameter",
    "Ref",
    "ReferenceRetargeted",
    "ResolvedValue",
    "Semantics",
    "Session",
    "SheetError",
    "Snapshot",
    "Status",
    "Store",
    "StoreHeader",
    "StrictCommitError",
    "Table",
    "UnitError",
    "UnresolvedReference",
    "UpstreamError",
    "Variant",
    "__version__",
]
