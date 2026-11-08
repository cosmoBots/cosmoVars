"""Angle study (docs/studies/units.md §9.1.9): one drivetrain, two treatments of the angle.

Run with ``uv run python docs/studies/angles-drivetrain-example.py`` (needs the astropy extra).
First the engine (option H, ADR-0004), then astropy (angle kept as a full dimension).
"""

import math

import astropy.units as u

from cosmovars import ParamType, Store

print("=== ENGINE (option H: angle checked only where the rest is a power of time) ===")
s = Store()
s.create_table("motor")
s.create_table("rueda")
s.create_table("red")
m, w, r = s.table("motor"), s.table("rueda"), s.table("red")
m.set("n", "1500[rpm]", unit="rpm")
m.set("par", "8[N*m]", unit="N*m")
m.set("i", "12")
m.set("eta", "0.92")
m.set("n_sal", "n / i", unit="rpm")
m.set("omega_sal", "n_sal", unit="rad/s")
m.set("par_sal", "par * i * eta", unit="N*m")
m.set("p_sal", "par_sal * omega_sal", unit="W")
w.set("radio", "0.15[m]", unit="m")
w.set("v", "motor.omega_sal * radio", unit="m/s")
w.set("a_c", "motor.omega_sal**2 * radio", unit="m/s**2")
r.set("f", "50[Hz]", unit="Hz")
r.set("polos", "2")
r.set("omega_e", "f * 1[rev]", unit="rad/s")  # one cycle is one turn: 2*pi*f
r.set("n_sinc", "f / polos * 1[rev]", unit="rpm")
r.set("n", "1450[rpm]", unit="rpm")
r.set("slip", "(n_sinc - n) / n_sinc")
for ref in [
    "motor.n_sal",
    "motor.omega_sal",
    "motor.par_sal",
    "motor.p_sal",
    "rueda.v",
    "rueda.a_c",
    "red.omega_e",
    "red.n_sinc",
    "red.slip",
]:
    v = s.snapshot()[ref]
    print(f"{ref:16s} {v.value:12.4f} {v.unit or ''}")

print()
print("Without saying whether a plain frequency is cycles or radians:")
s.create_table("x")
for name, expr, unit, typ in [
    ("omega_e", "2 * pi * red.f", "rad/s", None),
    ("n_sinc", "red.f / red.polos", "rpm", None),
    ("rpm_hz", "1000[rpm]", "Hz", None),
    ("same", "1000[rpm] == 1000[1/min]", None, ParamType.BOOL),
]:
    s.set(f"x.{name}", expr, unit=unit, type=typ or ParamType.FLOAT)
    print(f"x.{name:10s} ERROR {s.snapshot()[f'x.{name}'].error}")

print()
print("=== OPTION B: astropy keeps the angle (no dimensionless_angles) ===")
omega = (1500 / 12) * u.cycle / u.min
print("omega_sal =", omega.to(u.rad / u.s))
radio = 0.15 * u.m
for name, expr, target in [
    ("v = omega*r", omega.to(u.rad / u.s) * radio, u.m / u.s),
    ("P = T*omega", (8 * 12 * 0.92 * u.N * u.m) * omega.to(u.rad / u.s), u.W),
    ("a = omega**2*r", omega.to(u.rad / u.s) ** 2 * radio, u.m / u.s**2),
    ("omega_e = 2*pi*f", 2 * math.pi * (50 * u.Hz), u.rad / u.s),
    ("rpm -> Hz", 1000 * u.cycle / u.min, u.Hz),
]:
    try:
        print(f"{name:18s} ->", expr.to(target))
    except u.UnitConversionError:
        print(f"{name:18s} -> ERROR  (unit is {expr.unit})")
print("with the explicit factor: v =", (omega.to(u.rad / u.s) * radio / (1 * u.rad)).to(u.m / u.s))
print("omega_e = 2*pi*f*1 rad :", (2 * math.pi * (50 * u.Hz) * (1 * u.rad)).to(u.rad / u.s))
print("n_sinc 50 Hz / 2 -> cycle/min ?", end=" ")
try:
    print((50 * u.Hz / 2).to(u.cycle / u.min))
except u.UnitConversionError:
    print(
        "ERROR; (50*Hz/2*1 cycle).to(cycle/min) =",
        (50 * u.Hz / 2 * (1 * u.cycle)).to(u.cycle / u.min),
    )
