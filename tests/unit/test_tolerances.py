"""Tolerances, uncertainty and bounds: stored and checked, never propagated (ADR-0017)."""

from __future__ import annotations

import pytest

from cosmovars import (
    ErrorCode,
    ModelError,
    NoticeCode,
    Parameter,
    ParamType,
    Status,
    Store,
)
from cosmovars.model import tolerance_pair
from tests.support import error_code

pytestmark = pytest.mark.milestone("M1")


def codes(store: Store, ref: str) -> set[NoticeCode]:
    return {n.code for n in store.snapshot()[ref].notices}


@pytest.fixture
def geom() -> Store:
    s = Store()
    s.create_table("geom")
    s.create_table("req")
    return s


@pytest.mark.milestone("M0")
@pytest.mark.req("REQ-PAR-009")
def test_symmetric_tolerance_shorthand() -> None:
    assert tolerance_pair("0.2[mm]") == ("0.2[mm]", "-(0.2[mm])")
    assert tolerance_pair(("-0.007[mm]", "-0.020[mm]")) == ("-0.007[mm]", "-0.020[mm]")


@pytest.mark.req("REQ-PAR-009")
def test_signed_deviations_allow_iso_fits(geom: Store) -> None:
    geom.set("geom.eje", "20[mm]", unit="mm", tolerance=("-0.007[mm]", "-0.020[mm]"))
    assert geom.parameter("geom.eje").tolerance == ("-0.007[mm]", "-0.020[mm]")
    assert geom.snapshot()["geom.eje"].tolerance == pytest.approx((-0.007, -0.020))


@pytest.mark.req("REQ-PAR-009", "REQ-PAR-012")
def test_tolerance_is_converted_to_the_declared_unit(geom: Store) -> None:
    geom.set("geom.ancho", "120[mm]", unit="mm", tolerance="0.02[cm]")
    assert geom.snapshot()["geom.ancho"].tolerance == pytest.approx((0.2, -0.2))


@pytest.mark.req("REQ-PAR-010")
def test_uncertainty_is_a_standard_deviation(geom: Store) -> None:
    geom.set("geom.ancho", "120[mm]", unit="mm", uncertainty="0.05[mm]")
    assert geom.snapshot()["geom.ancho"].uncertainty == pytest.approx(0.05)


@pytest.mark.req("REQ-PAR-011", "REQ-PAR-012")
def test_bounds_can_come_from_another_table(geom: Store) -> None:
    geom.set("req.ancho_max", "150[mm]", unit="mm")
    geom.set("geom.ancho", "120[mm]", unit="mm", min="0[mm]", max="req.ancho_max")
    assert geom.snapshot()["geom.ancho"].max == pytest.approx(150)
    geom.set("req.ancho_max", "100[mm]", unit="mm")
    assert NoticeCode.OUT_OF_BOUNDS in codes(geom, "geom.ancho")


@pytest.mark.req("REQ-PAR-012", "REQ-DEP-011")
def test_relative_tolerance_follows_the_nominal(geom: Store) -> None:
    geom.set("geom.r", "1000[ohm]", unit="ohm", tolerance="0.05 * r")  # ±5 %
    assert geom.snapshot()["geom.r"].status is Status.OK  # self-reference is not a cycle
    assert geom.snapshot()["geom.r"].tolerance == pytest.approx((50, -50))
    geom.set("geom.r", "2000[ohm]")
    assert geom.snapshot()["geom.r"].tolerance == pytest.approx((100, -100))


@pytest.mark.req("REQ-PAR-012")
def test_fields_are_not_propagated(geom: Store) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", tolerance="0.1[mm]", uncertainty="0.1[mm]")
    geom.set("geom.b", "a * 2", unit="mm")
    result = geom.snapshot()["geom.b"]
    assert (result.tolerance, result.uncertainty, result.notices) == (None, None, ())


@pytest.mark.req("REQ-PAR-012")
def test_broken_field_puts_the_parameter_in_error(geom: Store) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", tolerance="1[s]")
    assert geom.snapshot()["geom.a"].status is Status.ERROR
    geom.set("geom.b", "10[mm]", unit="mm", max="req.missing")
    error = geom.snapshot()["geom.b"].error
    assert error is not None
    assert error.code is ErrorCode.UNRESOLVED_REFERENCE
    assert "max" in str(error)
    assert error.field == "max"


