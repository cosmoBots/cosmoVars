"""Evaluation engine and immutable snapshots.

Evaluation runs in three passes over the affected parameters:

1. **nominals**, in topological order; cycles become :class:`CycleError` values;
2. **fields** (tolerance, uncertainty, bounds): they read nominals only, so they never
   form cycles and an error in one never reaches dependents;
3. **notices**: bounds violations and tolerances tighter than what the inputs induce.
"""
# Design: ADR-0005, ADR-0006, ADR-0017.

from __future__ import annotations

import dataclasses
import functools
import math
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from typing import Any

from cosmovars._layered import Layered
from cosmovars.errors import (
    CosmovarsError,
    CycleError,
    EvaluationError,
    UnitError,
    UnresolvedReferenceError,
    UpstreamError,
)
from cosmovars.expr import Expression, evaluate, parse
from cosmovars.graph import DependencyGraph, Field, FieldRef
from cosmovars.model import (
    ErrorInfo,
    Notice,
    NoticeCode,
    Parameter,
    ParamType,
    Ref,
    ResolvedValue,
    Status,
    is_constant,
    resolve_reference,
)
from cosmovars.units.base import UnitSystem, close, difference_unit

FIELDS: tuple[Field, ...] = ("tolerance", "uncertainty", "min", "max")
_RELATIVE_STEP = 1e-6
#: Relative distance to an integer still read as that integer (as ``==`` of quantities).


class Snapshot(Mapping[str, ResolvedValue]):
    """Immutable set of resolved values of a store at a revision.

    Readers take a reference to the published snapshot and read without locks. Keys are textual
    references (``"chasis.largo"``).

    A snapshot produced by an evaluation shares everything unchanged with the previous
    one, so a write costs proportionally to what
    it affects and not to the size of the store.
    """

    # Design: REQ-NFR-008, REQ-CON-001.

    __slots__ = ("_lookup", "_values", "_view", "revision", "touched")

    def __init__(
        self,
        values: Mapping[Ref, ResolvedValue],
        revision: int | None = None,
        touched: frozenset[Ref] = frozenset(),
    ) -> None:
        self._bind(Layered(values))
        self.revision = revision
        #: References assigned by the evaluation that produced this snapshot.
        self.touched = touched

    def _bind(self, values: Layered[Ref, ResolvedValue]) -> None:
        self._values = values
        self._lookup: Callable[[Ref], ResolvedValue | None] = values.get
        self._view = _RefView(self)

    @classmethod
    def _layer(
        cls,
        base: Snapshot,
        delta: dict[Ref, ResolvedValue],
        gone: frozenset[Ref],
        touched: frozenset[Ref],
    ) -> Snapshot:
        layer = cls.__new__(cls)
        layer._bind(base._values.child(delta, gone))
        layer.revision = base.revision
        layer.touched = touched
        return layer

    def with_values(self, values: Mapping[Ref, ResolvedValue]) -> Snapshot:
        """The same snapshot with ``values`` replaced (nothing re-evaluated)."""
        if not values:
            return self
        return Snapshot._layer(self, dict(values), frozenset(), self.touched)

    def with_revision(self, revision: int | None) -> Snapshot:
        """The same values under another revision id (nothing was re-evaluated)."""
        same = Snapshot._layer(self, {}, frozenset(), frozenset())
        same.revision = revision
        return same

    def _flatten(self) -> Mapping[Ref, ResolvedValue]:
        return self._values.flat()

    def __getitem__(self, key: str) -> ResolvedValue:
        try:
            found = self._lookup(Ref.parse(key))
        except CosmovarsError:
            raise KeyError(key) from None
        if found is None:
            raise KeyError(key)
        return found

    def __iter__(self) -> Iterator[str]:
        return (str(ref) for ref in self._flatten())

    def __len__(self) -> int:
        return len(self._flatten())

    def by_ref(self) -> Mapping[Ref, ResolvedValue]:
        """The values keyed by :class:`Ref` (read-only view, no copy)."""
        return self._view


