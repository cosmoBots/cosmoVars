"""Parameters, tables and references (ADR-0002, ADR-0010)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ErrorCode,
    LockedParameterError,
    ModelError,
    Parameter,
    ParamType,
    Ref,
    Status,
    Store,
)
from cosmovars._names import (
    ALLOWED_FUNCTIONS,
    FUTURE_FUNCTIONS,
    MATH_CONSTANTS,
    RESERVED_NAMES,
)
from cosmovars.backends import OperationKind
from cosmovars.expr import parse
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")


@pytest.mark.req("REQ-PAR-001")
@pytest.mark.parametrize("name", ["1a", "a-b", "a b", "", "a.b", "ñ"])
def test_invalid_parameter_names_are_rejected(name: str) -> None:
    with pytest.raises(ModelError):
        Parameter(name, "1")


@pytest.mark.req("REQ-PAR-001")
@pytest.mark.parametrize("name", ["and", "True", "None", "pi", "e", "tau", "sin", "min", "const"])
def test_reserved_parameter_names_are_rejected(name: str) -> None:
    with pytest.raises(ModelError):
        Parameter(name, "1")


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-PAR-001")
def test_reserved_names_cover_the_language() -> None:
    assert ALLOWED_FUNCTIONS | MATH_CONSTANTS | {"const", "and", "True", "None"} <= RESERVED_NAMES
    assert {"sign", "clamp", "tanh", "interp", "db20"} <= RESERVED_NAMES  # future functions
    assert not FUTURE_FUNCTIONS & ALLOWED_FUNCTIONS  # reserved, not callable yet
    assert not {"match", "case", "type", "_"} & RESERVED_NAMES  # soft keywords stay valid


@pytest.mark.req("REQ-PAR-001")
@pytest.mark.parametrize("name", ["a", "_a", "largo_total", "L2", "type", "emax"])
def test_valid_parameter_names(name: str) -> None:
    assert Parameter(name, "1").name == name


@pytest.mark.req("REQ-PAR-002")
@pytest.mark.parametrize(
    ("expression", "type_", "expected"),
    [("3", ParamType.INT, 3), ("2.5", ParamType.FLOAT, 2.5), ('"x"', ParamType.STR, "x"),
     ("1 < 2", ParamType.BOOL, True)],
)  # fmt: skip
def test_parameter_types(store: Store, expression: str, type_: ParamType, expected: object) -> None:
    store.set("t.p", expression, type=type_)
    value = store.value("t.p")
    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.req("REQ-PAR-003")
@pytest.mark.parametrize("type_", [ParamType.STR, ParamType.BOOL])
def test_non_numeric_parameters_have_no_unit(type_: ParamType) -> None:
    with pytest.raises(ModelError):
        Parameter("p", '"x"', type=type_, unit="mm")


@pytest.mark.req("REQ-PAR-002")
@pytest.mark.parametrize("type_", ["str", "strr"])
def test_the_type_must_be_a_param_type(store: Store, type_: str) -> None:
    with pytest.raises(ModelError, match="must be a ParamType"):
        Parameter("p", '"x"', type=type_)  # type: ignore[arg-type]
    with pytest.raises(ModelError, match="must be a ParamType"):
        store.table("t").set("p", '"x"', type=type_)  # type: ignore[arg-type]


@pytest.mark.req("REQ-PAR-004")
def test_literal_is_an_expression_without_references() -> None:
    assert parse("1200[mm]").is_literal
    assert not parse("largo * 2").is_literal


@pytest.mark.req("REQ-PAR-005")
def test_description_tags_and_meta(store: Store) -> None:
    store.set("t.p", "1", description="espesor", tags={"geom", "panel"})
    param = store.parameter("t.p")
    assert param.description == "espesor"
    assert param.tags == frozenset({"geom", "panel"})
    assert dict(Parameter("p", "1", meta={"source": "ICD-12"}).meta) == {"source": "ICD-12"}


@pytest.mark.req("REQ-PAR-006")
def test_locked_parameter_cannot_be_edited(store: Store) -> None:
    store.set("t.g", "9.80665[m/s**2]", locked=True)
    with pytest.raises(LockedParameterError):
        store.set("t.g", "10[m/s**2]")
    with pytest.raises(LockedParameterError):
        store.delete("t.g")
    with pytest.raises(LockedParameterError):
        store.rename("t.g", "gravedad")


@pytest.mark.req("REQ-PAR-006")
def test_unlock_is_explicit(store: Store) -> None:
    store.set("t.g", "9.80665[m/s**2]")
    store.lock("t.g")
    with pytest.raises(LockedParameterError):
        store.set("t.g", "10[m/s**2]")
    store.unlock("t.g")
    store.set("t.g", "10[m/s**2]")
    assert store.parameter("t.g").locked is False


@pytest.mark.milestone("M4", step=1)
@pytest.mark.req("REQ-PAR-006", "REQ-VER-001")
def test_lock_changes_are_recorded(store: Store) -> None:
    store.set("t.g", "1")
    store.lock("t.g")
    store.unlock("t.g")
    kinds = [op.kind for rev in store.log()[:2] for op in rev.operations]
    assert kinds == [OperationKind.UNLOCK, OperationKind.LOCK]


@pytest.mark.req("REQ-PAR-007")
def test_resolved_value_is_separate_from_definition(store: Store) -> None:
    store.set("t.a", "2[m] * 3", unit="m")
    store.set("t.b", "1 / 0")
    ok, bad = store.snapshot()["t.a"], store.snapshot()["t.b"]
    assert (ok.value, ok.unit, ok.status, ok.error) == (6, "m", Status.OK, None)
    assert bad.status is Status.ERROR
    assert bad.error is not None
    assert store.parameter("t.a").expression == "2[m] * 3"


@pytest.mark.req("REQ-PAR-008")
def test_value_is_converted_to_declared_unit(store: Store) -> None:
    store.set("t.l", "1[m]", unit="mm")
    assert store.snapshot()["t.l"].value == pytest.approx(1000)


@pytest.mark.req("REQ-PAR-008")
@pytest.mark.parametrize(
    ("text", "unit", "stored"),
    [("120", "mm", "120[mm]"), ("-5", "mm", "-5[mm]"), ("0.5", "deg", "0.5[deg]")],
)
def test_bare_literal_takes_declared_unit(store: Store, text: str, unit: str, stored: str) -> None:
    store.set("t.l", text, unit=unit)
    assert store.parameter("t.l").expression == stored


@pytest.mark.req("REQ-PAR-008")
def test_bare_literal_without_declared_unit_is_kept(store: Store) -> None:
    store.set("t.n", "120")
    assert store.parameter("t.n").expression == "120"


@pytest.mark.req("REQ-PAR-008")
def test_dimensionless_expression_with_declared_unit_is_an_error(store: Store) -> None:
    store.set("t.l", "2 * 60", unit="mm")
    assert store.parameter("t.l").expression == "2 * 60"
    result = store.snapshot()["t.l"]
    assert result.status is Status.ERROR
    assert error_code(result) is ErrorCode.UNIT


@pytest.mark.req("REQ-PAR-008")
def test_incompatible_declared_unit_is_an_error(store: Store) -> None:
    store.set("t.l", "1[s]", unit="mm")
    result = store.snapshot()["t.l"]
    assert result.status is Status.ERROR
    assert error_code(result) is ErrorCode.UNIT


@pytest.mark.req("REQ-TAB-005")
@pytest.mark.parametrize(
    ("text", "ref"),
    [("geom.ancho", Ref((), "geom", "ancho")), ("ns.geom.ancho", Ref(("ns",), "geom", "ancho"))],
)
def test_ref_parse_and_str_round_trip(text: str, ref: Ref) -> None:
    assert Ref.parse(text) == ref
    assert str(ref) == text


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-TAB-005")
def test_mixed_refs_sort_root_first() -> None:
    refs = [Ref(("ns",), "a", "x"), Ref((), "b", "y"), Ref((), "a", "z")]
    assert sorted(refs) == [Ref((), "a", "z"), Ref((), "b", "y"), Ref(("ns",), "a", "x")]


@pytest.mark.req("REQ-PAR-005")
def test_meta_is_written_through_set_and_read_only(store: Store) -> None:
    store.set("t.p", "1", meta={"source": "ICD-12"})
    assert dict(store.parameter("t.p").meta) == {"source": "ICD-12"}
    store.set("t.p", "2")  # None keeps it
    assert dict(store.parameter("t.p").meta) == {"source": "ICD-12"}
    with pytest.raises(TypeError):
        store.parameter("t.p").meta["source"] = "other"  # type: ignore[index]
    store.set("t.p", "2", meta={})
    assert dict(store.parameter("t.p").meta) == {}
    assert Parameter("p", "1", meta={"a": 1}) == Parameter("p", "1", meta={"a": 1})


@pytest.mark.req("REQ-PAR-004")
def test_texts_are_stored_without_surrounding_spaces(store: Store) -> None:
    """A cell pasted from a sheet often starts with a space, which Python reads as an indent."""
    store.set("t.p", "  5[mm] ", min=" 1[mm]", tolerance=(" 0.1[mm]", "-0.2[mm] "))
    param = store.parameter("t.p")
    assert param.expression == "5[mm]"
    assert param.min == "1[mm]"
    assert param.tolerance == ("0.1[mm]", "-0.2[mm]")
    assert store.value("t.p") == 5
    store.set("t.p", "5[mm]", min="  ")  # only spaces: cleared, like ""
    assert store.parameter("t.p").min is None
