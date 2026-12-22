"""Finds the program that listens on a port of this Mac, and whom it talks to."""

import subprocess
from dataclasses import dataclass

# Full paths, so that no folder on the PATH can put another program first.
_LSOF = "/usr/sbin/lsof"
_PS = "/bin/ps"
_HERE = ("127.", "[::1]", "localhost")


@dataclass(frozen=True)
class Listener:
    """The program on a port.

    `program` is its full path. `calls_out` says it had a connection it
    opened to another computer, so its work may be done there. It is True
    too when its connections could not be read.
    """

    program: str
    calls_out: bool


def listener_on(port: int, seconds: float) -> Listener | None:
    """Give the program that answers on 127.0.0.1 at `port`, or None.

    None is given when no program listens there, when one this user may not
    see does, or when the lookups take longer than `seconds` together.
    """
    each = seconds / 3
    listening = _run([_LSOF, "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpn"], each)
    process = _answering(listening or "", port)
    if process is None:
        return None
    # The path alone, as a program's folder may have a space in its name.
    program = (_run([_PS, "-o", "comm=", "-p", process], each) or "").strip()
    if not program:
        return None
    talking = _run(
        [_LSOF, "-nP", "-a", "-p", process, "-iTCP", "-sTCP:ESTABLISHED", "-Fn"], each
    )
    return Listener(program, talking is None or _calls_out(talking, port))


def _run(command: list[str], seconds: float) -> str | None:
    # None is a command that took too long.
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=seconds, check=False
        )
    except subprocess.TimeoutExpired:
        return None
    return done.stdout


def _answering(fields: str, port: int) -> str | None:
    """Give the id of the process that a call to 127.0.0.1 reaches.

    One that listens on that address is reached before one that listens on
    every address. `fields` holds a `p` line for each process and an `n`
    line for each address it listens on.
    """
    by_address: dict[str, str] = {}
    process = ""
    for line in fields.splitlines():
        if line.startswith("p"):
            process = line[1:]
        elif line.startswith("n"):
            by_address.setdefault(line[1:], process)
    return by_address.get(f"127.0.0.1:{port}") or by_address.get(f"*:{port}")


def _calls_out(fields: str, port: int) -> bool:
    # A line is `n` and then `here->there`. One whose near end is the port
    # itself is a caller of the server, which may be any computer.
    for line in fields.splitlines():
        near, arrow, far = line[1:].partition("->")
        if not arrow or near.endswith(f":{port}"):
            continue
        if not far.startswith(_HERE):
            return True
    return False