class _RefView(Mapping[Ref, ResolvedValue]):
    """Read-only view of a snapshot keyed by :class:`Ref`."""

    __slots__ = ("_snapshot",)

    def __init__(self, snapshot: Snapshot) -> None:
        self._snapshot = snapshot

    def __getitem__(self, ref: Ref) -> ResolvedValue:
        found = self._snapshot._lookup(ref)
        if found is None:
            raise KeyError(ref)
        return found

    def get(self, ref: Ref, default: Any = None) -> Any:
        found = self._snapshot._lookup(ref)
        return default if found is None else found

    def __contains__(self, ref: object) -> bool:
        return isinstance(ref, Ref) and self._snapshot._lookup(ref) is not None

    def __iter__(self) -> Iterator[Ref]:
        return iter(self._snapshot._flatten())

    def __len__(self) -> int:
        return len(self._snapshot._flatten())


class _Working:
    """The values of an evaluation: the previous snapshot plus what this run assigned."""

    def __init__(self, previous: Snapshot) -> None:
        self.previous = previous
        self.delta: dict[Ref, ResolvedValue] = {}
        self.gone: set[Ref] = set()
        self.touched: set[Ref] = set()

    def get(self, ref: Ref) -> ResolvedValue | None:
        found = self.delta.get(ref)
        if found is not None:
            return found
        if ref in self.gone:
            return None
        return self.previous._lookup(ref)

    def __getitem__(self, ref: Ref) -> ResolvedValue:
        found = self.get(ref)
        if found is None:
            raise KeyError(ref)
        return found

    def __contains__(self, ref: Ref) -> bool:
        return self.get(ref) is not None

    def __setitem__(self, ref: Ref, value: ResolvedValue) -> None:
        self.touched.add(ref)
        self.gone.discard(ref)
        self.delta[ref] = value

    def remove(self, ref: Ref) -> None:
        self.touched.add(ref)
        self.delta.pop(ref, None)
        self.gone.add(ref)

    def result(self) -> Snapshot:
        return Snapshot._layer(
            self.previous, self.delta, frozenset(self.gone), frozenset(self.touched)
        )


def evaluate_all(
    parameters: Mapping[Ref, Parameter],
    graph: DependencyGraph,
    units: UnitSystem,
) -> Snapshot:
    """Full evaluation in topological order; reference implementation for tests."""
    return evaluate_incremental(Snapshot({}), parameters, graph, parameters, units)


def evaluate_incremental(
    previous: Snapshot,
    parameters: Mapping[Ref, Parameter],
    graph: DependencyGraph,
    changed: Iterable[Ref],
    units: UnitSystem,
    mounts: Collection[str] = (),
) -> Snapshot:
    """Re-evaluate only the transitive dependents of ``changed``.
    ``mounts`` names the namespaces that are mounts, where ``root`` is the mount's."""
    run = _Run(previous, parameters, graph, units, mounts)
    return run.execute(changed)


