"""The co-author exception in tools/scan_pii.py's history scan (SECURITY.md)."""

from __future__ import annotations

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
    log = f"\x01{sha}\nBump things\n{message}\n\ndiff --git a/f.py b/f.py\n+++ b/f.py\n"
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
