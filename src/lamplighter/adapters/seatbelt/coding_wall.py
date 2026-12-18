"""What a coding session's wall adds to a profile: frozen paths, sockets, a marker.

A copy's protected files can be read and not changed, its commands may
serve and reach unix sockets in their own two folders and open a terminal
of their own and no other, the tests may use the Mac's own addresses but
for the ports the harness serves on, and a marker file and its twin path,
which only this wall may read, let the harness find its processes.
"""

import os
import re
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import FrozenPath

# Characters a path may hold as they are in the name rule's pattern. Any
# other is matched by `.`, which matches more paths, never fewer: the rule
# refuses, so a looser pattern only refuses more.
_PLAIN = re.compile(r"[A-Za-z0-9/_-]")


@dataclass(frozen=True, slots=True)
class CodingWall:
    """The parts a coding session's wall adds to the wall every command has.

    `frozen` are the paths kept as they are, absolute. `loopback` is None
    for no network, or the ports of the Mac's own addresses that stay
    shut. `marker` is the file only this wall may read. The profile is
    written next to it, since a profile of thousands of frozen paths would
    pass the length a command line may have.
    """

    frozen: tuple[FrozenPath, ...]
    loopback: tuple[int, ...] | None
    marker: str


def coding_rules(wall: CodingWall, roots: Sequence[str]) -> str:
    """Give the rules the wall adds, for a profile whose folders are `roots`.

    `roots` are the work folder and the scratch folder, resolved. A locked
    file gets no rule of its own, since the executor sets its flag. The
    folders above each file and frozen folder, up to them, can be neither
    made, renamed nor removed. So no rename of a folder above moves a
    frozen path away, and a frozen file whose folder the copy lacks cannot
    be made by moving in a folder that holds it, or a link to one.
    """
    marker, twin = _string(wall.marker), _string(marker_twin(wall.marker))
    lines = [f"(allow file-read* (literal {marker}) (literal {twin}))"]
    lines.extend(_socket_rules(roots))
    lines.extend(_TERMINAL_RULES)
    # An immutable folder could not be moved aside when the copy is discarded.
    lines.extend(f"(deny file-write-flags (literal {_string(root)}))" for root in roots)
    for frozen in wall.frozen:
        rule = _frozen_rule(frozen, roots[0])
        if rule is not None:
            lines.append(rule)
    lines.extend(_flag_rules(wall.frozen))
    lines.extend(
        f"(deny file-write-create file-write-unlink (literal {_string(folder)}))"
        for folder in _parents(wall.frozen, roots)
    )
    if wall.loopback is not None:
        lines.extend(_loopback_rules(wall.loopback))
    return "\n".join(lines)


def marker_twin(marker: str) -> str:
    """Give a second path beside the marker that only its wall may read.

    The executor makes it, empty, before each command, since the sandbox's
    check denies every process a path where no file is. An app given the
    marker file alone, as through an Open panel, may read the marker but
    not this file, so a process that may read both is behind the wall.
    """
    return f"{marker}.twin"


def _socket_rules(roots: Sequence[str]) -> list[str]:
    # A test suite may serve a unix socket and reach it from another of its
    # processes. A socket in the wall's own folders reaches only what the
    # wall itself serves there, so it opens no way out. The service's socket
    # and every other stay shut. One rule names one folder: on a Mac, a
    # second folder in the same rule was not opened.
    lines: list[str] = []
    for root in roots:
        folder = _string(root)
        lines.append(f"(allow network-bind (local unix-socket (subpath {folder})))")
        lines.append(
            f"(allow network-outbound (remote unix-socket (subpath {folder})))"
        )
    return lines


