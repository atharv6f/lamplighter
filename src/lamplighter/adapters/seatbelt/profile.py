"""The profile texts of the wall and of the programs with a wall of their own.

The language is Apple's sandbox profile language, which Apple does not
document. In it the last rule that matches decides, so the order below is
the meaning: reads are allowed, closed under the home folders and the temp
folders, closed to the data of every pseudo-terminal the command did not
open itself, opened again for the two folders, and the store and then the
protected paths are closed last.
The wall's three profiles have no rule about the network, so under
`(deny default)` every connection is refused. The connector server's
profile and the file openers' are not among the wall's, so they are not in
the wall's hash: a command's wall, and the config id it is part of, stay the
same.
"""

import hashlib
import os
from collections.abc import Sequence

from lamplighter.ports import Profile, canonical_json

# What a command line program needs to start under `(deny default)`: the
# base policy that Codex ships, with eight rules left out. Four are for a
# terminal, which only a coding wall's command may open (`coding_wall.py`
# adds its own rules for one). The others are a system
# value Java writes, one device class, OpenMP's shared memory and the power
# service, which nothing here runs yet.
_BASE_RULES = """(version 1)
(deny default)
(allow process-exec)
(allow process-fork)
(allow signal (target same-sandbox))
(allow process-info* (target same-sandbox))
(allow file-write-data
  (require-all (path "/dev/null") (vnode-type CHARACTER-DEVICE)))
(allow sysctl-read
  (sysctl-name "hw.activecpu")
  (sysctl-name "hw.busfrequency_compat")
  (sysctl-name "hw.byteorder")
  (sysctl-name "hw.cacheconfig")
  (sysctl-name "hw.cachelinesize_compat")
  (sysctl-name "hw.cpufamily")
  (sysctl-name "hw.cpufrequency_compat")
  (sysctl-name "hw.cputype")
  (sysctl-name "hw.l1dcachesize_compat")
  (sysctl-name "hw.l1icachesize_compat")
  (sysctl-name "hw.l2cachesize_compat")
  (sysctl-name "hw.l3cachesize_compat")
  (sysctl-name "hw.logicalcpu_max")
  (sysctl-name "hw.machine")
  (sysctl-name "hw.model")
  (sysctl-name "hw.memsize")
  (sysctl-name "hw.ncpu")
  (sysctl-name "hw.nperflevels")
  (sysctl-name-prefix "hw.optional.arm.")
  (sysctl-name-prefix "hw.optional.armv8_")
  (sysctl-name "hw.packages")
  (sysctl-name "hw.pagesize_compat")
  (sysctl-name "hw.pagesize")
  (sysctl-name "hw.physicalcpu")
  (sysctl-name "hw.physicalcpu_max")
  (sysctl-name "hw.logicalcpu")
  (sysctl-name "hw.cpufrequency")
  (sysctl-name "hw.tbfrequency_compat")
  (sysctl-name "hw.vectorunit")
  (sysctl-name "machdep.cpu.brand_string")
  (sysctl-name "kern.argmax")
  (sysctl-name "kern.hostname")
  (sysctl-name "kern.maxfilesperproc")
  (sysctl-name "kern.maxproc")
  (sysctl-name "kern.osproductversion")
  (sysctl-name "kern.osrelease")
  (sysctl-name "kern.ostype")
  (sysctl-name "kern.osvariant_status")
  (sysctl-name "kern.osversion")
  (sysctl-name "kern.secure_kernel")
  (sysctl-name "kern.sysv.semmns")
  (sysctl-name "kern.usrstack64")
  (sysctl-name "kern.version")
  (sysctl-name "sysctl.proc_cputype")
  (sysctl-name "vm.loadavg")
  (sysctl-name-prefix "hw.perflevel")
  (sysctl-name-prefix "kern.proc.pgrp.")
  (sysctl-name-prefix "kern.proc.pid.")
  (sysctl-name-prefix "net.routetable."))
(allow mach-lookup
  (global-name "com.apple.system.opendirectoryd.libinfo"))
(allow ipc-posix-sem)
"""

