#!/usr/bin/env python3
"""`make backup-drill`: start the throwaway server, drill, and always clean up.

The drill itself is `kerp backup-drill`, inside the backup container. This is the
part that must happen on the host around it: `drill-db` keeps its data on the
backup drive, so whatever happens (a server that never gets healthy, a failed
drill, Ctrl-C) the server is stopped and its directory deleted, and a cleanup
that fails is reported, since it leaves a copy of the household's database there.

Two drills would share that server and directory, and the first to finish would
delete them under the other, so the whole of it holds a lock. It is an flock on
compose.yaml: the system drops it with the process, so a crash leaves none behind.

    python3 -m tools.backup_drill
"""

from __future__ import annotations

import fcntl
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ("docker", "compose", "--profile", "backup")
START = (*COMPOSE, "up", "-d", "--wait", "drill-db")
DRILL = (*COMPOSE, "run", "--rm", "backup", "kerp", "backup-drill")
STOP = (*COMPOSE, "rm", "-sf", "drill-db")
# As root in the server's own image: its files belong to the postgres user.
DELETE = (
    *COMPOSE,
    *("run", "--rm", "--no-deps", "--user", "root", "--entrypoint", "sh"),
    *("drill-db", "-c", "rm -rf /backups/.drill-pgdata"),
)


def _run(command: tuple[str, ...]) -> int:
    return subprocess.run(command, cwd=ROOT, check=False).returncode  # noqa: S603


def _clean_up() -> bool:
    """Stop the server, then delete its data. A second Ctrl-C does not cut it short."""
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        # Both, whatever the first says.
        results = [_run(STOP), _run(DELETE)]
    finally:
        signal.signal(signal.SIGINT, before)
    if any(results):
        print(
            "drill cleanup failed: stop drill-db and delete .drill-pgdata on the backup "
            "drive by hand; it holds a copy of the database",
            file=sys.stderr,
        )
    return not any(results)


def _terminated(*_: object) -> None:
    raise SystemExit(143)


def main() -> int:
    with (ROOT / "compose.yaml").open() as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("a drill is already running", file=sys.stderr)
            return 1
        signal.signal(signal.SIGTERM, _terminated)
        status = 1
        cleaned = False
        try:
            status = _run(START) or _run(DRILL)
        except KeyboardInterrupt:
            status = 130
        finally:
            cleaned = _clean_up()
        return status if cleaned else status or 1


if __name__ == "__main__":
    sys.exit(main())