class _Run:
    """One evaluation: the working values start as the previous ones and are replaced."""

    def __init__(
        self,
        previous: Snapshot,
        parameters: Mapping[Ref, Parameter],
        graph: DependencyGraph,
        units: UnitSystem,
        mounts: Collection[str] = (),
    ) -> None:
        self.values = _Working(previous)
        self.parameters = parameters
        self.graph = graph
        self.units = units
        self.mounts = mounts

    # --- driver ----------------------------------------------------------------------
    def execute(self, changed: Iterable[Ref]) -> Snapshot:
        nominal: dict[Ref, None] = {}
        field_owners: dict[Ref, None] = {}
        queue: list[Ref] = []
        for ref in changed:
            if ref in self.parameters:
                nominal[ref] = None
            else:
                self.values.remove(ref)  # deleted
            queue.append(ref)
        while queue:  # one search for all the changes: each node is visited once
            current = queue.pop()
            for node in self.graph.dependents(current):
                if isinstance(node, FieldRef):
                    field_owners[node.ref] = None
                elif node in self.parameters and node not in nominal:
                    nominal[node] = None
                    queue.append(node)
        for ref in nominal:  # the fields of every re-evaluated parameter
            field_owners[ref] = None
        for ref in [r for r in field_owners if r not in self.parameters]:
            del field_owners[ref]

        self._nominals(nominal)
        self._fields(field_owners)
        notices: dict[Ref, None] = dict(field_owners)
        for ref in field_owners:
            for node in self.graph.dependents(ref):
                if isinstance(node, Ref) and node in self.parameters:
                    notices[node] = None
        self._notices(notices)
        return self.values.result()

    # --- pass 1: nominals ------------------------------------------------------------
    def _nominals(self, dirty: Collection[Ref]) -> None:
        order, cycles = self.graph.plan(dirty)
        in_order = set(order)
        for cycle in cycles:
            path = [str(node) for node in cycle]
            for node in cycle:
                if isinstance(node, Ref) and node in self.parameters:
                    error = ErrorInfo.of(CycleError([*path, path[0]]))
                    unit = self._declared_unit(self.parameters[node])
                    self.values[node] = ResolvedValue(None, unit, Status.ERROR, error)
        for ref in order:
            if isinstance(ref, Ref):
                self.values[ref] = self._nominal(ref, self.parameters[ref])
        for ref in dirty:  # parameters the graph does not know (evaluate without edges)
            if ref not in in_order and ref in self.parameters and ref not in self.values:
                self.values[ref] = self._nominal(ref, self.parameters[ref])

    def _nominal(self, ref: Ref, param: Parameter) -> ResolvedValue:
        depends: set[Ref] = set()
        try:
            expression = parse(param.expression)
            raw = evaluate(expression, self._resolver(ref, depends), self.units)
            value, unit = self._finish(raw, param, param.unit)
        except _EVALUATION_ERRORS as error:
            info = ErrorInfo.of(error)
            unit = self._declared_unit(param)
            return ResolvedValue(None, unit, Status.ERROR, info, frozenset(depends))
        return ResolvedValue(value, unit, Status.OK, None, frozenset(depends))

    def _declared_unit(self, param: Parameter) -> str | None:
        """The unit a value in error keeps: the declared one, as a value has it."""
        if not param.unit:
            return None
        try:
            return self.units.format_unit(self.units.parse_unit(param.unit)) or None
        except UnitError:
            return None  # the expression's error says enough

    def _resolver(
        self,
        origin: Ref,
        depends: set[Ref] | None = None,
        overrides: Mapping[Ref, Any] | None = None,
    ) -> Callable[[str], Any]:
        def resolve(text: str) -> Any:
            target = resolve_reference(text, origin, self.mounts)
            if is_constant(target):
                try:
                    return self.units.constant(target.name)
                except UnitError:
                    raise UnresolvedReferenceError(str(target)) from None
            if depends is not None:
                depends.add(target)
            if overrides is not None and target in overrides:
                return overrides[target]
            entry = self.values.get(target)
            if entry is None:
                raise UnresolvedReferenceError(str(target))
            if entry.value is None:
                raise UpstreamError(str(target))
            if entry.unit:
                return self.units.quantity(entry.value, entry.unit)
            return entry.value

        return resolve

    def _finish(
        self,
        raw: Any,
        param: Parameter,
        unit: str | None,
    ) -> tuple[Any, str | None]:
        """Coerce ``raw`` to the type and unit of ``param``."""
        target = unit or None
        is_quantity = hasattr(raw, "magnitude") and hasattr(raw, "unit")
        if param.type is ParamType.STR:
            if not isinstance(raw, str):
                raise EvaluationError(f"expected text, got {_describe(raw)}")
            return raw, None
        if param.type is ParamType.BOOL:
            if not isinstance(raw, bool):
                raise EvaluationError(f"expected a boolean, got {_describe(raw)}")
            return raw, None
        if isinstance(raw, bool | str):
            raise EvaluationError(f"expected a number, got {_describe(raw)}")
        text: str | None
        if is_quantity:
            if target is not None:
                converted = self.units.to(raw, target)
                text = self.units.format_unit(self.units.parse_unit(target)) or None
            else:
                converted, text = raw, self.units.format_unit(raw.unit) or None
            magnitude = converted.magnitude
        else:
            magnitude, text = raw, None
            if target is not None and not self.units.is_dimensionless(target):
                raise UnitError(
                    f"the expression has no unit but the parameter declares {target!r}; "
                    f"write the unit, e.g. 5[{target}]"
                )
            if target is not None and self.units.is_angle(target):
                raise UnitError(
                    f"the expression has no unit but the parameter declares {target!r}, and a"
                    " plain value may be radians or turns; write the unit, e.g. * 1[rad]"
                )
            if target is not None:
                text = self.units.format_unit(self.units.parse_unit(target)) or None
        if isinstance(magnitude, float) and not math.isfinite(magnitude):
            # inf and nan are not values: 1e308 * 10, or the difference of two of them.
            raise EvaluationError("the result is not finite")
        if param.type is ParamType.INT:
            whole = round(magnitude)
            # A conversion may leave float noise (0.1[m] * 3 is 300.00000000000006 mm).
            if not close(magnitude, whole):
                raise EvaluationError(f"{magnitude} is not an integer")
            return whole, text
        return float(magnitude), text

    # --- pass 2: fields --------------------------------------------------------------
    def _fields(self, owners: Collection[Ref]) -> None:
        for ref in owners:
            param = self.parameters[ref]
            entry = self.values.get(ref)
            if entry is None or entry.value is None:
                continue  # the nominal is in error
            if not any((param.tolerance, param.uncertainty, param.min, param.max)):
                if entry.status is not Status.OK or any(
                    getattr(entry, name) is not None for name in FIELDS
                ):
                    self.values[ref] = _clean(entry)
                continue
            resolved: dict[str, Any] = {}
            error: ErrorInfo | None = None
            for name in FIELDS:
                try:
                    resolved[name] = self._field(ref, param, entry, name)
                except _EVALUATION_ERRORS as caught:
                    error = error or ErrorInfo.of(caught, field=name)
                    resolved[name] = None
            self.values[ref] = dataclasses.replace(
                entry,
                status=Status.ERROR if error else Status.OK,
                error=error,
                notices=(),
                **resolved,
            )

    def _field(self, ref: Ref, param: Parameter, entry: ResolvedValue, name: str) -> Any:
        """A field in the unit of the value; a deviation (tolerance, uncertainty) is a
        difference, so for a point (``degC``) it is in ``delta_degC``."""
        unit = entry.unit
        if unit is not None and name in ("tolerance", "uncertainty"):
            unit = difference_unit(self.units, unit)

        def number(text: str) -> float:
            expression = parse(text)
            raw = evaluate(expression, self._resolver(ref), self.units)
            is_quantity = hasattr(raw, "magnitude") and hasattr(raw, "unit")
            if entry.unit is None and is_quantity:
                # The nominal is a plain number: 50[percent] is 0.5, and 5[m] is an error.
                raw = self.units.to(raw, "1").magnitude
            elif unit != entry.unit and is_quantity and (raw - raw).unit != raw.unit:
                written = self.units.format_unit(raw.unit)
                raise UnitError(
                    f"the {name} is a difference of two values: write it in {unit!r}"
                    f" (not {written!r}), e.g. 2[{unit}]"
                )
            return float(self._finish(raw, _NUMBER, unit)[0])

        if name == "tolerance":
            if param.tolerance is None:
                return None
            return (number(param.tolerance[0]), number(param.tolerance[1]))
        text = getattr(param, name)
        return None if text is None else number(text)

    # --- pass 3: notices -------------------------------------------------------------
    def _notices(self, targets: Collection[Ref]) -> None:
        for ref in targets:
            entry = self.values.get(ref)
            param = self.parameters.get(ref)
            if entry is None or param is None or entry.value is None or entry.error is not None:
                continue
            found, checked = self._consistency_notices(entry)
            found += self._bounds_notices(checked)
            found += self._induced_notices(ref, param, checked)
            if found or entry.notices:
                self.values[ref] = dataclasses.replace(entry, notices=tuple(found))

    @staticmethod
    def _consistency_notices(entry: ResolvedValue) -> tuple[list[Notice], ResolvedValue]:
        """Fields that contradict themselves, and ``entry`` without them.

        The other checks run on what is left: a value cannot be compared with bounds
        that cross, nor a tolerance range measured when its deviations are swapped.
        """
        found: list[Notice] = []
        amount = functools.partial(_amount, unit=entry.unit)
        if entry.tolerance is not None and _below(*entry.tolerance):
            upper, lower = entry.tolerance
            message = f"the upper deviation {amount(upper)} is below the lower one {amount(lower)}"
            found.append(Notice(NoticeCode.INVERTED_TOLERANCE, message))
            entry = dataclasses.replace(entry, tolerance=None)
        if entry.min is not None and entry.max is not None and _below(entry.max, entry.min):
            message = f"the minimum {amount(entry.min)} is above the maximum {amount(entry.max)}"
            found.append(Notice(NoticeCode.INCONSISTENT_BOUNDS, message))
            entry = dataclasses.replace(entry, min=None, max=None)
        if entry.uncertainty is not None and _below(entry.uncertainty, 0):
            message = f"the uncertainty {amount(entry.uncertainty)} is negative"
            found.append(Notice(NoticeCode.NEGATIVE_UNCERTAINTY, message))
            entry = dataclasses.replace(entry, uncertainty=None)
        return found, entry

    @staticmethod
    def _bounds_notices(entry: ResolvedValue) -> list[Notice]:
        value = entry.value
        if not isinstance(value, int | float) or isinstance(value, bool):
            return []
        low, high = entry.min, entry.max
        amount = functools.partial(_amount, unit=entry.unit)
        if high is not None and _below(high, value):
            message = f"{amount(value)} is above the maximum {amount(high)}"
            return [Notice(NoticeCode.OUT_OF_BOUNDS, message)]
        if low is not None and _below(value, low):
            message = f"{amount(value)} is below the minimum {amount(low)}"
            return [Notice(NoticeCode.OUT_OF_BOUNDS, message)]
        if entry.tolerance is not None:
            top, bottom = _shift(value, entry.tolerance[0]), _shift(value, entry.tolerance[1])
            if high is not None and _below(high, top):
                message = (
                    f"{amount(value)} can reach {amount(top)} within its tolerance, above the "
                    f"maximum {amount(high)}"
                )
                return [Notice(NoticeCode.TOLERANCE_OUT_OF_BOUNDS, message)]
            if low is not None and _below(bottom, low):
                message = (
                    f"{amount(value)} can reach {amount(bottom)} within its tolerance, below the "
                    f"minimum {amount(low)}"
                )
                return [Notice(NoticeCode.TOLERANCE_OUT_OF_BOUNDS, message)]
        return []

    def _induced_notices(self, ref: Ref, param: Parameter, entry: ResolvedValue) -> list[Notice]:
        if entry.tolerance is None and entry.uncertainty is None:
            return []
        inputs = [
            (dep, self.values[dep])
            for dep in sorted(self.graph.dependencies(ref))
            if dep in self.values and isinstance(self.values[dep].value, int | float)
        ]
        found: list[Notice] = []
        if entry.tolerance is not None:
            declared = entry.tolerance[0] - entry.tolerance[1]
            induced = self._induced(ref, param, entry, inputs, "tolerance")
            if induced is not None and declared < induced * (1 - 1e-9):
                found.append(
                    Notice(
                        NoticeCode.TOLERANCE_TIGHTER_THAN_INPUTS,
                        f"the tolerance range {_amount(declared, entry.unit)} is narrower "
                        f"than the {_amount(induced, entry.unit)} its inputs give in the worst "
                        "case",
                    )
                )
        if entry.uncertainty is not None:
            induced = self._induced(ref, param, entry, inputs, "uncertainty")
            if induced is not None and entry.uncertainty < induced * (1 - 1e-9):
                found.append(
                    Notice(
                        NoticeCode.UNCERTAINTY_LOWER_THAN_INPUTS,
                        f"the uncertainty {_amount(entry.uncertainty, entry.unit)} is lower "
                        f"than the {_amount(induced, entry.unit)} propagated from its inputs",
                    )
                )
        return found

    def _induced(
        self,
        ref: Ref,
        param: Parameter,
        entry: ResolvedValue,
        inputs: list[tuple[Ref, ResolvedValue]],
        kind: str,
    ) -> float | None:
        """Worst-case range (tolerance) or RSS (uncertainty) induced by direct inputs."""
        terms: list[float] = []
        expression = parse(param.expression)
        for dep, value in inputs:
            spread = (
                value.tolerance[0] - value.tolerance[1]
                if kind == "tolerance" and value.tolerance is not None
                else value.uncertainty
                if kind == "uncertainty"
                else None
            )
            if not spread:
                continue
            slope = self._slope(ref, param, expression, entry, dep, value)
            if slope is None:
                return None
            terms.append(abs(slope) * spread)
        if not terms:
            return None
        if kind == "tolerance":
            return sum(terms)
        return math.sqrt(sum(t * t for t in terms))

    def _slope(
        self,
        ref: Ref,
        param: Parameter,
        expression: Expression,
        entry: ResolvedValue,
        dep: Ref,
        value: ResolvedValue,
    ) -> float | None:
        """Numeric derivative of the parameter with respect to one input (central)."""
        assert isinstance(value.value, int | float)
        step = max(abs(value.value), 1.0) * _RELATIVE_STEP
        results: list[float] = []
        for sign in (1, -1):
            shifted = value.value + sign * step
            quantity: Any = self.units.quantity(shifted, value.unit) if value.unit else shifted
            try:
                raw = evaluate(
                    expression, self._resolver(ref, overrides={dep: quantity}), self.units
                )
                results.append(float(self._finish(raw, _NUMBER, entry.unit)[0]))
            except _EVALUATION_ERRORS:
                return None
        return (results[0] - results[1]) / (2 * step)


_EVALUATION_ERRORS = (CosmovarsError, ArithmeticError, TypeError, ValueError)
_NUMBER = Parameter("_number", "0")


def _clean(entry: ResolvedValue) -> ResolvedValue:
    return dataclasses.replace(
        entry, status=Status.OK, error=None, tolerance=None, uncertainty=None, min=None, max=None
    )


def _below(a: float, b: float) -> bool:
    """``a < b`` under the comparison rule of expressions (``close``)."""
    return a < b and not close(a, b)


def _shift(value: float, deviation: float) -> float:
    """``value + deviation``, exactly 0 when they cancel under the comparison rule (a sum
    such as ``0.007 - 0.007`` leaves a residue of 1e-18 that a message would show)."""
    return 0.0 if close(value, -deviation) else value + deviation


def _amount(value: float, unit: str | None) -> str:
    """A value for messages: six significant digits and the unit (``"15.5203 mm"``)."""
    return f"{value:.6g} {unit}" if unit else f"{value:.6g}"


def _describe(value: Any) -> str:
    return {bool: "a boolean", str: "text"}.get(
        type(value), "a number" if value is not None else "nothing"
    )


__all__ = ["Snapshot", "evaluate_all", "evaluate_incremental"]
