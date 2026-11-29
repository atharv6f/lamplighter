"""Reading a file that a command behind a wall wrote, without trusting it.

The command could have left a link to one of your files, a pipe that
never ends, or a file of gigabytes where the harness looks. Each is
refused before a byte is read.
"""

import os
import stat
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Unread:
    """Why a wall's file was not read. `size` is set when it was too large."""

    reason: str
    size: int | None = None


def read_regular(path: str, cap: int) -> bytes | Unread:
    """Give the bytes of the regular file at `path`, or why it was not read.

    A link, a pipe, a folder or a device is refused, and so is a file of
    more than `cap` bytes. The reason names the file, never its content.
    """
    name = os.path.basename(path)
    try:
        # No blocking on open, so a pipe with no writer cannot stop the call.
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as error:
        return Unread(f"{name} cannot be opened: {error.strerror}.")
    try:
        found = os.fstat(descriptor)
        if not stat.S_ISREG(found.st_mode):
            return Unread(f"{name} is not a plain file.")
        if found.st_size > cap:
            return Unread(f"{name} is over {cap} bytes.", found.st_size)
        os.set_blocking(descriptor, True)
        return _read_all(descriptor, name, cap)
    finally:
        os.close(descriptor)


def _read_all(descriptor: int, name: str, cap: int) -> bytes | Unread:
    parts: list[bytes] = []
    total = 0
    while chunk := os.read(descriptor, 1 << 20):
        total += len(chunk)
        # The command may still be writing it, if one outlived its wall.
        if total > cap:
            return Unread(f"{name} grew over {cap} bytes while it was read.", total)
        parts.append(chunk)
    return b"".join(parts)
