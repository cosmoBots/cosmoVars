"""Angles under option H (ADR-0004, REQ-UNI-009).

The angle is erased where the SI erases it (``omega * r`` -> ``m/s``) and checked only
where the rest of the dimension is a power of time: there a plain value may mean cycles or
radians, so mixing it with an angular unit is an error and ``* 1[rev]`` / ``* 1[rad]`` says
which it is.
"""

from __future__ import annotations

import math

import pytest

from cosmovars import ErrorCode, ParamType, Status, Store
from tests.support import error_code

pytestmark = [pytest.mark.milestone("M1"), pytest.mark.req("REQ-UNI-009")]


def assert_angle_error(store: Store, ref: str) -> None:
    entry = store.snapshot()[ref]
    assert entry.status is Status.ERROR
    assert error_code(entry) is ErrorCode.UNIT
    assert "1[rad]" in str(entry.error)


# --- plain frequency vs angular velocity ---------------------------------------------
@pytest.mark.parametrize(
    ("text", "unit"),
    [
        ("1000[rpm]", "Hz"),
        ("10[Hz]", "rpm"),
        ("314[rad/s]", "Hz"),
        ("50[Hz]", "rad/s"),  # 2*pi forgotten: no longer silent
        ("2 * pi * 50[Hz]", "rad/s"),  # the engine cannot tell it from the line above
        ("2[m/s] / 0.5[m]", "rad/s"),
        ("1[rpm] + 1[Hz]", None),
    ],
)
def test_turns_and_plain_frequencies_do_not_mix(store: Store, text: str, unit: str | None) -> None:
    store.set("t.p", text, unit=unit)
    assert_angle_error(store, "t.p")


def test_comparing_turns_with_a_plain_frequency_is_an_error(store: Store) -> None:
    store.set("t.p", "1000[rpm] == 1000[1/min]", type=ParamType.BOOL)
    assert_angle_error(store, "t.p")


def test_mixing_a_plain_frequency_through_references(store: Store) -> None:
    store.set("t.n_sinc", "50[Hz] / 2", unit="1/min")
    store.set("t.n", "1450[rpm]", unit="rpm")
    store.set("t.slip", "(n_sinc - n) / n_sinc")
    assert_angle_error(store, "t.slip")


@pytest.mark.parametrize(
    ("text", "unit", "expected"),
    [
        ("50[Hz] * 1[rev]", "rpm", 3000),
        ("50[Hz] * 1[rev]", "rad/s", 100 * math.pi),
        ("50[Hz] * 2 * pi * 1[rad]", "rad/s", 100 * math.pi),
        ("1000[rpm] / 1[rev]", "Hz", 1000 / 60),
        ("2[m/s] / 0.5[m] * 1[rad]", "rad/s", 4),
        ("sqrt(100[N/m] / 1[kg]) * 1[rad]", "rad/s", 10),
        ("1500[rpm] * 2[min]", "rev", 3000),
    ],
)
def test_saying_whether_a_value_is_cycles_or_radians(
    store: Store, text: str, unit: str, expected: float
) -> None:
    store.set("t.p", text, unit=unit)
    assert store.value("t.p") == pytest.approx(expected)


def test_slip_with_the_synchronous_speed_in_turns(store: Store) -> None:
    store.set("t.n_sinc", "50[Hz] / 2 * 1[rev]", unit="rpm")
    store.set("t.n", "1450[rpm]", unit="rpm")
    store.set("t.slip", "(n_sinc - n) / n_sinc")
    assert store.value("t.slip") == pytest.approx(1 / 30)


# --- the angle is erased elsewhere -------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "unit", "expected"),
    [
        ("1000[rpm]", "rad/s", 1000 * 2 * math.pi / 60),
        ("1[rpm]", "deg/s", 6),
        ("50[Hz]", "1/min", 3000),
        ("10[rad/s] * 2[m]", "m/s", 20),
        ("8[N*m] * 10[rad/s]", "W", 80),
        ("(10[rad/s])**2 * 2[m]", "m/s**2", 200),
        ("8[N*m] * 1[rev]", "J", 16 * math.pi),
        ("30[deg] + 1[rad]", "deg", 30 + 180 / math.pi),
        ("1500[rpm] / 125[rpm]", None, 12),
    ],
)
def test_angle_is_erased_outside_pure_time(
    store: Store, text: str, unit: str | None, expected: float
) -> None:
    store.set("t.p", text, unit=unit)
    assert store.snapshot()["t.p"].notices == ()
    assert store.value("t.p") == pytest.approx(expected)


def test_undeclared_unit_keeps_the_angle(store: Store) -> None:
    store.set("t.v", "10[rad/s] * 2[m]")
    assert store.unit("t.v") == "rad*m/s"


# --- angles and plain numbers --------------------------------------------------------
@pytest.mark.parametrize("text", ["30[deg] + k", "k + 30[deg]", "k - 30[deg]"])
def test_angle_mixed_with_a_plain_number(store: Store, text: str) -> None:
    store.set("t.k", "2")
    store.set("t.p", text)
    assert_angle_error(store, "t.p")


def test_comparing_an_angle_with_a_plain_number(store: Store) -> None:
    store.set("t.k", "2")
    store.set("t.p", "30[deg] > k", type=ParamType.BOOL)
    assert_angle_error(store, "t.p")


def test_ratio_converted_to_an_angle(store: Store) -> None:
    store.set("t.p", "0.3[m] / 0.15[m]", unit="rad")
    assert_angle_error(store, "t.p")
    store.set("t.p", "0.3[m] / 0.15[m] * 1[rad]", unit="rad")
    assert store.value("t.p") == pytest.approx(2)


def test_plain_number_for_a_declared_angle(store: Store) -> None:
    store.set("t.a", "2 * 3", unit="deg")
    assert_angle_error(store, "t.a")


def test_bare_literal_is_completed(store: Store) -> None:
    store.set("t.a", "5", unit="deg")
    assert store.parameter("t.a").expression == "5[deg]"
    assert store.value("t.a") == 5


@pytest.mark.req("REQ-UNI-005")
@pytest.mark.parametrize(
    ("text", "expected"),
    [("sin(30[deg])", 0.5), ("sin(pi / 6)", 0.5), ("sin(500[mm] / 1[m])", math.sin(0.5))],
)
def test_trigonometry_takes_angles_and_plain_values(
    store: Store, text: str, expected: float
) -> None:
    store.set("t.p", text)
    assert store.value("t.p") == pytest.approx(expected)


def test_unit_accessor(store: Store) -> None:
    store.set("t.l", "1[m]", unit="mm")
    store.set("t.n", "3")
    assert store.unit("t.l") == "mm"
    assert store.unit("t.n") == ""
    assert store.table("t").unit("l") == "mm"
