#!/usr/bin/env python3
"""Print how other devices at home reach the web app, such as http://192.168.1.20:8080.

`make up` hands this to the API, because a container can't see the host's network.
`SERVER_ADDRESS` in `.env` wins. Otherwise it is this computer's address on its main
network with `WEB_PORT`, and nothing at all when there is no private address, or when
`WEB_BIND` keeps the web app to one address.

    python3 -m tools.server_address
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections.abc import Callable, Mapping
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
EVERY_INTERFACE = ("", "0.0.0.0", "::")  # noqa: S104 - compared with, never bound


def read_env(path: Path) -> dict[str, str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {name.strip(): value.split(" #", 1)[0].strip().strip("'\"") for name, value in pairs}


def settings(path: Path, shell: Mapping[str, str]) -> dict[str, str]:
    """The `.env` file with the shell's values over it, as Compose reads them."""
    names = ("SERVER_ADDRESS", "WEB_BIND", "WEB_PORT")
    return read_env(path) | {name: shell[name] for name in names if name in shell}


def main_address() -> str | None:
    """The address of the interface that leads out. Connecting UDP sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # reserved for documentation
        except OSError:
            return None
        return str(probe.getsockname()[0])


def server_address(env: dict[str, str], find: Callable[[], str | None] = main_address) -> str:
    if env.get("SERVER_ADDRESS"):
        return env["SERVER_ADDRESS"]
    bind = env.get("WEB_BIND", "")
    host = find() if bind in EVERY_INTERFACE else bind
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return ""
    if not ip.is_private or ip.is_loopback or ip.is_unspecified:
        return ""
    return f"http://{ip if ip.version == 4 else f'[{ip}]'}:{env.get('WEB_PORT') or '8080'}"


if __name__ == "__main__":
    print(server_address(settings(ENV_FILE, os.environ)))
