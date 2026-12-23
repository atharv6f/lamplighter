"""Finds the command line of the program listening on a port of 127.0.0.1."""

import os
import subprocess
from collections.abc import Callable

from lamplighter.adapters.port_holder import HoldsPort


def port_owner(port: int, seconds: float) -> str | None:
    """Give the command line of the program listening on 127.0.0.1 at `port`.

    It gives None when no program listens there, when one this user may not
    see does, or when `lsof` and `ps` together take longer than `seconds`.
    Each of the two gets half of them.
    """
    found = port_listener(port, seconds)
    return None if found is None else found[1]


def port_listener(port: int, seconds: float) -> tuple[int, str] | None:
    """Give the process id and command line of the program on `port`, or None.

    None is given in the same cases as `port_owner`.
    """
    each = seconds / 2
    # Full paths, so that no folder on the PATH can put another program first.
    try:
        found = subprocess.run(
            ["/usr/sbin/lsof", "-nP", f"-iTCP@127.0.0.1:{port}", "-sTCP:LISTEN", "-t"],
            capture_output=True,
            text=True,
            timeout=each,
            check=False,
        )
        ids = found.stdout.split()
        if found.returncode != 0 or not ids or not ids[0].isdigit():
            return None
        shown = subprocess.run(
            ["/bin/ps", "-o", "args=", "-p", ids[0]],
            capture_output=True,
            text=True,
            timeout=each,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None
    line = shown.stdout.strip()
    return (int(ids[0]), line) if shown.returncode == 0 and line else None


def held_from(
    server_dir: str, owner_of: Callable[[int, float], str | None] = port_owner
) -> HoldsPort:
    """Give what says whether a port's program runs from the folder `server_dir`."""
    folder = os.path.normpath(os.path.expanduser(server_dir)) + os.sep

    def holds(port: int, seconds: float) -> bool | None:
        owner = owner_of(port, seconds)
        if owner is None:
            return None
        words = owner.split(maxsplit=1)
        program = os.path.normpath(words[0]) if words else ""
        return os.path.isabs(program) and program.startswith(folder)

    return holds
