"""Default units complete bare literals when expressions are saved (ADR-0018, REQ-UNI-010)."""

from __future__ import annotations

import pytest

from cosmovars import ErrorCode, ModelError, ParamType, Status, Store, UnitError
from cosmovars.units import ENGINEERING_DEFAULTS, SI_DEFAULTS
from tests.support import error_code

pytestmark = [pytest.mark.milestone("M1"), pytest.mark.req("REQ-UNI-010")]


def store_with(*units: str) -> Store:
    s = Store(default_units=units)
    s.create_table("t")
    s.set("t.largo", "2[m]", unit="m")
    return s


def saved(s: Store, ref: str) -> str:
    return s.parameter(ref).expression


# --- configuration -------------------------------------------------------------------
def test_a_new_store_has_no_default_units(store: Store) -> None:
    assert store.default_units() == ()
    store.set("t.largo", "2[m]", unit="m")
    store.set("t.p", "largo + 5")
    assert saved(store, "t.p") == "largo + 5"
    assert error_code(store.snapshot()["t.p"]) is ErrorCode.UNIT


@pytest.mark.parametrize("preset", [SI_DEFAULTS, ENGINEERING_DEFAULTS])
def test_presets_are_valid_unit_lists(preset: tuple[str, ...]) -> None:
    assert Store(default_units=preset).default_units() == preset


def test_setting_default_units_is_a_revision() -> None:
    s = Store()
    s.set_default_units(["mm", "deg"])
    assert s.head == 1
    assert s.default_units() == ("mm", "deg")
    s.set_default_units(["mm", "deg"])  # no change, no revision
    assert s.head == 1


def test_default_units_roll_back_with_the_transaction() -> None:
    s = Store(default_units=["mm"])

    def failing_transaction() -> None:
        with s.transaction():
            s.set_default_units(["m"])
            raise RuntimeError

    with pytest.raises(RuntimeError):
        failing_transaction()
    assert s.default_units() == ("mm",)


@pytest.mark.parametrize(
    ("units", "error"),
    [
        (["mm", "m"], ModelError),  # same dimension
        (["rpm", "deg/s"], ModelError),  # same dimension (angle per time)
        (["degC"], ModelError),
        (["delta_degC"], ModelError),
        (["percent"], ModelError),
        (["furlong"], UnitError),
    ],
)
def test_invalid_default_units(units: list[str], error: type[Exception]) -> None:
    with pytest.raises(error):
        Store(default_units=units)


def test_turns_and_plain_frequencies_are_different_dimensions() -> None:
    assert Store(default_units=["rpm", "Hz", "deg"]).default_units() == ("rpm", "Hz", "deg")


# --- completion when saving ----------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("largo + 5", "largo + 5[mm]"),  # the default unit, not the unit of largo (m)
        ("5 + largo", "5[mm] + largo"),
        ("-5 + largo", "-5[mm] + largo"),
        ("largo - 5 + 3", "largo - 5[mm] + 3[mm]"),
        ("(largo +\n 5)", "(largo +\n 5[mm])"),
        ("sin(30)", "sin(30[deg])"),
        ("90[deg] + 1", "90[deg] + 1[deg]"),
        ("2 * largo", "2 * largo"),
        ("largo / 2", "largo / 2"),
        ("largo ** 2", "largo ** 2"),
        ("max(largo, 2)", "max(largo, 2)"),
        ("2 + 3", "2 + 3"),
        ("sin(pi / 6)", "sin(pi / 6)"),
        ("largo + nada", "largo + nada"),
    ],
)
def test_literals_completed_on_save(text: str, expected: str) -> None:
    s = store_with("mm", "deg")
    s.set("t.p", text)
    assert saved(s, "t.p") == expected


def test_completed_values() -> None:
    s = store_with("mm", "deg")
    s.set("t.p", "largo + 5", unit="mm")
    s.set("t.s", "sin(30)")
    assert s.value("t.p") == pytest.approx(2005)
    assert s.value("t.s") == pytest.approx(0.5)


def test_comparisons() -> None:
    s = store_with("mm")
    s.set("t.ok", "100 < largo < 3000", type=ParamType.BOOL)
    assert saved(s, "t.ok") == "100[mm] < largo < 3000[mm]"
    assert s.value("t.ok") is True


def test_dimension_without_default_is_left_alone() -> None:
    s = store_with("deg")
    s.set("t.p", "largo + 5")
    assert saved(s, "t.p") == "largo + 5"
    assert s.snapshot()["t.p"].status is Status.ERROR


def test_declared_unit_wins_for_a_bare_literal() -> None:
    s = store_with("mm")
    s.set("t.p", "3", unit="m")
    assert saved(s, "t.p") == "3[m]"


def test_pending_definitions_in_a_transaction() -> None:
    s = store_with("mm")
    with s.transaction():
        s.set("t.x", "3[m]", unit="m")
        s.set("t.y", "x + 7")
    assert saved(s, "t.y") == "x + 7[mm]"
    assert s.value("t.y") == pytest.approx(3.007)


def test_fields_are_completed() -> None:
    s = store_with("mm")
    s.set("t.p", "10", unit="mm", tolerance="0.1", min="largo - 1", max="3000")
    p = s.parameter("t.p")
    assert p.tolerance == ("0.1[mm]", "-(0.1[mm])")
    assert (p.min, p.max) == ("largo - 1[mm]", "3000[mm]")
    assert s.snapshot()["t.p"].tolerance == (pytest.approx(0.1), pytest.approx(-0.1))


def test_changing_default_units_does_not_rewrite_saved_expressions() -> None:
    s = store_with("mm")
    s.set("t.p", "largo + 5")
    s.set_default_units(["m"])
    assert saved(s, "t.p") == "largo + 5[mm]"
    s.set("t.q", "largo + 5")
    assert saved(s, "t.q") == "largo + 5[m]"


def test_text_parameters_are_not_touched() -> None:
    s = store_with("mm")
    s.set("t.name", "'a' + 'b'", type=ParamType.STR)
    assert saved(s, "t.name") == "'a' + 'b'"
