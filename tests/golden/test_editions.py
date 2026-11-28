"""Editions of the native catalogues: units and constants (ADR-0016).

``tests/golden/semantics/`` keeps a copy of every edition: ``units-<N>.json`` and
``constants-<name>.json``. The rules, checked here:

* The catalogue of units is exactly the copy of ``UNITS_EDITION``: any change, adding a
  unit or a prefix too, needs a new edition (and its copy).
* A compatible edition (``UNITS_COMPATIBLE``) only gains names: every name it read, also
  with a prefix, reads the same now, and no new name was readable in it (``kt`` is a
  kilotonne, so a knot cannot be ``kt``).
* The constants of ``CONSTANTS_EDITION`` only gain names: a value never changes within an
  edition (a new value is a new edition, which stores take with ``adopt_semantics``).

After a deliberate change, write the copy of the current editions::

    uv run python -m tests.golden.test_editions
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from cosmovars import semantics
from cosmovars.units import native

pytestmark = [pytest.mark.milestone("M4"), pytest.mark.req("REQ-SEM-010")]

FOLDER = Path(__file__).parent / "semantics"


def units_file(edition: int) -> Path:
    return FOLDER / f"units-{edition}.json"


def constants_file(edition: str) -> Path:
    return FOLDER / f"constants-{edition}.json"


def unit_catalogue() -> dict[str, Any]:
    """The current catalogue of units, as its copy holds it: dimensions by name (so that a
    new dimension does not move the others), exact factors and offsets as text."""
    system = native.create()
    units = {}
    for name, unit in system._units.items():
        dims = {d: str(e) for d, e in zip(native.BASE_DIMENSIONS, unit.dims, strict=True) if e}
        entry: dict[str, Any] = {"factor": str(unit.factor), "dims": dims}
        if unit.offset:
            entry["offset"] = str(unit.offset)
        if unit.level is not None:  # an absolute level (edition 3 on)
            ref_dims = zip(native.BASE_DIMENSIONS, unit.level.dims, strict=True)
            entry["level"] = {
                "k": str(unit.level.k),
                "reference": str(unit.level.reference),
                "reference_dims": {d: str(e) for d, e in ref_dims if e},
            }
        if unit.prefixes == native.PREFIX_GROUPS["+"]:
            entry["prefixable"] = True  # the SI prefixes
        elif unit.prefixes == native.PREFIX_GROUPS["+i"]:
            entry["prefixes"] = "information"
        else:
            assert not unit.prefixes, f"{name}: a group of prefixes the copy does not know"
        units[name] = entry
    prefixes = {name: str(factor) for name, factor in native.PREFIXES.items()}
    binary = {name: str(factor) for name, factor in native.BINARY_PREFIXES.items()}
    return {
        "edition": semantics.UNITS_EDITION,
        "prefixes": prefixes,
        "binary_prefixes": binary,
        "units": units,
    }


def constant_catalogue() -> dict[str, Any]:
    constants = {name: list(value) for name, value in native.CONSTANTS.items()}
    return {"edition": semantics.CONSTANTS_EDITION, "constants": constants}


def load(file: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(file.read_text(encoding="utf-8"))
    return data


def readings(catalogue: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    """Every name a catalogue reads, with a prefix too, and what it means: SI factor,
    dimensions, offset and level."""
    found = {}
    for name, unit in catalogue["units"].items():
        meaning = (unit["factor"], unit["dims"], unit.get("offset", "0"), unit.get("level"))
        found[name] = meaning
    si = catalogue["prefixes"]
    groups = {  # the prefixes of each group, as edition 2 defines them (edition 1: SI only)
        "si": si,
        "information": {p: f for p, f in si.items() if Fraction(f) >= 1000}
        | catalogue.get("binary_prefixes", {}),
    }
    for name, unit in catalogue["units"].items():
        group = "si" if unit.get("prefixable") else unit.get("prefixes")
        if group is None:
            continue
        for prefix, factor in groups[group].items():
            scaled = str(Fraction(factor) * Fraction(unit["factor"]))
            found.setdefault(prefix + name, (scaled, unit["dims"], "0", None))
    return found


def test_the_units_are_the_copy_of_their_edition() -> None:
    file = units_file(semantics.UNITS_EDITION)
    assert file.is_file(), f"no copy of units edition {semantics.UNITS_EDITION}: write it"
    assert unit_catalogue() == load(file), (
        "the catalogue of units changed: bump UNITS_EDITION, keep the old one in "
        "UNITS_COMPATIBLE if it is compatible, and write the copy of the new edition"
    )


@pytest.mark.parametrize("edition", sorted(semantics.UNITS_COMPATIBLE))
def test_a_compatible_edition_reads_every_name_the_same(edition: int) -> None:
    old, new = readings(load(units_file(edition))), readings(unit_catalogue())
    changed = sorted(name for name, meaning in old.items() if new.get(name) != meaning)
    assert not changed, f"names of units edition {edition} that now read otherwise: {changed}"


@pytest.mark.parametrize("edition", sorted(semantics.UNITS_COMPATIBLE))
def test_no_new_unit_was_readable_before(edition: int) -> None:
    old = load(units_file(edition))
    added = set(unit_catalogue()["units"]) - set(old["units"])
    clashes = sorted(added & set(readings(old)))
    assert not clashes, f"new units that edition {edition} already read otherwise: {clashes}"


def test_the_constants_of_an_edition_only_gain_names() -> None:
    file = constants_file(semantics.CONSTANTS_EDITION)
    assert file.is_file(), f"no copy of constants {semantics.CONSTANTS_EDITION}: write it"
    kept, now = load(file)["constants"], constant_catalogue()["constants"]
    changed = sorted(name for name, value in kept.items() if now.get(name) != value)
    assert not changed, f"constants whose value changed within the edition: {changed}"
    assert set(now) == set(kept), "new constants: write the copy of the edition again"


def write() -> None:
    """Write the copies of the current editions (after a deliberate change)."""
    FOLDER.mkdir(exist_ok=True)
    for file, data in (
        (units_file(semantics.UNITS_EDITION), unit_catalogue()),
        (constants_file(semantics.CONSTANTS_EDITION), constant_catalogue()),
    ):
        text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        file.write_text(text, encoding="utf-8", newline="\n")
        print("wrote", file.relative_to(Path.cwd()) if file.is_relative_to(Path.cwd()) else file)


if __name__ == "__main__":
    write()
