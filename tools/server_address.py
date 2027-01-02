#!/usr/bin/env python3
"""Print how other devices at home reach the web app: its address, then its name.

    http://192.168.1.20:8080 http://kitchen.local:8080

`make up` hands this to the API, because a container can't see the host's network.
`SERVER_ADDRESS` in `.env` wins. Otherwise it is this computer's address on its main
network with `WEB_PORT`, and nothing at all when there is no private address. The name
follows, when this computer answers to one on the home network: it outlives the address,
which the router may change. `WEB_BIND` can keep the web app to one address, and then
the name could lead to another.

    python3 -m tools.server_address
"""

from __future__ import annotations

import ipaddress
import os
import re
import socket
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
AVAHI = Path("/run/avahi-daemon/socket")
NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?")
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


def local_name() -> str | None:
    """What other devices call this computer, such as kitchen.local, if it says so."""
    try:
        found = subprocess.run(
            ["/usr/sbin/scutil", "--get", "LocalHostName"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        # Not a Mac. Linux has such a name only while Avahi runs.
        found = socket.gethostname().split(".")[0] if AVAHI.exists() else ""
    return f"{found.lower()}.local" if NAME.fullmatch(found) else None


def server_address(
    env: dict[str, str],
    find: Callable[[], str | None] = main_address,
    find_name: Callable[[], str | None] = local_name,
) -> str:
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
    port = env.get("WEB_PORT") or "8080"
    hosts = [str(ip) if ip.version == 4 else f"[{ip}]"]
    if bind in EVERY_INTERFACE and (name := find_name()):
        hosts.append(name)
    return " ".join(f"http://{host}:{port}" for host in hosts)


if __name__ == "__main__":
    print(server_address(settings(ENV_FILE, os.environ)))
