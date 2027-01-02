"""tools/server_address.py: how phones at home reach the web app (19, 6A; #643)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if not (REPO_ROOT / "tools" / "server_address.py").is_file():
    pytest.skip("needs the repository checkout, not just backend/", allow_module_level=True)
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.server_address import read_env, server_address, settings  # noqa: E402

HOME = "192.168.1.20"


@pytest.mark.parametrize(
    ("env", "found", "expected"),
    [
        ({}, HOME, "http://192.168.1.20:8080"),
        ({"WEB_PORT": "9000", "WEB_BIND": "0.0.0.0"}, HOME, "http://192.168.1.20:9000"),  # noqa: S104
        # What the person set wins, whatever the network says.
        ({"SERVER_ADDRESS": "http://kitchen.local:8080"}, HOME, "http://kitchen.local:8080"),
        # Kept to this computer, or to one of its addresses.
        ({"WEB_BIND": "127.0.0.1"}, HOME, ""),
        ({"WEB_BIND": "192.168.1.21"}, HOME, "http://192.168.1.21:8080"),
        # No network, and an address that isn't a home one.
        ({}, None, ""),
        ({}, "8.8.8.8", ""),
        ({}, "127.0.0.1", ""),
    ],
)
def test_the_address_offered(env: dict[str, str], found: str | None, expected: str) -> None:
    assert server_address(env, lambda: found, lambda: None) == expected


def test_the_computers_name_follows_its_address() -> None:
    def both(env: dict[str, str], found: str | None = HOME) -> str:
        return server_address(env, lambda: found, lambda: "kitchen.local")

    assert both({}) == "http://192.168.1.20:8080 http://kitchen.local:8080"
    # The name could lead to an address the web app isn't on, or to no network at all.
    assert both({"WEB_BIND": "192.168.1.21"}) == "http://192.168.1.21:8080"
    assert both({}, None) == ""
    assert both({"SERVER_ADDRESS": "http://10.0.0.4"}) == "http://10.0.0.4"


def test_settings_are_read_from_the_env_file(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_text("# WEB_PORT=1\nWEB_PORT=9000 # the usual is taken\nWEB_BIND='0.0.0.0'\n\n")
    assert read_env(file) == {"WEB_PORT": "9000", "WEB_BIND": "0.0.0.0"}  # noqa: S104
    assert read_env(tmp_path / "missing") == {}


def test_the_shell_wins_over_the_env_file_as_in_compose(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_text("WEB_PORT=8080\n")
    env = settings(file, {"WEB_PORT": "9000", "HOME": "elsewhere"})
    assert server_address(env, lambda: HOME, lambda: None) == "http://192.168.1.20:9000"
