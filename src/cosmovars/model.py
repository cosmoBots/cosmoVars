"""Core data model: parameters, tables and references (ADR-0002, ADR-0003, ADR-0010)."""

from __future__ import annotations

import enum
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from cosmovars._planned import planned

#: Identifier syntax for parameters, tables and namespaces (REQ-PAR-001).
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

#: Table name reserved for the physical constants provided by the library (ADR-0003).
RESERVED_CONSTANTS_TABLE = "const"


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


@dataclass(frozen=True, slots=True, order=True)
class Ref:
    """Fully qualified reference to a parameter: ``[namespace.]table.name``."""

    namespace: str | None
    table: str
    name: str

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
    """

    name: str
    expression: str
    type: ParamType = ParamType.FLOAT
    unit: str | None = None
    description: str = ""
    tags: frozenset[str] = frozenset()
    locked: bool = False
    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate_parameter(self)


@dataclass(frozen=True, slots=True)
class ResolvedValue:
    """Result of evaluating a parameter (REQ-PAR-007). Never edited directly."""

    value: Any
    unit: str | None
    status: Status
    error: Exception | None = None
    depends_on: frozenset[Ref] = frozenset()
    origin: str | None = None  # provenance for mounted values, e.g. "corp@v3" (REQ-STO-007)


@dataclass(frozen=True, slots=True)
class Table:
    """A named group of parameters, optionally inside a namespace (ADR-0010)."""

    name: str
    namespace: str | None = None
    description: str = ""
    parameters: Mapping[str, Parameter] = field(default_factory=dict)


def validate_parameter(param: Parameter) -> None:
    """Check name, type/unit coherence and expression syntax (REQ-PAR-001..004)."""
    planned("M1", "Parameter validation")


def validate_table_name(name: str, *, namespace: str | None = None) -> None:
    """Check a table or namespace name, including the reserved ``const`` (REQ-EXP-013)."""
    planned("M1", "Table name validation")