@pytest.mark.req("REQ-PAR-012", "REQ-DEP-011")
def test_field_errors_do_not_reach_dependents(geom: Store) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", max="req.missing")
    geom.set("geom.b", "a * 2", unit="mm")
    assert geom.snapshot()["geom.a"].status is Status.ERROR
    assert geom.snapshot()["geom.a"].value == pytest.approx(10)  # the nominal is kept
    assert geom.snapshot()["geom.b"].status is Status.OK
    assert geom.value("geom.b") == pytest.approx(20)


@pytest.mark.req("REQ-DEP-011")
def test_crossed_bounds_are_not_a_cycle(geom: Store) -> None:
    geom.create_table("eje")
    geom.create_table("agujero")
    geom.set("eje.d", "19.98[mm]", unit="mm", max="agujero.d")
    geom.set("agujero.d", "20[mm]", unit="mm", min="eje.d")  # strict="cycles" accepts it
    assert geom.snapshot()["eje.d"].status is Status.OK
    assert geom.snapshot()["agujero.d"].status is Status.OK
    geom.set("agujero.d", "19.9[mm]", unit="mm")
    assert NoticeCode.OUT_OF_BOUNDS in codes(geom, "eje.d")


@pytest.mark.req("REQ-PAR-009", "REQ-PAR-010", "REQ-PAR-011")
@pytest.mark.parametrize("type_", [ParamType.STR, ParamType.BOOL])
def test_fields_only_for_numeric_parameters(type_: ParamType) -> None:
    with pytest.raises(ModelError):
        Parameter("p", '"x"', type=type_, tolerance=("1", "-1"))


@pytest.mark.req("REQ-PAR-013")
def test_bounds_violation_is_a_warning_not_an_error(geom: Store) -> None:
    geom.set("geom.a", "12[mm]", unit="mm", max="10[mm]")
    result = geom.snapshot()["geom.a"]
    assert result.status is Status.OK
    assert result.value == pytest.approx(12)
    assert codes(geom, "geom.a") == {NoticeCode.OUT_OF_BOUNDS}


@pytest.mark.req("REQ-PAR-013")
def test_tolerance_range_outside_bounds(geom: Store) -> None:
    geom.set("geom.a", "9.9[mm]", unit="mm", tolerance="0.2[mm]", max="10[mm]")
    assert codes(geom, "geom.a") == {NoticeCode.TOLERANCE_OUT_OF_BOUNDS}


@pytest.mark.req("REQ-PAR-013")
def test_a_tolerance_range_ending_at_zero_says_zero(geom: Store) -> None:
    geom.set("geom.hole", "20[mm]", unit="mm")
    geom.set("geom.pin", "19.993[mm]", unit="mm")
    geom.set(
        "geom.gap", "hole - pin", unit="mm", tolerance=("0.01[mm]", "-0.007[mm]"), min="0.005[mm]"
    )
    (notice,) = geom.snapshot()["geom.gap"].notices
    assert notice.message == (
        "0.007 mm can reach 0 mm within its tolerance, below the minimum 0.005 mm"
    )


@pytest.mark.req("REQ-PAR-013")
@pytest.mark.parametrize(("declared", "warned"), [("0.1[mm]", True), ("0.3[mm]", False)])
def test_tolerance_tighter_than_inputs(geom: Store, declared: str, warned: bool) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", tolerance="0.1[mm]")
    geom.set("geom.b", "10[mm]", unit="mm", tolerance="0.1[mm]")
    geom.set("geom.c", "a + b", unit="mm", tolerance=declared)  # worst case induces ±0.2
    assert (NoticeCode.TOLERANCE_TIGHTER_THAN_INPUTS in codes(geom, "geom.c")) is warned


@pytest.mark.req("REQ-PAR-013")
@pytest.mark.parametrize(("declared", "warned"), [("0.1[mm]", True), ("0.2[mm]", False)])
def test_uncertainty_lower_than_inputs(geom: Store, declared: str, warned: bool) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", uncertainty="0.1[mm]")
    geom.set("geom.b", "10[mm]", unit="mm", uncertainty="0.1[mm]")
    geom.set("geom.c", "a + b", unit="mm", uncertainty=declared)  # RSS induces 0.141
    assert (NoticeCode.UNCERTAINTY_LOWER_THAN_INPUTS in codes(geom, "geom.c")) is warned


