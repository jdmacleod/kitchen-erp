"""The build names its commit even when nobody passed it in (plain `docker compose`)."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.core import build_identity as identity
from app.core.config import DEV_VERSION, UNKNOWN_COMMIT, is_dev_build

SCRIPT = Path(__file__).resolve().parents[1] / "docker" / "git-commit.sh"
SHA = "abcdef12" + "a" * 32
OTHER = "bbbbbbbb" + "b" * 32


@pytest.fixture
def record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(identity, "RECORD_DIR", tmp_path)
    return tmp_path


def test_a_recorded_commit_fills_in_for_missing_arguments(record: Path):
    (record / "commit").write_text("abcdef12\n")
    (record / "built-at").write_text("2026-01-02T03:04:05Z\n")
    build = identity.build_identity(DEV_VERSION, UNKNOWN_COMMIT)
    assert (build.version, build.commit) == ("abcdef12-unverified", "abcdef12")
    assert build.built_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert is_dev_build(build.version, build.commit)


def test_the_arguments_win_over_the_record(record: Path):
    (record / "commit").write_text("abcdef12\n")
    build = identity.build_identity("v0.2.0", "a1b2c3d")
    assert (build.version, build.commit) == ("v0.2.0", "a1b2c3d")


@pytest.mark.parametrize("commit", [None, "", "unknown\n"])
def test_with_no_commit_anywhere_it_says_so(record: Path, commit: str | None):
    if commit is not None:
        (record / "commit").write_text(commit)
    (record / "built-at").write_text("not a time")
    build = identity.build_identity(DEV_VERSION, UNKNOWN_COMMIT)
    assert build == identity.BuildIdentity(DEV_VERSION, UNKNOWN_COMMIT, None)


async def test_health_and_the_command_line_report_the_recorded_commit(
    admin_client: httpx.AsyncClient, record: Path, monkeypatch: pytest.MonkeyPatch
):
    from app.api import health as health_api
    from app.core.config import get_settings

    unset = {"build_version": DEV_VERSION, "build_commit": UNKNOWN_COMMIT}
    monkeypatch.setattr(health_api, "get_settings", lambda: get_settings().model_copy(update=unset))
    monkeypatch.delenv("BUILD_VERSION", raising=False)
    monkeypatch.delenv("BUILD_COMMIT", raising=False)
    (record / "commit").write_text("abcdef12\n")
    (record / "built-at").write_text("2026-01-02T03:04:05Z\n")

    body = (await admin_client.get("/api/v1/health")).json()
    assert (body["version"], body["commit"]) == ("abcdef12-unverified", "abcdef12")
    assert body["is_dev"] is True
    assert body["built_at"] == "2026-01-02T03:04:05Z"
    assert identity.version_line() == "kitchen-erp abcdef12-unverified (abcdef12)"


async def test_health_hides_the_build_time_from_the_public(client: httpx.AsyncClient):
    assert "built_at" not in (await client.get("/api/v1/health")).json()


def resolve(git_dir: Path) -> str:
    done = subprocess.run(  # noqa: S603
        ["/bin/sh", str(SCRIPT), str(git_dir)], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def test_the_script_reads_a_branch(tmp_path: Path):
    (tmp_path / "HEAD").write_text("ref: refs/heads/fix/thing\n")
    (tmp_path / "refs/heads/fix").mkdir(parents=True)
    (tmp_path / "refs/heads/fix/thing").write_text(f"{SHA}\n")
    # A loose ref is newer than its packed copy.
    (tmp_path / "packed-refs").write_text(f"{OTHER} refs/heads/fix/thing\n")
    assert resolve(tmp_path) == "abcdef12"


def test_the_script_reads_a_packed_branch_by_its_whole_name(tmp_path: Path):
    (tmp_path / "HEAD").write_text("ref: refs/heads/main\n")
    (tmp_path / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted\n"
        f"{OTHER} refs/heads/main-2\n{SHA} refs/heads/main\n"
    )
    assert resolve(tmp_path) == "abcdef12"


def test_the_script_reads_a_detached_head(tmp_path: Path):
    (tmp_path / "HEAD").write_text(f"{SHA}\n")
    assert resolve(tmp_path) == "abcdef12"


def test_the_script_never_guesses(tmp_path: Path):
    assert resolve(tmp_path) == "unknown"  # no .git, or a linked worktree
    (tmp_path / "HEAD").write_text("ref: refs/heads/unborn\n")
    assert resolve(tmp_path) == "unknown"
    (tmp_path / "HEAD").write_text("something else\n")
    assert resolve(tmp_path) == "unknown"