# `/private/var/folders` holds every user's temp folder. `/private/tmp`, which
# `/tmp` links to, and `/private/var/tmp` are shared: any program of yours may
# leave a file there that others can read. Closing the three broke none of git,
# Python, mktemp, sort, a process pool or a here-document on a Mac, because a
# command's temp folder is in the scratch folder. A folder's
# own details stay readable everywhere: git looks at every folder above the
# work folder, and stops with "Invalid path '/Users'" when it cannot.
CLOSED_TO_READS = (
    "/Users",
    "/Volumes",
    "/Library/Keychains",
    "/private/var/root",
    "/private/var/folders",
    "/private/tmp",
    "/private/var/tmp",
)
_CLOSED = "\n".join(f'  (subpath "{folder}")' for folder in CLOSED_TO_READS)
# A terminal window, ssh and tmux each give you a pseudo-terminal,
# /dev/ttysN, which is yours to read, and the keys you type wait there: a
# read of its data would take them, so every one is shut. The one exception
# is a terminal the walled command opened itself, which the system marks
# with the pty extension; only a wall that allows making terminals has one.
# The exception lives inside the deny because on a Mac a plain deny here
# beat a later allow for marked terminals, though the last rule matching
# should decide, and the wall could not open its own. /dev/tty needs no
# rule, as a walled process starts in a session of its own and has none.
TERMINALS_SHUT = (
    '(deny file-read-data (require-all (regex #"^/dev/ttys[0-9]+$")'
    ' (require-not (extension "com.apple.sandbox.pty"))))'
)
_READ_CLOSED = f"""
(allow file-read*)
(deny file-read*
{_CLOSED})
{TERMINALS_SHUT}
(allow file-read-metadata (vnode-type DIRECTORY))
"""

_READ_FOLDERS = """
(allow file-read* (subpath (param "WORK")) (subpath (param "SCRATCH")))
"""

# The two folders may be written, but not removed or renamed themselves, so
# a command cannot swap one for a link to somewhere else.
_WRITE = """
(allow file-write* (subpath (param "WORK")) (subpath (param "SCRATCH")))
(deny file-write-unlink
  (require-all (literal (param "WORK")) (vnode-type DIRECTORY)))
(deny file-write-unlink
  (require-all (literal (param "SCRATCH")) (vnode-type DIRECTORY)))
"""

# A check writes only in its own scratch folder, where `TMPDIR` points, so
# `mktemp` and `sort` work. It cannot be `read_only` with a deny added: no
# deny can open a write. macOS's bash, 3.2, makes a here-document's file in
# /tmp, /var/tmp or the current folder and never in `TMPDIR`, so a check in
# bash cannot use a here-document or a here-string.
_CHECK_WRITE = """
(allow file-write* (subpath (param "SCRATCH")))
(deny file-write-unlink
  (require-all (literal (param "SCRATCH")) (vnode-type DIRECTORY)))
"""

# A check may be written in Python, which reads its own library to start. Python
# may be installed under `/Users`, so its folder is opened again.
_CHECK_READ = """
(allow file-read* (subpath (param "PYTHON")))
"""

# A check judges what a run left in the work folder, so it must not run it.
_CHECK_START = """
(deny process-exec (subpath (param "WORK")) (subpath (param "SCRATCH")))
"""

_STATE = """
(deny file-read* file-write* (subpath (param "STATE")))
"""

_READ = (_READ_CLOSED, _READ_FOLDERS)

PROFILES: dict[Profile, str] = {
    "read_only": "\n".join(rules.strip() for rules in (_BASE_RULES, *_READ, _STATE)),
    "workspace_write": "\n".join(
        rules.strip() for rules in (_BASE_RULES, *_READ, _WRITE, _STATE)
    ),
    "check": "\n".join(
        rules.strip()
        for rules in (
            _BASE_RULES,
            *_READ,
            _CHECK_READ,
            _CHECK_WRITE,
            _CHECK_START,
            _STATE,
        )
    ),
}

# A connector server is a program of its own, not a command in a work
# folder. It reads its program file, which may be under `/Users`, and keeps
# whatever it writes in its own folder, which is its `HOME` and `TMPDIR`.
# A program is started without being read, so no other program in the
# places closed to reads may start: not one beside its own, and not one it
# wrote in its folder.
# It reaches other hosts by IP, never this Mac itself, where the trace store
# and the local models listen with no sign-in. The sandbox's `localhost`
# covers this Mac's own addresses as well as loopback, so a service that
# listens on every address is closed too. Of the Unix sockets it reaches
# only name lookup's: an open `network-outbound` would let it reach the
# service's own socket and answer a question in your place. `trustd`, the
# trust agent and `configd` are what a TLS client asks to trust a
# certificate and to find the system's proxies.
_SERVER = """
(allow file-read* (literal (param "PROGRAM")))
(deny process-exec
  (subpath "/Users")
  (subpath "/Volumes")
  (subpath "/private/var/folders")
  (subpath "/private/tmp")
  (subpath "/private/var/tmp"))
(allow process-exec (literal (param "PROGRAM")))
(allow file-read* file-write* (subpath (param "SERVER")))
(deny file-write-unlink
  (require-all (literal (param "SERVER")) (vnode-type DIRECTORY)))
(allow network-outbound (remote ip))
(deny network-outbound (remote ip "localhost:*"))
(allow network-outbound
  (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))
(allow mach-lookup
  (global-name "com.apple.trustd.agent")
  (global-name "com.apple.TrustEvaluationAgent")
  (global-name "com.apple.SystemConfiguration.configd"))
"""

CONNECTOR_SERVER = "\n".join(
    rules.strip() for rules in (_BASE_RULES, _READ_CLOSED, _SERVER, _STATE)
)

