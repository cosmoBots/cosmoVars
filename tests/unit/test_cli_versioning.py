"""Command line interface of versioning: log, diff, revert, tag, variant, mount and
adopt-semantics (ADR-0007, ADR-0008, ADR-0015, ADR-0016)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from cosmovars import Store
from cosmovars.cli import main
from cosmovars.semantics import ENGINE_SEMANTICS

pytestmark = pytest.mark.milestone("M4", step=9)

#: A revision timestamp as the CLI prints it.
TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"


@pytest.fixture
def path(tmp_path: Path) -> str:
    """A SQLite store: r1 creates ``t``, r2 sets ``t.a = 2[m]``, r3 ``t.b = a * 2``."""
    store = Store.open(tmp_path / "p.sqlite3")
    store.create_table("t")
    store.set("t.a", "2[m]", unit="mm")
    store.set("t.b", "a * 2", unit="mm")
    return str(tmp_path / "p.sqlite3")


Run = tuple[int, list[str], str]


def run(capsys: pytest.CaptureFixture[str], *args: str) -> Run:
    """Exit code, lines of stdout and the text of stderr of ``cosmovars args``."""
    capsys.readouterr()
    code = main(list(args))
    out, err = capsys.readouterr()
    return code, out.splitlines(), err


def matches(lines: list[str], patterns: list[str]) -> bool:
    return len(lines) == len(patterns) and all(
        re.fullmatch(p, line) for p, line in zip(patterns, lines, strict=True)
    )


# --- log, diff, revert, tag -------------------------------------------------------------
@pytest.mark.req("REQ-VER-001", "REQ-VER-002")
def test_log_lists_revisions_newest_first_with_operations_and_tags(
    path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    Store.open(path).tag("v1")
    assert run(capsys, "set", path, "t.a", "3[m]", "-m", "Longer\nsecond line")[0] == 0
    code, out, _ = run(capsys, "log", path, "--limit", "2")
    assert code == 0
    assert matches(
        out,
        [rf"r4  {TIME}  -  Longer", r"    set t\.a", rf"r3  {TIME}  -  \[v1\]", r"    set t\.b"],
    )
    assert len(run(capsys, "log", path)[1]) == 8


@pytest.mark.req("REQ-OVL-014")
def test_log_of_a_variant(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "variant", "create", path, "big")[0] == 0
    args = ["--variant", "big", "-m", "five", "--author", "bob"]
    assert run(capsys, "set", path, "t.a", "5[m]", *args) == (0, ["t.a = 5000 mm"], "")
    code, out, _ = run(capsys, "log", path, "--variant", "big")
    assert code == 0
    assert matches(out, [rf"r1  over r3  {TIME}  bob  five", r"    set t\.a"])
    main_line = Store.open(path)
    assert (main_line.head, main_line.value("t.a")) == (3, pytest.approx(2000))


def test_history_a_jsonfile_store_does_not_keep_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = Store.open(tmp_path / "p.cvstore")
    store.create_table("t")
    store.set("t.a", "1")
    store.set("t.a", "2")
    path = str(tmp_path / "p.cvstore")
    code, _, err = run(capsys, "log", path)
    assert code == 2
    assert "use git" in err
    assert run(capsys, "eval", path, "--at", "r1")[0] == 2
    assert run(capsys, "tag", "create", path, "v1")[0] == 0  # tags work in jsonfile
    assert run(capsys, "eval", path, "--at", "v1") == (0, ["t.a = 2"], "")


@pytest.mark.req("REQ-VER-003")
def test_tag_create_and_list(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "tag", "create", path, "v1", "-m", "PDR", "--author", "ana")
    assert code == 0
    assert matches(out, [rf"v1  r3  {TIME}  ana  PDR"])
    assert run(capsys, "tag", "create", path, "early", "--revision", "r2")[0] == 0
    code, out, _ = run(capsys, "tag", "list", path)
    assert matches(out, [rf"early  r2  {TIME}  -", rf"v1     r3  {TIME}  ana  PDR"])
    code, _, err = run(capsys, "tag", "create", path, "V1")
    assert code == 2
    assert "exists" in err
    assert run(capsys, "tag", "create", path, "x", "--revision", "early")[0] == 2
    with pytest.raises(SystemExit):  # a variant is tagged as it reads now
        main(["tag", "create", path, "x", "--revision", "r2", "--variant", "big"])


@pytest.mark.req("REQ-VER-002", "REQ-VER-007")
def test_eval_at_a_revision_a_tag_or_a_variant(
    path: str, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, "tag", "create", path, "v1")
    run(capsys, "set", path, "t.a", "3[m]")
    run(capsys, "variant", "create", path, "big")
    run(capsys, "set", path, "t.a", "5[m]", "--variant", "big")
    assert run(capsys, "eval", path, "--at", "r2") == (0, ["t.a = 2000 mm"], "")
    assert run(capsys, "eval", path, "t.b", "--at", "v1") == (0, ["t.b = 4000 mm"], "")
    assert run(capsys, "eval", path, "t.b", "--variant", "big") == (0, ["t.b = 10000 mm"], "")
    run(capsys, "set", path, "t.a", "7[m]", "--variant", "big")
    assert run(capsys, "eval", path, "t.a", "--variant", "big", "--at", "r1")[1] == [
        "t.a = 5000 mm"
    ]
    code, _, err = run(capsys, "eval", path, "--variant", "big", "--at", "v1")
    assert code == 2
    assert "read a tag with --at alone" in err
    assert "no tag 'nope'" in run(capsys, "eval", path, "--at", "nope")[2]


@pytest.mark.req("REQ-VER-004")
def test_diff_between_revisions_and_tags(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "set", path, "t.a", "3[m]")
    assert run(capsys, "diff", path, "r3", "r4") == (
        0,
        [
            "changed t.a: 2[m] (unit mm) -> 3[m] (unit mm)",
            "value   t.a: 2000 mm -> 3000 mm",
            "value   t.b: 4000 mm -> 6000 mm",
        ],
        "",
    )
    run(capsys, "tag", "create", path, "v2")
    assert run(capsys, "diff", path, "r1", "v2")[1] == [
        "added   t.a: 3[m] (unit mm)",
        "added   t.b: a * 2 (unit mm)",
        "value   t.a: (none) -> 3000 mm",
        "value   t.b: (none) -> 6000 mm",
    ]
    assert run(capsys, "diff", path, "r4", "v2") == (0, [], "")


@pytest.mark.req("REQ-VER-006", "REQ-OVL-009")
def test_revert_with_conflicts(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "set", path, "t.a", "3[m]")  # r4
    run(capsys, "set", path, "t.b", "a * 3")  # r5
    assert run(capsys, "revert", path, "r5", "-m", "undo", "--author", "ana") == (
        0,
        ["r6", "value t.b: 9000 mm -> 6000 mm"],
        "",
    )
    assert Store.open(path).log(limit=1)[0].author == "ana"
    code, out, err = run(capsys, "revert", path, "r2")  # t.a changed since, in r4
    assert (code, out) == (3, [])
    assert err == "conflicts (changed by the reverted revision and in the head since):\n  t.a\n"
    assert Store.open(path).head == 6
    assert run(capsys, "revert", path, "r2", "--on-conflict", "theirs")[1] == ["no new revision"]
    code, _, err = run(capsys, "revert", path, "v1")
    assert code == 2
    assert "write it as r42" in err


# --- variants ---------------------------------------------------------------------------
@pytest.mark.req("REQ-OVL-005", "REQ-OVL-006", "REQ-OVL-010", "REQ-OVL-011")
def test_variant_create_list_diff_and_reset(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "variant", "create", path, "fast") == (
        0,
        ["fast  track head  over r3  head -"],
        "",
    )
    run(capsys, "tag", "create", path, "v1", "--revision", "r2")
    assert run(capsys, "variant", "create", path, "slow", "--track", "v1")[0] == 0
    assert run(capsys, "variant", "create", path, "old", "--track", "r2")[0] == 0
    run(capsys, "set", path, "t.a", "3[m]", "--variant", "fast")
    run(capsys, "set", path, "t.b", "a * 5", "--variant", "fast")
    assert run(capsys, "variant", "list", path)[1] == [
        "fast  track head  over r3  head r2",
        "old  track r2  over r2  head -",
        "slow  track v1  over r2  head -",
    ]
    Store.open(path).delete("t.b")  # r4: the override of t.b is an orphan
    assert run(capsys, "variant", "diff", path, "fast")[1] == [
        "changed t.a: 2[m] (unit mm) -> 3[m] (unit mm)",
        "added   t.b: a * 5 (unit mm)",
        "orphan  t.b",
        "value   t.a: 2000 mm -> 3000 mm",
        "value   t.b: (none) -> 15000 mm",
    ]
    assert run(capsys, "variant", "reset", path, "fast", "t.a")[1] == [
        "fast r3",
        "value t.a: 3000 mm -> 2000 mm",
        "value t.b: 15000 mm -> 10000 mm",
    ]
    assert run(capsys, "variant", "reset", path, "fast")[0] == 2  # neither ref nor --table
    assert run(capsys, "variant", "reset", path, "fast", "t.a", "--table", "t")[0] == 2


@pytest.mark.req("REQ-OVL-005")
def test_writes_to_a_variant(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(capsys, "set", path, "t.a", "3[m]", "--author", "ana")
    assert code == 2
    assert "--author needs --variant" in err
    assert run(capsys, "set", path, "t.a", "3[m]", "--variant", "nope")[0] == 2
    run(capsys, "variant", "create", path, "fast")
    assert run(capsys, "set", path, "t.b", "missing", "--variant", "fast")[0] == 1
    assert run(capsys, "variant", "archive", path, "fast") == (0, ["fast archived"], "")
    assert run(capsys, "variant", "list", path)[1] == []
    assert run(capsys, "variant", "list", path, "--archived")[1] == [
        "fast  track head  over r3  head r1  archived"
    ]
    code, _, err = run(capsys, "set", path, "t.a", "3[m]", "--variant", "fast")
    assert code == 2
    assert "archived" in err


@pytest.mark.req("REQ-OVL-012", "REQ-OVL-009")
def test_variant_promote(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "variant", "create", path, "fast")
    run(capsys, "set", path, "t.a", "3[m]", "--variant", "fast")
    run(capsys, "set", path, "t.a", "4[m]")  # r4
    code, out, err = run(capsys, "variant", "promote", path, "fast")
    assert (code, out) == (3, [])
    assert err == "conflicts (changed in the variant and in the main line):\n  t.a\n"
    args = ["--on-conflict", "ours", "-m", "fast wins", "--author", "bob"]
    assert run(capsys, "variant", "promote", path, "fast", *args) == (
        0,
        ["r5", "value t.a: 4000 mm -> 3000 mm", "value t.b: 8000 mm -> 6000 mm"],
        "",
    )
    revision = Store.open(path).log(limit=1)[0]
    assert (revision.message, revision.author) == ("fast wins", "bob")


@pytest.mark.req("REQ-OVL-012")
def test_variant_promote_under_strict(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "variant", "create", path, "fast")
    run(capsys, "set", path, "t.c", "missing * 2", "--variant", "fast")
    code, _, err = run(capsys, "variant", "promote", path, "fast", "--strict", "true")
    assert code == 2
    assert "strict" in err
    assert Store.open(path).head == 3
    code, out, _ = run(capsys, "variant", "promote", path, "fast")
    assert code == 1  # promoted, with a value in error
    assert out[0] == "r4"
    assert out[-1].startswith("error t.c: ")


@pytest.mark.req("REQ-OVL-013")
def test_variant_materialize(path: str, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "variant", "create", path, "fast")
    run(capsys, "set", path, "t.a", "3[m]", "--variant", "fast")
    assert run(capsys, "variant", "materialize", path, "fast", "alt") == (
        0,
        ["r4", "value alt.t.a: (none) -> 3000 mm", "value alt.t.b: (none) -> 6000 mm"],
        "",
    )
    assert run(capsys, "variant", "materialize", path, "fast", "alt")[0] == 2  # it exists


# --- mounts -----------------------------------------------------------------------------
@pytest.mark.req("REQ-STO-002", "REQ-STO-004", "REQ-OVL-009")
def test_mount_add_list_update_and_reset(
    path: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = Store.open(tmp_path / "parts.sqlite3")
    parts.create_table("motor")
    parts.set("motor.kv", "920[rpm/V]")
    parts.set("motor.poles", "14")
    parts.lock("motor.poles")
    parts.tag("v1")  # r4
    source = str(tmp_path / "parts.sqlite3")
    assert run(capsys, "mount", "add", path, "parts", source, "--track", "v1") == (
        0,
        ["r4", "parts  parts.sqlite3  track v1  r4  overrides 0  orphans 0"],
        "",
    )
    assert run(capsys, "set", path, "parts.motor.kv", "1000[rpm/V]")[0] == 0
    code, _, err = run(capsys, "set", path, "parts.motor.poles", "12")
    assert code == 2
    assert "locked" in err
    assert run(capsys, "mount", "list", path)[1] == [
        "parts  parts.sqlite3  track v1  r4  overrides 1  orphans 0",
        "    override parts.motor.kv = 1000 rpm/V",
    ]
    parts.set("motor.kv", "950[rpm/V]")
    parts.tag("v2")  # r5
    code, out, err = run(capsys, "mount", "update", path, "parts", "--track", "v2")
    assert (code, out) == (3, [])
    assert err == "conflicts (overridden here and changed in the source):\n  parts.motor.kv\n"
    args = ["--track", "v2", "--on-conflict", "ours", "-m", "parts v2"]
    assert run(capsys, "mount", "update", path, "parts", *args) == (0, ["r6"], "")
    assert run(capsys, "mount", "reset", path, "parts.motor.kv") == (
        0,
        ["r7", "value parts.motor.kv: 1000 rpm/V -> 950 rpm/V"],
        "",
    )
    assert run(capsys, "mount", "reset", path, "t.a")[0] == 2
    assert run(capsys, "mount", "add", path, "more", str(tmp_path / "nope.sqlite3"))[0] == 2


# --- semantics --------------------------------------------------------------------------
@pytest.mark.req("REQ-SEM-006", "REQ-SEM-007")
def test_adopt_semantics(
    path: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("cosmovars.semantics.ENGINE_SEMANTICS", ENGINE_SEMANTICS + 1)
    code, _, err = run(capsys, "set", path, "t.a", "3[m]")
    assert code == 2
    assert "is not available" in err  # also the warning when opening it
    assert f"cosmovars adopt-semantics {path}" in err
    code, out, _ = run(capsys, "adopt-semantics", path, "-m", "new engine")
    assert code == 0
    assert out[0] == "r4"
    assert re.fullmatch(
        rf"semantics \(engine {ENGINE_SEMANTICS}, .*\) -> \(engine {ENGINE_SEMANTICS + 1}, .*\)",
        out[1],
    )
    assert len(out) == 2  # a newer engine changes no value
    code, out, _ = run(capsys, "adopt-semantics", path)
    assert code == 0
    assert out[0].startswith(f"already pinned to (engine {ENGINE_SEMANTICS + 1}, ")
    assert run(capsys, "set", path, "t.a", "3[m]")[0] == 0
