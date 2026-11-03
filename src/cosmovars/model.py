"""Core data model: parameters, tables and references (ADR-0002, ADR-0003, ADR-0010)."""

from __future__ import annotations

import enum
import functools
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from cosmovars._planned import planned

#: Identifier syntax for parameters, tables and namespaces (REQ-PAR-001). Names in
#: :data:`cosmovars._names.RESERVED_NAMES` are refused as well (ADR-0003).
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class ParamType(enum.StrEnum):
    """Data type of a parameter (REQ-PAR-002)."""

    FLOAT = "float"
    INT = "int"
    STR = "str"
    BOOL = "bool"


class Status(enum.StrEnum):
    """Evaluation status of a resolved value."""

    OK = "ok"
    ERROR = "error"


class NoticeCode(enum.StrEnum):
    """Kinds of notices attached to a resolved value (ADR-0017)."""

    OUT_OF_BOUNDS = "out_of_bounds"
    TOLERANCE_OUT_OF_BOUNDS = "tolerance_out_of_bounds"
    TOLERANCE_TIGHTER_THAN_INPUTS = "tolerance_tighter_than_inputs"
    UNCERTAINTY_LOWER_THAN_INPUTS = "uncertainty_lower_than_inputs"


#: Tolerance as written by users: one expression (symmetric) or ``(upper, lower)``.
ToleranceSpec = str | tuple[str, str]

#: What a variant or mount follows: the source head, or a pinned revision id / tag name.
Track = Literal["head"] | int | str


def tolerance_pair(spec: ToleranceSpec) -> tuple[str, str]:
    """Signed ``(upper, lower)`` deviations; ``"d"`` is shorthand for ``("d", "-(d)")``."""
    if isinstance(spec, str):
        return (spec, f"-({spec})")
    upper, lower = spec
    return (upper, lower)


@functools.total_ordering
@dataclass(frozen=True, slots=True)
class Ref:
    """Fully qualified reference to a parameter: ``[namespace.]table.name``.

    Ordered by namespace (root first), table and name, so mixed refs sort.
    """

    namespace: str | None
    table: str
    name: str

    def _key(self) -> tuple[bool, str, str, str]:
        return (self.namespace is not None, self.namespace or "", self.table, self.name)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Ref):
            return NotImplemented
        return self._key() < other._key()

    @classmethod
    def parse(cls, text: str) -> Ref:
        """Parse an absolute reference (``table.name`` or ``namespace.table.name``)."""
        planned("M1", "Ref.parse")

    def __str__(self) -> str:
        parts = (
            [self.namespace, self.table, self.name] if self.namespace else [self.table, self.name]
        )
        return ".".join(parts)


@dataclass(frozen=True, slots=True)
class Parameter:
    """A named value defined by an expression (ADR-0002).

    A *literal* is just an expression without references (``"1200[mm]"``); a *constant*
    is a parameter with ``locked=True``. ``unit`` is the declared unit the result is
    converted to.

    ``tolerance`` (signed upper/lower deviations), ``uncertainty`` (1 sigma) and
    ``min``/``max`` are optional expressions that may use the parameter's own nominal.
    They are stored and checked, never propagated (ADR-0017).
    """

    name: str
    expression: str
    type: ParamType = ParamType.FLOAT
    unit: str | None = None
    description: str = ""
    tags: frozenset[str] = frozenset()
    locked: bool = False
    tolerance: tuple[str, str] | None = None
    uncertainty: str | None = None
    min: str | None = None
    max: str | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_parameter(self)


@dataclass(frozen=True, slots=True)
class ResolvedValue:
    """Result of evaluating a parameter (REQ-PAR-007). Never edited directly.

    ``value`` is the nominal. If a field (tolerance, bounds…) cannot be evaluated the
    status is ``error`` but ``value`` keeps the nominal, which dependents still use:
    fields propagate neither values nor errors (ADR-0005).
    """

    value: Any
    unit: str | None
    status: Status
    error: Exception | None = None
    depends_on: frozenset[Ref] = frozenset()
    origin: Origin | None = None  # provenance of mounted values (REQ-STO-007)
    tolerance: tuple[Any, Any] | None = None  # resolved (upper, lower) deviations
    uncertainty: Any = None
    min: Any = None
    max: Any = None
    notices: tuple[Notice, ...] = ()


@dataclass(frozen=True, slots=True)
class Origin:
    """Provenance of a value that comes from a mounted store (ADR-0015)."""

    mount: str  # namespace of the mount, e.g. "corp"
    at: str  # pinned revision or tag, e.g. "v1" or "42"
    override: bool = False  # True if the host overrides the definition locally

    def __str__(self) -> str:
        return f"{self.mount}@{self.at}" + ("+local" if self.override else "")


@dataclass(frozen=True, slots=True)
class Notice:
    """A non-blocking finding about a resolved value; the value stays usable.

    Data of the value, like ``ResolvedValue.error``, not a Python warning (ADR-0002).
    """

    code: NoticeCode
    message: str


@dataclass(frozen=True, slots=True)
class Table:
    """A named group of parameters, optionally inside a namespace (ADR-0010)."""

    name: str
    namespace: str | None = None
    description: str = ""
    parameters: Mapping[str, Parameter] = field(default_factory=dict)


def validate_parameter(param: Parameter) -> None:
    """Check the context-free rules (ADR-0002), raising :class:`ModelError`.

    Name (identifier, not reserved), unit only on numeric types, tolerance/uncertainty/
    bounds only on numeric types. Expression syntax and units depend on the store's
    unit system and are checked by ``ParameterSpace.set`` (REQ-PAR-001..004).
    """
    planned("M1", "Parameter validation")


def validate_table_name(name: str, *, namespace: str | None = None) -> None:
    """Check a table or namespace name: identifier, not reserved (``const`` included)."""
    planned("M1", "Table name validation")
