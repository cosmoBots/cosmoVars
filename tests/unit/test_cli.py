"""Command line interface (M2+)."""

from __future__ import annotations

from pathlib import Path

import pytest

from cosmovars import ParamType, Store
from cosmovars.cli import main


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    path = tmp_path / "p.cvstore"
    s = Store.open(path)
    s.create_table("t")
    s.set("t.a", "2[m]", unit="mm")
    return path


@pytest.mark.milestone("M2", step=1)
def test_check_ok(store_path: Path) -> None:
    assert main(["check", str(store_path)]) == 0


@pytest.mark.milestone("M2", step=1)
@pytest.mark.req("REQ-DEP-001")
def test_check_reports_cycles(store_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    s = Store.open(store_path, strict=False)
    s.set("t.b", "c")
    s.set("t.c", "b")
    assert main(["check", str(store_path)]) == 1
    assert "t.b" in capsys.readouterr().out


@pytest.mark.milestone("M2", step=1)
def test_eval_prints_value(store_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["eval", str(store_path), "t.a"]) == 0
    assert capsys.readouterr().out.strip() == "t.a = 2000 mm"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-OVL-007")
def test_set_is_a_direct_write(store_path: Path) -> None:
    head = Store.open(store_path).head
    assert head is not None
    assert main(["set", str(store_path), "t.b", "a * 2", "-m", "double"]) == 0
    reopened = Store.open(store_path)
    assert reopened.parameter("t.b").expression == "a * 2"
    assert reopened.head == head + 1


@pytest.mark.milestone("M2", step=3)
def test_commands_work_on_sqlite_stores(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "p.sqlite3"
    assert main(["check", str(path)]) == 2  # never creates a store
    assert not path.exists()
    Store.open(path).create_table("t")
    assert main(["set", str(path), "t.a", "2[m]", "--unit", "mm"]) == 0
    capsys.readouterr()
    assert main(["eval", str(path), "t.a"]) == 0
    assert capsys.readouterr().out.strip() == "t.a = 2000 mm"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-TAB-004")
def test_find_prints_matches_like_eval(
    store_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    s = Store.open(store_path)
    s.set("t.b", "a * 2", description="Doble de A", tags={"x"})
    s.set("t.c", "nope", description="doble roto", tags={"x"})
    assert main(["find", str(store_path), "doble", "--tag", "x"]) == 1  # t.c is in error
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "t.b = 4000 mm"
    assert out[1].startswith("t.c = ")
    assert main(["find", str(store_path), "b", "--tag", "x", "--tag", "y"]) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.milestone("M0")
def test_sessions_have_no_command() -> None:
    """Sessions live in memory and would not survive between invocations (ADR-0007)."""
    with pytest.raises(SystemExit):
        main(["session", "list"])


@pytest.mark.milestone("M4", step=9)
@pytest.mark.req("REQ-OVL-009")
def test_history_commands(tmp_path: Path) -> None:
    path = tmp_path / "p.sqlite3"  # a jsonfile store keeps no history: its log exits 2
    Store.open(path).create_table("t")
    assert main(["log", str(path)]) == 0
    assert main(["tag", "create", str(path), "v1"]) == 0
    assert main(["variant", "list", str(path)]) == 0


@pytest.mark.milestone("M3", step=6)
@pytest.mark.req("REQ-IO-013", "REQ-OVL-009")
def test_import_sheet_with_conflict_policy(store_path: Path, tmp_path: Path) -> None:
    sheet = tmp_path / "t.ods"
    assert main(["export", str(store_path), str(sheet)]) == 0
    assert main(["import", str(store_path), str(sheet), "--on-conflict", "ours"]) == 0


@pytest.mark.milestone("M2", step=1)
def test_eval_prints_every_parameter_in_order(
    store_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    s = Store.open(store_path)
    s.create_table("ns.u")
    s.set("ns.u.r", "1 / 3")
    s.set("t.s", '"hola"', type=ParamType.STR)
    s.set("t.f", "a > 1[m]", type=ParamType.BOOL)
    assert main(["eval", str(store_path)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "t.a = 2000 mm",
        "t.f = true",
        't.s = "hola"',
        "ns.u.r = 0.333333333333333",  # 15 significant digits
    ]


@pytest.mark.milestone("M2", step=1)
def test_printed_values_hide_the_noise_of_binary_arithmetic(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Store.open(store_path).set("t.n", "0.1 + 0.2")
    assert main(["eval", str(store_path), "t.n"]) == 0
    assert capsys.readouterr().out.strip() == "t.n = 0.3"
    out = tmp_path / "values.csv"
    assert main(["export", str(store_path), str(out), "--mode", "values"]) == 0
    assert "t,n,0.30000000000000004," in out.read_text(encoding="utf-8")  # files keep it


@pytest.mark.milestone("M2", step=1)
def test_eval_of_a_value_in_error_exits_1(
    store_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    Store.open(store_path).set("t.b", "missing * 2")
    assert main(["eval", str(store_path), "t.b"]) == 1
    assert capsys.readouterr().out.startswith("t.b = error: ")


@pytest.mark.milestone("M2", step=1)
def test_commands_that_cannot_run_exit_2(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["eval", str(store_path), "t.nope"]) == 2
    assert "no parameter 't.nope'" in capsys.readouterr().err
    missing = tmp_path / "typo.cvstore"
    assert main(["check", str(missing)]) == 2
    assert not missing.exists()  # the CLI never creates a store
    (store_path / "store.json").write_text("{", encoding="utf-8")
    assert main(["check", str(store_path)]) == 2
    assert "store.json:1:2" in capsys.readouterr().err


@pytest.mark.milestone("M2", step=1)
def test_load_warnings_go_to_stderr(store_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = store_path / "tables" / "t.json"
    file.write_text('{"parameters": {"a": {"expression": "1", "colour": "red"}}}', "utf-8")
    assert main(["check", str(store_path)]) == 0
    out, err = capsys.readouterr()
    assert out == "1 parameters in 1 tables, 0 in error\n"
    assert "warning: tables/t.json: parameter 'a': unknown field(s) colour" in err


@pytest.mark.milestone("M2", step=3)
def test_set_prints_the_value_and_keeps_unset_fields(
    store_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    head = Store.open(store_path).head
    assert head is not None
    assert main(["set", str(store_path), "t.a", "3[m]"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"r{head + 1}", "value t.a: 2000 mm -> 3000 mm"]  # the unit is kept
    assert main(["set", str(store_path), "t.n", "4", "--type", "int", "--unit", ""]) == 0
    param = Store.open(store_path).parameter("t.n")
    assert (param.type, param.unit) == (ParamType.INT, None)


@pytest.mark.milestone("M2", step=3)
def test_set_of_a_value_in_error_is_written_and_exits_1(store_path: Path) -> None:
    assert main(["set", str(store_path), "t.b", "missing * 2"]) == 1
    assert Store.open(store_path).parameter("t.b").expression == "missing * 2"


@pytest.mark.milestone("M2", step=3)
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["u.x", "1"], "no table 'u'"),  # never creates tables
        (["t.b", "1 +"], "t.b: invalid syntax"),
        (["t.b", "1[furlongs]"], "furlongs"),  # unknown unit
        (["t.a", "a + 1"], "cycle"),  # rejected by the store
    ],
)
def test_set_that_cannot_be_written_exits_2(
    store_path: Path, capsys: pytest.CaptureFixture[str], args: list[str], message: str
) -> None:
    head = Store.open(store_path).head
    assert main(["set", str(store_path), *args]) == 2
    assert message in capsys.readouterr().err
    assert Store.open(store_path).head == head


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-004")
def test_export_values_to_csv(store_path: Path, tmp_path: Path) -> None:
    s = Store.open(store_path)
    s.create_table("ns.u")
    s.set("ns.u.r", "root.t.a / 4", unit="m")
    out = tmp_path / "values.csv"
    assert main(["export", str(store_path), str(out), "--mode", "values"]) == 0
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("table,name,value,unit,status,")
    assert lines[1].startswith("t,a,2000,mm,ok,")
    assert lines[2].startswith("ns.u,r,0.5,m,ok,")


@pytest.mark.milestone("M2", step=3)
def test_export_selected_tables_and_exit_1_on_errors(store_path: Path, tmp_path: Path) -> None:
    s = Store.open(store_path)
    s.create_table("u")
    s.set("u.bad", "missing * 2")
    out = tmp_path / "t.csv"
    assert main(["export", str(store_path), str(out), "--table", "t"]) == 0
    assert "bad" not in out.read_text(encoding="utf-8")
    assert main(["export", str(store_path), str(out), "--mode", "values"]) == 1
    assert "u,bad,,,error,," in out.read_text(encoding="utf-8")  # written anyway


@pytest.mark.milestone("M2", step=3)
def test_export_that_cannot_run_exits_2(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["export", str(store_path), str(tmp_path / "x.txt")]) == 2
    assert "no format registered for '.txt'" in capsys.readouterr().err
    assert main(["export", str(store_path), str(tmp_path / "x.csv"), "--table", "nope"]) == 2
    assert "no table 'nope'" in capsys.readouterr().err


@pytest.mark.milestone("M2", step=3)
@pytest.mark.req("REQ-IO-003")
def test_import_csv_is_one_revision(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    head = Store.open(store_path).head
    assert head is not None
    csv_file = tmp_path / "in.csv"
    csv_file.write_text("table,name,expression\nt,b,a * 2\nu,c,1\n", encoding="utf-8")
    assert main(["import", str(store_path), str(csv_file), "-m", "from csv"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"r{head + 1}",
        "value t.b: (none) -> 4000 mm",
        "value u.c: (none) -> 1",
    ]
    reopened = Store.open(store_path)
    assert reopened.head == head + 1
    assert reopened.value("t.b") == pytest.approx(4000)


@pytest.mark.milestone("M2", step=3)
def test_set_prints_every_value_that_changed(
    store_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["set", str(store_path), "t.b", "a * 2"]) == 0
    capsys.readouterr()
    assert main(["set", str(store_path), "t.a", "3[m]"]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "value t.a: 2000 mm -> 3000 mm",
        "value t.b: 4000 mm -> 6000 mm",
    ]
    assert main(["set", str(store_path), "t.a", "3000[mm]"]) == 0  # same value
    assert len(capsys.readouterr().out.splitlines()) == 1


@pytest.mark.milestone("M2", step=3)
@pytest.mark.parametrize("name", ["new.cvstore", "new.sqlite3"])
def test_import_creates_a_store_that_does_not_exist(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    path = tmp_path / name
    csv_file = tmp_path / "in.csv"
    csv_file.write_text("table,name,expression,unit\nt,a,2[m],mm\n", encoding="utf-8")
    assert main(["import", str(path), str(csv_file), "-m", "first"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"new store {path}",
        "r1",
        "value t.a: (none) -> 2000 mm",
    ]
    store = Store.open(path)
    assert (store.head, store.value("t.a")) == (1, pytest.approx(2000))


@pytest.mark.milestone("M2", step=3)
@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("new.sqlite3", "table,name,expression\nt,a,1 +\n", "invalid syntax"),
        ("new.db", "table,name,expression\nt,a,1\n", "is not a store path"),
        ("missing/new.sqlite3", "table,name,expression\nt,a,1\n", "is not a directory"),
    ],
)
def test_import_that_cannot_run_creates_no_store(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, content: str, message: str
) -> None:
    path = tmp_path / name
    csv_file = tmp_path / "in.csv"
    csv_file.write_text(content, encoding="utf-8")
    assert main(["import", str(path), str(csv_file)]) == 2
    assert message in capsys.readouterr().err
    assert not path.exists()


@pytest.mark.milestone("M2", step=3)
def test_import_with_a_value_in_error_exits_1(store_path: Path, tmp_path: Path) -> None:
    csv_file = tmp_path / "in.csv"
    csv_file.write_text("table,name,expression\nt,b,missing * 2\n", encoding="utf-8")
    assert main(["import", str(store_path), str(csv_file)]) == 1
    assert Store.open(store_path).parameter("t.b").expression == "missing * 2"


@pytest.mark.milestone("M2", step=3)
def test_import_that_cannot_run_exits_2_and_writes_nothing(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    head = Store.open(store_path).head
    csv_file = tmp_path / "in.csv"
    csv_file.write_text("table,name,expression,colour\nt,b,1,red\nt,c,1 +\n", encoding="utf-8")
    assert main(["import", str(store_path), str(csv_file)]) == 2
    err = capsys.readouterr().err
    assert "in.csv, line 3: t.c" in err
    assert "warning: in.csv: unknown column(s) colour" in err
    assert Store.open(store_path).head == head
    assert main(["import", str(store_path), str(tmp_path / "missing.csv")]) == 2


@pytest.mark.milestone("M3", step=6)
@pytest.mark.req("REQ-IO-013", "REQ-OVL-009")
def test_import_conflicts_exit_3_and_write_nothing(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from cosmovars.io import ods_io
    from cosmovars.io.sheets import Workbook

    sheet = tmp_path / "t.ods"
    assert main(["export", str(store_path), str(sheet)]) == 0
    book = ods_io.read_workbook(sheet)
    header, *rows = book.sheets["t"]
    col = list(header).index("expression")
    rows = [[*row[:col], "3[m]", *row[col + 1 :]] for row in rows]
    ods_io.write_workbook(Workbook({**book.sheets, "t": [header, *rows]}, book.hidden), sheet)
    Store.open(store_path).set("t.a", "4[m]")
    capsys.readouterr()
    assert main(["import", str(store_path), str(sheet)]) == 3
    assert "t.a" in capsys.readouterr().err
    assert Store.open(store_path).parameter("t.a").expression == "4[m]"
    assert main(["import", str(store_path), str(sheet), "--on-conflict", "ours"]) == 0
    assert Store.open(store_path).parameter("t.a").expression == "3[m]"


@pytest.mark.milestone("M3", step=6)
def test_on_conflict_is_ignored_with_a_warning_for_other_files(
    store_path: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv = tmp_path / "t.csv"
    csv.write_text("table,name,expression\nt,b,5\n", encoding="utf-8")
    assert main(["import", str(store_path), str(csv), "--on-conflict", "ours"]) == 0
    assert "--on-conflict ignored" in capsys.readouterr().err