@pytest.mark.req("REQ-PAR-013", "REQ-DEP-005")
def test_notices_follow_a_field_that_changes_through_a_reference(geom: Store) -> None:
    """``q`` changes the uncertainty of ``p`` but not its value: ``r`` is not re-evaluated,
    yet the notice that compares it with its inputs must follow."""
    geom.set("geom.q", "0.1[mm]", unit="mm")
    geom.set("geom.p", "10[mm]", unit="mm", uncertainty="q")
    geom.set("geom.r", "p * 2", unit="mm", uncertainty="0.5[mm]")  # inputs induce 0.2
    assert NoticeCode.UNCERTAINTY_LOWER_THAN_INPUTS not in codes(geom, "geom.r")
    geom.set("geom.q", "1[mm]")  # now they induce 2
    assert NoticeCode.UNCERTAINTY_LOWER_THAN_INPUTS in codes(geom, "geom.r")
    geom.set("geom.q", "0.1[mm]")
    assert NoticeCode.UNCERTAINTY_LOWER_THAN_INPUTS not in codes(geom, "geom.r")


@pytest.mark.req("REQ-PAR-013")
def test_notice_messages_are_readable(geom: Store) -> None:
    geom.set("geom.a", "15.52031432[mm]", unit="mm", max="8[mm]")
    geom.set("geom.b", "3", min="5")
    geom.set("geom.c", "55[mm]", unit="mm", tolerance=("0", "-0.8[mm]"), min="54.4[mm]")
    geom.set("geom.d", "10[mm]", unit="mm", tolerance="0.1[mm]", uncertainty="0.1[mm]")
    geom.set("geom.g", "10[mm]", unit="mm", tolerance="0.1[mm]", uncertainty="0.1[mm]")
    geom.set("geom.f", "d + g", unit="mm", tolerance="0.1[mm]", uncertainty="0.1[mm]")

    def messages(ref: str) -> list[str]:
        return [n.message for n in geom.snapshot()[ref].notices]

    assert messages("geom.a") == ["15.5203 mm is above the maximum 8 mm"]
    assert messages("geom.b") == ["3 is below the minimum 5"]
    assert messages("geom.c") == [
        "55 mm can reach 54.2 mm within its tolerance, below the minimum 54.4 mm"
    ]
    assert messages("geom.f") == [
        "the tolerance range 0.2 mm is narrower than the 0.4 mm its inputs give in the worst case",
        "the uncertainty 0.1 mm is lower than the 0.141421 mm propagated from its inputs",
    ]


@pytest.mark.req("REQ-PAR-013")
def test_no_warning_without_declared_tolerance(geom: Store) -> None:
    geom.set("geom.a", "10[mm]", unit="mm", tolerance="0.1[mm]")
    geom.set("geom.c", "a * 2", unit="mm")
    assert codes(geom, "geom.c") == set()


@pytest.mark.req("REQ-TAB-003", "REQ-DEP-011")
def test_rename_rewrites_field_expressions(geom: Store) -> None:
    geom.set("req.ancho_max", "150[mm]", unit="mm")
    geom.set("geom.ancho", "120[mm]", unit="mm", max="req.ancho_max", tolerance="0.01 * ancho")
    geom.rename("req.ancho_max", "limite")
    geom.rename("geom.ancho", "width")
    param = geom.parameter("geom.width")
    assert param.max == "req.limite"
    assert param.tolerance == ("0.01 * width", "-(0.01 * width)")


@pytest.mark.req("REQ-PAR-012")
def test_field_units_on_a_nominal_without_unit(geom: Store) -> None:
    """A plain nominal takes dimensionless fields by value and refuses any other unit."""
    geom.set("geom.fill", "0.3", max="50[percent]", tolerance="5[percent]")
    resolved = geom.snapshot()["geom.fill"]
    assert resolved.status is Status.OK
    assert resolved.max == pytest.approx(0.5)
    assert resolved.tolerance == pytest.approx((0.05, -0.05))
    assert not resolved.notices
    geom.set("geom.ratio", "3", min="5[m]")
    assert error_code(geom.snapshot()["geom.ratio"]) is ErrorCode.UNIT
    assert geom.snapshot()["geom.ratio"].min is None


@pytest.mark.req("REQ-PAR-009", "REQ-PAR-010", "REQ-PAR-011")
def test_fields_can_be_removed(geom: Store) -> None:
    geom.set(
        "geom.ancho",
        "10[mm]",
        tolerance="0.1[mm]",
        uncertainty="0.01[mm]",
        min="5[mm]",
        max="8[mm]",
    )
    assert codes(geom, "geom.ancho") == {NoticeCode.OUT_OF_BOUNDS}
    geom.set("geom.ancho", "10[mm]")  # None keeps them
    assert geom.parameter("geom.ancho").max == "8[mm]"
    geom.set("geom.ancho", "10[mm]", tolerance="", uncertainty="", min="", max="")
    param = geom.parameter("geom.ancho")
    assert (param.tolerance, param.uncertainty, param.min, param.max) == (None, None, None, None)
    resolved = geom.snapshot()["geom.ancho"]
    assert (resolved.tolerance, resolved.uncertainty, resolved.min, resolved.max) == (
        None,
        None,
        None,
        None,
    )
    assert not resolved.notices


