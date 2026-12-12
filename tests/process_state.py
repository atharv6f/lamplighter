"""Whether a process still runs, asked of the kernel rather than of `ps`.

On macOS `ps` is a set-user-id program, and a sandbox refuses to start one,
so a test that asked `ps` failed in the tests wall for no fault of the code.
The kernel's own answer needs no such program. It is asked about a process
of the same user, as every test here asks about its own children: an answer
the kernel refuses is raised, never read as gone.
"""

import ctypes
import errno
import os
import sys
from pathlib import Path

# From macOS's <sys/proc_info.h> and <sys/proc.h>: the flavour that fills a
# `struct proc_bsdinfo`, whose second 32-bit field is the process's state,
# and the state of a zombie. The buffer is larger than the struct, and the
# call says how much of it it filled.
_BSD_INFO = 3
_BUFFER_BYTES = 256
_STATE_AT = slice(4, 8)
_ZOMBIE = 5


def is_running(pid: int) -> bool:
    """Say whether `pid` runs: False once it is gone or a zombie, which runs nothing."""
    if sys.platform == "darwin":
        return _runs_on_macos(pid)
    return _runs_on_linux(pid)


def _runs_on_macos(pid: int) -> bool:
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    info = ctypes.create_string_buffer(_BUFFER_BYTES)
    filled = libproc.proc_pidinfo(pid, _BSD_INFO, 0, info, _BUFFER_BYTES)
    if filled <= 0:
        number = ctypes.get_errno()
        if number == errno.ESRCH:
            return False
        raise OSError(number, os.strerror(number), pid)
    state = int.from_bytes(info.raw[_STATE_AT], sys.byteorder)
    return state != _ZOMBIE


def _runs_on_linux(pid: int) -> bool:
    if not Path("/proc/self/stat").exists():
        raise OSError(errno.ENOENT, "no /proc here to ask about a process")
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    # Gone before the open, or reaped between the open and the read.
    except (FileNotFoundError, ProcessLookupError):
        return False
    # The name in parentheses may hold spaces, so the state is the first
    # field after its closing parenthesis.
    state = stat.rsplit(")", 1)[1].split()[0]
    return state != "Z"
