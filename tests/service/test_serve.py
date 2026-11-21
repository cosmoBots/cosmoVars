"""``cosmovars serve``: the service on a directory of stores (ADR-0011)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("starlette")  # extra 'service'

from cosmovars import cli
from cosmovars.cli import main


@pytest.mark.milestone("M2", step=2)
@pytest.mark.req("REQ-SVC-007")
def test_serve_runs_the_service_on_a_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[tuple[object, str, int]] = []
    monkeypatch.setattr(cli, "_run_server", lambda app, host, port: calls.append((app, host, port)))
    assert main(["serve", str(tmp_path)]) == 0
    assert [(host, port) for _, host, port in calls] == [("127.0.0.1", 8000)]
    assert main(["serve", str(tmp_path), "--host", "0.0.0.0", "--port", "9000"]) == 0
    assert calls[-1][1:] == ("0.0.0.0", 9000)
    assert main(["serve", str(tmp_path / "nope")]) == 2
    assert "is not a directory" in capsys.readouterr().err
