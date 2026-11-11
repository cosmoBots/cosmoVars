"""Core data model: parameters, tables and references (ADR-0002, ADR-0003, ADR-0010)."""

from __future__ import annotations

import enum
import functools
import re
from collections.abc import Container, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal

from cosmovars._names import CONSTANTS_TABLE, RESERVED_NAMES
from cosmovars.errors import ModelError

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
    INVERTED_TOLERANCE = "inverted_tolerance"
    INCONSISTENT_BOUNDS = "inconsistent_bounds"
    NEGATIVE_UNCERTAINTY = "negative_uncertainty"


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
    _hash: int = field(init=False, repr=False, compare=False, default=0)

    def __post_init__(self) -> None:
        # Refs are dictionary keys everywhere: hash them once.
        object.__setattr__(self, "_hash", hash((self.namespace, self.table, self.name)))

    def __hash__(self) -> int:
        return self._hash

    def _key(self) -> tuple[bool, str, str, str]:
        return (self.namespace is not None, self.namespace or "", self.table, self.name)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Ref):
            return NotImplemented
        return self._key() < other._key()

    @classmethod
    def parse(cls, text: str) -> Ref:
        """Parse an absolute reference (``table.name`` or ``namespace.table.name``)."""
        return _parse_ref(text)

    def __str__(self) -> str:
        parts = (
            [self.namespace, self.table, self.name] if self.namespace else [self.table, self.name]
        )
        return ".".join(parts)


@functools.lru_cache(maxsize=65536)
def _parse_ref(text: str) -> Ref:
    parts = text.split(".")
    if len(parts) not in (2, 3) or not all(IDENTIFIER.fullmatch(part) for part in parts):
        raise ModelError(f"invalid reference {text!r}: expected table.name or namespace.table.name")
    return Ref(parts[0] if len(parts) == 3 else None, parts[-2], parts[-1])


def resolve_reference(text: str, origin: Ref, tables: Container[tuple[str | None, str]]) -> Ref:
    """Resolve a reference as written in an expression of ``origin`` (ADR-0010).

    ``name`` is in the same table; ``table.name`` looks first for the table in the
    namespace of ``origin`` and then in the root, deciding by the table's existence;
    ``namespace.table.name`` is absolute.
    """
    parts = text.split(".")
    if len(parts) == 1:
        return Ref(origin.namespace, origin.table, parts[0])
    if len(parts) == 2:
        table, name = parts
        if origin.namespace is not None and (origin.namespace, table) in tables:
            return Ref(origin.namespace, table, name)
        return Ref(None, table, name)
    return Ref(parts[0], parts[1], parts[2])


def is_constant(ref: Ref) -> bool:
    """True for ``const.<name>``, the physical constants table (ADR-0003)."""
    return ref.namespace is None and ref.table == CONSTANTS_TABLE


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
        # Definitions are immutable: a read-only copy, so nobody edits the stored one.
        object.__setattr__(self, "meta", MappingProxyType(dict(self.meta)))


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


def _check_name(name: str, what: str) -> None:
    if not IDENTIFIER.fullmatch(name):
        raise ModelError(f"invalid {what} name {name!r}: use letters, digits and '_'")
    if name in RESERVED_NAMES:
        raise ModelError(f"{what} name {name!r} is reserved by the expression language")


def validate_parameter(param: Parameter) -> None:
    """Check the context-free rules (ADR-0002), raising :class:`ModelError`.

    Name (identifier, not reserved), unit only on numeric types, tolerance/uncertainty/
    bounds only on numeric types. Expression syntax and units depend on the store's
    unit system and are checked by ``ParameterSpace.set`` (REQ-PAR-001..004).
    """
    _check_name(param.name, "parameter")
    if not isinstance(param.expression, str):
        raise ModelError(f"the expression of {param.name!r} must be text")
    if param.type in (ParamType.STR, ParamType.BOOL):
        extras = {
            "unit": param.unit,
            "tolerance": param.tolerance,
            "uncertainty": param.uncertainty,
            "min": param.min,
            "max": param.max,
        }
        for field_name, value in extras.items():
            if value is not None:
                raise ModelError(
                    f"{param.name!r} is {param.type.value}: {field_name} is for numeric parameters"
                )


def validate_table_name(name: str, *, namespace: str | None = None) -> None:
    """Check a table or namespace name: identifier, not reserved (``const`` included)."""
    _check_name(name, "table")
    if namespace is not None:
        _check_name(namespace, "namespace")