@pytest.mark.req("REQ-PAR-013")
def test_contradictory_fields_are_notices(geom: Store) -> None:
    geom.set(
        "geom.a",
        "3[mm]",
        tolerance=("-0.2[mm]", "+0.1[mm]"),
        uncertainty="-1[mm]",
        min="5[mm]",
        max="1[mm]",
    )
    resolved = geom.snapshot()["geom.a"]
    assert resolved.status is Status.OK
    # Only the contradictions: the value is not compared with bounds that cross.
    assert codes(geom, "geom.a") == {
        NoticeCode.INVERTED_TOLERANCE,
        NoticeCode.INCONSISTENT_BOUNDS,
        NoticeCode.NEGATIVE_UNCERTAINTY,
    }
    messages = {n.code: n.message for n in resolved.notices}
    assert messages[NoticeCode.INCONSISTENT_BOUNDS] == "the minimum 5 mm is above the maximum 1 mm"
    geom.set(
        "geom.a", "3[mm]", tolerance="0.1[mm]", uncertainty="0.01[mm]", min="1[mm]", max="5[mm]"
    )
    assert not geom.snapshot()["geom.a"].notices
    geom.set("geom.b", "3[mm]", min="3[mm]", max="3[mm]", tolerance="0[mm]", uncertainty="0[mm]")
    assert not geom.snapshot()["geom.b"].notices  # equal bounds and zero spreads are fine


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-PAR-012")
def test_the_deviations_of_a_point_are_differences(geom: Store) -> None:
    """2[K] of tolerance on a temperature is 2 degrees either way, not -271.15 degC."""
    geom.set("geom.t", "20", unit="degC", tolerance="2[K]", uncertainty="0.9[delta_degF]")
    entry = geom.snapshot()["geom.t"]
    assert entry.tolerance == pytest.approx((2, -2))
    assert entry.uncertainty == pytest.approx(0.5)
    geom.set("geom.t", "20", unit="degC", min="0[degC]", max="300[K]")  # bounds are points
    entry = geom.snapshot()["geom.t"]
    assert (entry.min, entry.max) == pytest.approx((0, 26.85))


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-PAR-012")
def test_a_bare_deviation_of_a_point_takes_the_difference_unit(geom: Store) -> None:
    geom.set("geom.t", "20", unit="degC", tolerance="2", uncertainty="0.5")
    param = geom.parameter("geom.t")
    assert param.tolerance == ("2[delta_degC]", "-(2[delta_degC])")
    assert param.uncertainty == "0.5[delta_degC]"
    geom.set("geom.l", "20", unit="mm", tolerance="2")
    assert geom.parameter("geom.l").tolerance == ("2[mm]", "-(2[mm])")


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-PAR-012")
@pytest.mark.parametrize("field", ["tolerance", "uncertainty"])
def test_a_deviation_written_as_a_point_is_an_error(geom: Store, field: str) -> None:
    if field == "tolerance":
        geom.set("geom.t", "20", unit="degC", tolerance="2[degC]")
    else:
        geom.set("geom.t", "20", unit="degC", uncertainty="2[degC]")
    entry = geom.snapshot()["geom.t"]
    assert entry.status is Status.ERROR
    assert entry.error is not None
    assert entry.error.field == field
    assert "delta_degC" in entry.error.message


@pytest.mark.milestone("M4")
@pytest.mark.req("REQ-EXP-014")
def test_bounds_follow_the_comparison_rule(geom: Store) -> None:
    geom.set("geom.x", "300[mm]", unit="mm", min="0.1[m] * 3", max="0.1[m] * 3")
    assert codes(geom, "geom.x") == set()
    geom.set("geom.x", "300[mm]", unit="mm", tolerance="0", min="0.1[m] * 3", max="0.1[m] * 3")
    assert codes(geom, "geom.x") == set()
    geom.set("geom.x", "300.001[mm]", unit="mm", max="0.1[m] * 3")
    assert codes(geom, "geom.x") == {NoticeCode.OUT_OF_BOUNDS}
