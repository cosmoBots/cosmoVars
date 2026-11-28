"""The ``jsonfile`` backend: canonical files, hand edits and safe writes (ADR-0009)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cosmovars import HeadMovedError, ModelError, Parameter, ParamType, Store, UnknownFieldWarning

pytestmark = pytest.mark.milestone("M2", step=1)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "p.cvstore"


def table_json(root: Path, name: str = "geom") -> dict[str, object]:
    data: dict[str, object] = json.loads((root / "tables" / f"{name}.json").read_text("utf-8"))
    return data


def write(file: Path, text: str) -> None:
    file.write_bytes(text.encode("utf-8"))


@pytest.mark.req("REQ-IO-001")
def test_every_field_round_trips(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom", description="panel geometry")
    s.set(
        "geom.ancho",
        "120[mm]",
        unit="mm",
        description="width",
        tags={"z", "a"},
        tolerance=("0.1[mm]", "-0.2[mm]"),
        uncertainty="0.05[mm]",
        min="100[mm]",
        max="200[mm]",
        meta={"source": "cad", "n": 3},
    )
    s.set("geom.n", "4", type=ParamType.INT)
    s.set("geom.label", '"A"', type=ParamType.STR)
    s.lock("geom.n")
    reopened = Store.open(root)
    for ref in ("geom.ancho", "geom.n", "geom.label"):
        assert reopened.parameter(ref) == s.parameter(ref)
    assert reopened.tables() == ["geom"]
    assert reopened.head == s.head


def test_files_are_canonical_and_leave_defaults_out(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    s.set("geom.ancho", "120[mm]", unit="mm", tags={"z", "a"})
    text = (root / "tables" / "geom.json").read_text("utf-8")
    assert json.loads(text) == {
        "description": "",
        "parameters": {"ancho": {"expression": "120[mm]", "tags": ["a", "z"], "unit": "mm"}},
    }
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n"
    assert b"\r" not in (root / "tables" / "geom.json").read_bytes()


def test_header_holds_default_units_and_the_head_is_local(root: Path) -> None:
    s = Store.open(root)
    s.set_default_units(["mm"])
    header_text = (root / "store.json").read_text("utf-8")
    s.create_table("geom")
    assert (root / "store.json").read_text("utf-8") == header_text  # not rewritten
    header = json.loads(header_text)
    assert "head" not in header
    assert header["default_units"] == ["mm"]
    assert (root / ".local" / "head").read_text("utf-8") == "2\n"
    assert (root / ".gitignore").read_text("utf-8") == ".local/\n.lock\n"
    reopened = Store.open(root)
    assert reopened.head == 2
    assert reopened.default_units() == ("mm",)


def test_a_copy_without_the_local_head_starts_at_one(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    s.set("geom.a", "1")
    shutil.rmtree(root / ".local")  # a fresh clone: .local/ is not versioned
    clone = Store.open(root)
    assert clone.head == 1
    clone.set("geom.a", "2")
    assert clone.head == 2
    assert (root / ".local" / "head").read_text("utf-8") == "2\n"


def test_an_empty_copy_without_the_local_head_has_no_head(root: Path) -> None:
    Store.open(root)
    assert not (root / ".local").exists()
    s = Store.open(root)
    assert s.head is None
    s.create_table("geom")
    assert s.head == 1


def test_an_invalid_local_head_is_refused(root: Path) -> None:
    Store.open(root).create_table("geom")
    write(root / ".local" / "head", "two\n")
    with pytest.raises(ModelError, match="positive integer"):
        Store.open(root)


def test_opening_creates_only_a_new_directory(tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    with pytest.raises(ModelError, match="not a cosmovars store"):
        Store.open(tmp_path / "plain")
    with pytest.raises(ModelError, match="parent does not exist"):
        Store.open(tmp_path / "missing" / "p.cvstore")


def test_hand_edits_in_any_order_load_and_are_not_rewritten(root: Path) -> None:
    Store.open(root).create_table("geom")
    file = root / "tables" / "geom.json"
    hand = '{"parameters": {"b": {"unit": "mm", "expression": "a * 2"},\n "a": {"expression": "1[m]", "tags": ["z", "a"]}}}\n'  # noqa: E501
    write(file, hand)
    s = Store.open(root)
    assert s.value("geom.b") == pytest.approx(2000)
    assert s.parameter("geom.a").tags == {"a", "z"}
    assert file.read_text("utf-8") == hand  # opening never writes


def test_only_touched_tables_are_rewritten(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    s.create_table("mass")
    other = root / "tables" / "mass.json"
    write(other, '{"parameters": {}, "description": ""}')  # valid, not canonical
    s = Store.open(root)
    s.set("geom.a", "1")
    assert other.read_text("utf-8") == '{"parameters": {}, "description": ""}'
    s.set("mass.m", "2")
    assert other.read_text("utf-8").endswith("\n")  # canonical once written


def test_unknown_fields_warn_and_are_dropped_on_write(root: Path) -> None:
    Store.open(root).create_table("geom")
    file = root / "tables" / "geom.json"
    write(file, '{"parameters": {"a": {"expression": "1", "unti": "mm"}}}')
    with pytest.warns(UnknownFieldWarning, match="tables/geom.json: parameter 'a'.*unti"):
        s = Store.open(root)
    assert s.parameter("geom.a").unit is None
    s.set("geom.a", "2")
    assert table_json(root) == {"description": "", "parameters": {"a": {"expression": "2"}}}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('{"parameters": {"a": {"expression": "1"}', r"tables/geom.json:1:\d+: "),
        (
            '{"parameters": {"a": {"expression": "1"}, "a": {"expression": "2"}}}',
            "duplicate key 'a'",
        ),
        ('{"parameters": {"a": {"unit": "mm"}}}', "missing expression"),
        ('{"parameters": {"a": {"expression": "1", "tags": "geom"}}}', "tags: must be a list"),
        (
            '{"parameters": {"a": {"expression": "1", "locked": "yes"}}}',
            "locked must be true or false",
        ),
        ('{"parameters": {"a": {"expression": "1", "type": "double"}}}', "unknown type 'double'"),
        (
            '{"parameters": {"a": {"expression": "x", "type": "str", "unit": "mm"}}}',
            "unit is for numeric",
        ),
        ('{"parameters": {"if": {"expression": "1"}}}', "reserved"),
    ],
)
def test_broken_files_are_errors_that_name_the_file(root: Path, text: str, message: str) -> None:
    Store.open(root).create_table("geom")
    write(root / "tables" / "geom.json", text)
    with pytest.raises(ModelError, match=message):
        Store.open(root)


def test_bad_expressions_name_the_parameter(root: Path) -> None:
    """Invalid syntax is refused, as by ``set()``; an unknown unit is a value in error."""
    Store.open(root).create_table("geom")
    write(root / "tables" / "geom.json", '{"parameters": {"a": {"expression": "1 +"}}}')
    with pytest.raises(ModelError, match=r"geom.a: invalid syntax"):
        Store.open(root)
    write(root / "tables" / "geom.json", '{"parameters": {"a": {"expression": "1[mmm]"}}}')
    assert Store.open(root).snapshot()["geom.a"].error is not None


def test_unexpected_files_are_refused(root: Path) -> None:
    Store.open(root).create_table("geom")
    write(root / "tables" / "notes.txt", "")
    with pytest.raises(ModelError, match="unexpected file"):
        Store.open(root)


def test_deleting_tables_removes_files_and_empty_namespaces(root: Path) -> None:
    s = Store.open(root)
    s.create_table("ns.b")
    s.set("ns.b.x", "1")
    s.delete_table("ns.b")
    assert not (root / "tables" / "ns").exists()
    s.create_table("a")
    s.rename_table("a", "c")
    assert sorted(p.name for p in (root / "tables").iterdir()) == ["c.json"]
    assert Store.open(root).tables() == ["c"]


@pytest.mark.req("REQ-TAB-005")
def test_nested_namespaces_are_nested_folders(root: Path) -> None:
    s = Store.open(root)
    s.create_table("aero.alas")
    s.create_table("aero.sub.perfil")
    s.set("aero.sub.perfil.cl", "1.2")
    s.set("aero.alas.cl", "root.aero.sub.perfil.cl * 2")
    assert (root / "tables" / "aero" / "sub" / "perfil.json").is_file()
    again = Store.open(root)
    assert again.tables() == ["aero.alas", "aero.sub.perfil"]
    assert again.value("aero.alas.cl") == pytest.approx(2.4)
    s.delete_table("aero.sub.perfil")
    assert not (root / "tables" / "aero" / "sub").exists()
    assert (root / "tables" / "aero" / "alas.json").is_file()


def test_namespace_folders_differing_only_in_case_are_refused(root: Path) -> None:
    s = Store.open(root)
    s.create_table("aero.alas")
    with pytest.raises(ModelError, match="only in case"):
        s.create_table("Aero.perfil")


def test_tables_differing_only_in_case_are_refused(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    with pytest.raises(ModelError, match="only in case"):
        s.create_table("Geom")
    assert s.tables() == ["geom"]
    assert Store.open(root).tables() == ["geom"]


def test_values_json_cannot_hold_write_nothing(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    before = (root / "store.json").read_text("utf-8")
    with pytest.raises(ModelError, match="cannot store as JSON"):
        s.set("geom.a", "1", meta={"when": object()})
    assert (root / "store.json").read_text("utf-8") == before
    assert table_json(root) == {"description": "", "parameters": {}}


def test_a_held_lock_stops_writes(root: Path) -> None:
    s = Store.open(root)
    (root / ".lock").touch()
    with pytest.raises(HeadMovedError) as info:
        s.create_table("geom")
    assert "delete that file" in "".join(info.value.__notes__)
    (root / ".lock").unlink()
    s.create_table("geom")
    assert not (root / ".lock").exists()


def test_a_second_writer_gets_head_moved(root: Path) -> None:
    first = Store.open(root)
    second = Store.open(root)
    first.create_table("geom")
    with pytest.raises(HeadMovedError):
        second.create_table("mass")
    assert Store.open(root).tables() == ["geom"]


def test_constructed_parameter_matches_loaded(root: Path) -> None:
    s = Store.open(root)
    s.create_table("geom")
    s.set("geom.a", "1[m]", unit="mm")
    assert Store.open(root).parameter("geom.a") == Parameter("a", "1[m]", unit="mm")
