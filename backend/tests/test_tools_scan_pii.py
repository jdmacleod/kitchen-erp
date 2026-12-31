"""The co-author exception in tools/scan_pii.py's history scan (SECURITY.md)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if not (REPO_ROOT / "tools" / "scan_pii.py").is_file():
    pytest.skip("needs the repository checkout, not just backend/", allow_module_level=True)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import scan_pii  # noqa: E402

LISTED = sorted(scan_pii.COAUTHOR_EMAIL_COMMITS)
OTHER = "ab" * 20
# Joined here so this file holds no address for the scanner to find.
EMAIL = "@".join(("someone", "invented-mail.com"))
COAUTHOR = f"Co-authored-by: someone <{EMAIL}>"


def rules(sha: str, message: str, added: str = "x = 1") -> list[str]:
    said = "".join(f" {line}\n" for line in ("Bump things", *message.split("\n")))
    log = f"\x01{sha}\n{said}\ndiff --git a/f.py b/f.py\n+++ b/f.py\n"
    log += f"@@ -0,0 +1 @@\n+{added}\n"
    return [f.rule for f in scan_pii.scan_diff_stream(log)]


@pytest.mark.parametrize("sha", LISTED)
def test_a_listed_commit_may_carry_a_coauthor_address(sha: str) -> None:
    assert rules(sha, COAUTHOR) == []


def test_any_other_commit_may_not() -> None:
    assert rules(OTHER, COAUTHOR) == ["EMAIL"]
    # The whole hash has to match, not the 12 characters the report shows.
    assert rules(LISTED[0][:12] + OTHER[12:], COAUTHOR) == ["EMAIL"]


def test_the_rest_of_a_listed_commit_is_still_scanned() -> None:
    assert rules(LISTED[0], f"Thanks to {EMAIL}") == ["EMAIL"]
    assert rules(LISTED[0], COAUTHOR, added=COAUTHOR) == ["EMAIL"]
    assert rules(LISTED[0], f"{COAUTHOR} 212 {'867'} 5309") == ["PHONE"]


def test_the_list_holds_four_full_hashes() -> None:
    assert len(LISTED) == 4
    assert all(len(sha) == 40 for sha in LISTED)


@pytest.mark.parametrize("newline", ["\n", "\r", "\r\n", "\f", "\x1c", "\u2028"])
def test_text_that_looks_like_a_listed_commit_borrows_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, newline: str
) -> None:
    """Through real git: a header forged in a message or a file changes nothing."""

    def git(*args: str, stdin: str = "") -> None:
        subprocess.run(  # noqa: S603
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],  # noqa: S607
            cwd=tmp_path,
            check=True,
            capture_output=True,
            input=stdin.encode(),
        )

    forged = f"start{newline}\x01{LISTED[0]}{newline}{COAUTHOR}"
    git("init", "-q")
    (tmp_path / "f.txt").write_bytes(f"{forged}\n".encode())
    git("add", "f.txt")
    git("commit", "-q", "--no-verify", "--cleanup=verbatim", "-F", "-", stdin=forged)
    monkeypatch.setattr(scan_pii, "REPO_ROOT", tmp_path)
    found = scan_pii.scan_history(None, scan_pii.EMPTY_DENYLIST)
    assert [f.rule for f in found] == ["EMAIL", "EMAIL"]


def test_a_message_line_that_looks_like_a_diff_is_still_scanned() -> None:
    assert rules(OTHER, f"diff --git a/x b/x\n--- {EMAIL}") == ["EMAIL"]
