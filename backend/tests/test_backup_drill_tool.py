"""`make backup-drill` on the host: one at a time, and nothing left on the drive.

Runs tools/backup_drill.py with its commands replaced, so no Docker is needed. The
api image holds only the backend, so this is skipped there.
"""

from __future__ import annotations

import fcntl
import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "backup_drill.py"
pytestmark = pytest.mark.skipif(not SCRIPT.is_file(), reason="the repository's tools/ is not here")


@pytest.fixture
def tool():
    spec = importlib.util.spec_from_file_location("backup_drill_tool", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _record(tool, monkeypatch, answers: dict) -> list:
    ran: list = []

    def run(command):
        ran.append(command)
        answer = answers.get(command, 0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(tool, "_run", run)
    return ran


def test_a_drill_that_passes(tool, monkeypatch):
    ran = _record(tool, monkeypatch, {})
    assert tool.main() == 0
    assert ran == [tool.START, tool.DRILL, tool.STOP, tool.DELETE]


def test_a_server_that_never_gets_healthy_is_still_removed(tool, monkeypatch):
    ran = _record(tool, monkeypatch, {tool.START: 1})
    assert tool.main() == 1
    assert ran == [tool.START, tool.STOP, tool.DELETE]


@pytest.mark.parametrize(
    ("stop", "status"), [(KeyboardInterrupt(), 130), (SystemExit(143), 143), (3, 3)]
)
def test_an_interrupted_or_failed_drill_is_cleaned_up(tool, monkeypatch, stop, status):
    ran = _record(tool, monkeypatch, {tool.DRILL: stop})
    try:
        got = tool.main()
    except SystemExit as exc:
        got = exc.code
    assert got == status
    assert ran[-2:] == [tool.STOP, tool.DELETE]


def test_a_cleanup_that_fails_is_reported(tool, monkeypatch, capsys):
    ran = _record(tool, monkeypatch, {tool.STOP: 1})
    assert tool.main() == 1
    assert ran[-1] == tool.DELETE
    assert "drill cleanup failed" in capsys.readouterr().err


def test_a_second_drill_touches_nothing(tool, monkeypatch, capsys):
    ran = _record(tool, monkeypatch, {})
    with (tool.ROOT / "compose.yaml").open() as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        assert tool.main() == 1
    assert ran == []
    assert "already running" in capsys.readouterr().err