# A test suite may open a terminal of its own, a pty, to drive a program
# that reads keys. The Mac's kernel marks each pty a walled process opens
# with an extension, and only those open: the terminals you type in were
# made outside and have none, and the base rules already shut their data.
# These are the base policy Codex ships for a terminal, less its rule that
# lets any terminal's controls be used.
_TERMINAL_RULES = (
    "(allow pseudo-tty)",
    '(allow file-read* file-write* file-ioctl (literal "/dev/ptmx"))',
    "(allow file-read* file-write* file-ioctl",
    '  (require-all (regex #"^/dev/ttys[0-9]+$") (extension "com.apple.sandbox.pty")))',
)


def _frozen_rule(rule: FrozenPath, work: str) -> str | None:
    match rule.how:
        case "file":
            return f"(deny file-write* (literal {_string(rule.path)}))"
        case "locked":
            # The disk keeps it: a rule per file would slow every start.
            return None
        case "folder":
            return f"(deny file-write* (subpath {_string(rule.path)}))"
        case "kept":
            return f"(deny file-write-unlink (literal {_string(rule.path)}))"
        case "name":
            pattern = f"^{_pattern(work)}(/.*)?/{_any_case(rule.path)}$"
            return f'(deny file-write* (regex #"{pattern}"))'


def _flag_rules(frozen: Sequence[FrozenPath]) -> list[str]:
    """Shut the change of a flag where it could open a locked file.

    A locked file holds the disk's immutable flag, which its owner may
    clear, so no flag changes in a protected folder or on a protected
    file. Elsewhere flags stay open: a copy made with Python's `copy2`
    sets them, and on a Mac sets them always.
    """
    kept = [rule.path for rule in frozen if rule.how == "kept"]
    tops = [path for path in kept if not _inside(path, kept)]
    files = [
        rule.path
        for rule in frozen
        if rule.how == "locked" and not _inside(rule.path, tops)
    ]
    return [
        *(f"(deny file-write-flags (subpath {_string(top)}))" for top in tops),
        *(f"(deny file-write-flags (literal {_string(file)}))" for file in files),
    ]


def _inside(path: str, folders: Sequence[str]) -> bool:
    return any(path.startswith(folder + "/") for folder in folders)


def _parents(frozen: Sequence[FrozenPath], roots: Sequence[str]) -> list[str]:
    found: set[str] = set()
    for rule in frozen:
        if rule.how not in ("file", "locked", "folder"):
            continue
        folder = os.path.dirname(rule.path)
        while any(folder.startswith(root + "/") for root in roots):
            found.add(folder)
            folder = os.path.dirname(folder)
    return sorted(found)


def _loopback_rules(shut: Sequence[int]) -> list[str]:
    # Each rule names IPv4 and IPv6 apart. On a hosted Mac a deny of one
    # port after an allow written with `ip` let the port through in some
    # tries and not in others; with `ip4` and `ip6` it held in every try.
    lines = [
        _both("allow network-outbound", "remote", "localhost:*"),
        _both("allow network-bind", "local", "localhost:*"),
        _both("allow network-inbound", "local", "localhost:*"),
    ]
    for port in sorted(set(shut)):
        lines.extend(
            [
                _both("deny network-outbound", "remote", f"*:{port}"),
                _both("deny network-bind", "local", f"*:{port}"),
                _both("deny network-inbound", "local", f"*:{port}"),
            ]
        )
    return lines


def _both(rule: str, side: str, address: str) -> str:
    return f'({rule} ({side} ip4 "{address}") ({side} ip6 "{address}"))'


def _string(text: str) -> str:
    # The profile language reads a string as Scheme does.
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _pattern(path: str) -> str:
    return "".join(
        "\\." if c == "." else c if _PLAIN.fullmatch(c) else "." for c in path
    )


def _any_case(name: str) -> str:
    """Give a pattern of the name with each letter in either case.

    The disk folds case, so `Conftest.py` is the file `conftest.py`. The
    names are ASCII, which the settings check, so each letter has two.
    """
    return "".join(
        f"[{c.lower()}{c.upper()}]" if c.isalpha() else _pattern(c) for c in name
    )