# A program that opens an image or a PDF from outside gets the least a Python
# program can start with. It reads Python and its packages, which may be under
# `/Users`, and its own file. It takes the file and gives what it made of it
# through its streams, so it writes no file, starts no other program and connects
# to nothing, and one that is taken over can only give back a wrong answer.
# `sandbox-exec` turns into the program without a fork, and Python itself is
# the one program that may start, since a framework's Python starts twice.
# A folder's own details are opened again, since Python looks at every folder
# above its own files, and a protected one may be among them.
_OPENER = """
(allow file-read-metadata (vnode-type DIRECTORY))
(allow file-read*
  (subpath (param "PACKAGES"))
  (subpath (param "PYTHON"))
  (literal (param "PROGRAM")))
(deny process-fork)
(deny process-exec)
(allow process-exec (subpath (param "PYTHON")))
"""


def protected_param(place: int) -> str:
    """Give the name of the parameter that holds the protected path at `place`."""
    return f"PROTECTED_{place}"


def profile_text(profile: Profile, protected: int) -> str:
    """Give the text of one profile for this many protected paths.

    Each protected path is closed to reads and writes, as the store is. The
    rule comes last, so no folder opened above opens one again.
    """
    return _closed(PROFILES[profile], protected)


def closed_rules(closed: Sequence[str], roots: Sequence[str]) -> str:
    """Give the rules that close these paths of `roots` to one command."""
    return _shut("file-read* file-write*", closed, roots)


def held_rules(held: Sequence[str], roots: Sequence[str]) -> str:
    """Give the rules that let one command read these paths of `roots`, not write."""
    # A second name for the file would let it be written through that name.
    return _shut("file-write* file-link", held, roots)


def _shut(operations: str, shut: Sequence[str], roots: Sequence[str]) -> str:
    # They go last. A folder above such a path keeps its place, since a file whose
    # folder was moved would no longer be where the rule shuts it.
    if not shut:
        return ""
    paths = "\n  ".join(f"(subpath {quoted(path)})" for path in shut)
    lines = [f"(deny {operations}\n  {paths})"]
    lines.extend(
        f"(deny file-write-unlink (literal {quoted(folder)}))"
        for folder in _folders_above(shut, roots)
    )
    return "\n".join(lines)


# Git runs the hooks and the settings it finds in a `.git` with no wall, the next time
# you use it there. The Mac's disk takes `.GIT` for the same name. A repository's own
# folder may be moved: it takes its `.git` with it, and the rule still finds that.
GIT_SHUT_RULE = '(deny file-write* file-link (regex #"/\\.[gG][iI][tT](/|$)"))'


def _folders_above(paths: Sequence[str], roots: Sequence[str]) -> list[str]:
    found: set[str] = set()
    for path in paths:
        folder = os.path.dirname(path)
        while any(folder.startswith(f"{root}/") for root in roots):
            found.add(folder)
            folder = os.path.dirname(folder)
    return sorted(found)


def quoted(text: str) -> str:
    """Give a text as the profile language writes a string, which is as Scheme does."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def connector_server_text(protected: int) -> str:
    """Give the text of the connector server's profile for this many protected paths."""
    return _closed(CONNECTOR_SERVER, protected)


def opener_text(protected: int) -> str:
    """Give the text of a file opener's profile for this many protected paths.

    The protected paths are closed before the program and its packages are
    opened, and not last as in the other profiles: the checkout is one of
    them, and it holds the program and often the packages too. Nothing else
    in the checkout opens again.
    """
    closed = _closed(f"{_BASE_RULES.strip()}\n{_READ_CLOSED.strip()}", protected)
    return "\n".join((closed, _OPENER.strip(), _STATE.strip()))


def coding_profile_text(profile: Profile, protected: int, added: str) -> str:
    """Give the text of one profile with a coding session's rules `added`.

    They go before the store's rule and the protected paths', so a marker
    they let be read can open neither, and after every rule that allows a
    write, so a frozen path they close stays closed.
    """
    state = _STATE.strip()
    text = profile_text(profile, protected)
    at = text.index(state)
    return f"{text[:at]}{added}\n{text[at:]}"


def profiles_sha256(protected: int) -> str:
    """Give the SHA-256 of the three texts, as the wall's record names them."""
    return texts_sha256([profile_text(profile, protected) for profile in PROFILES])


def texts_sha256(texts: Sequence[str]) -> str:
    """Give the SHA-256 that names a wall's three texts, in the order of PROFILES."""
    named = ["profiles", *texts]
    return hashlib.sha256(canonical_json(named).encode("utf-8")).hexdigest()


def _closed(text: str, protected: int) -> str:
    if protected == 0:
        return text
    paths = "\n  ".join(
        f'(subpath (param "{protected_param(place)}"))' for place in range(protected)
    )
    return f"{text}\n(deny file-read* file-write*\n  {paths})"
