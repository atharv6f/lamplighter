"""What a coding session's wall adds to a profile: frozen paths, loopback, a marker.

A copy's protected files can be read and not changed, the tests may use
the Mac's own addresses but for the ports the harness serves on, and a
marker file only this wall may read lets the harness find its processes.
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
    """The parts a coding session's wall adds to layer 4's.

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

    `roots` are the work folder and the scratch folder, resolved. A
    frozen folder's parents are closed to renames up to them, so no
    rename of a folder above moves a frozen file away.
    """
    lines = [f"(allow file-read* (literal {_string(wall.marker)}))"]
    lines.extend(_frozen_rule(rule, roots[0]) for rule in wall.frozen)
    lines.extend(
        f"(deny file-write-unlink (literal {_string(folder)}))"
        for folder in _parents(wall.frozen, roots)
    )
    if wall.loopback is not None:
        lines.extend(_loopback_rules(wall.loopback))
    return "\n".join(lines)


def _frozen_rule(rule: FrozenPath, work: str) -> str:
    match rule.how:
        case "file":
            return f"(deny file-write* (literal {_string(rule.path)}))"
        case "folder":
            return f"(deny file-write* (subpath {_string(rule.path)}))"
        case "kept":
            return f"(deny file-write-unlink (literal {_string(rule.path)}))"
        case "name":
            pattern = f"^{_pattern(work)}(/.*)?/{_any_case(rule.path)}$"
            return f'(deny file-write* (regex #"{pattern}"))'


def _parents(frozen: Sequence[FrozenPath], roots: Sequence[str]) -> list[str]:
    found: set[str] = set()
    for rule in frozen:
        if rule.how not in ("file", "folder"):
            continue
        folder = os.path.dirname(rule.path)
        while any(folder.startswith(root + "/") for root in roots):
            found.add(folder)
            folder = os.path.dirname(folder)
    return sorted(found)


def _loopback_rules(shut: Sequence[int]) -> list[str]:
    lines = [
        '(allow network-outbound (remote ip "localhost:*"))',
        '(allow network-bind (local ip "localhost:*"))',
        '(allow network-inbound (local ip "localhost:*"))',
    ]
    for port in sorted(set(shut)):
        lines.extend(
            [
                f'(deny network-outbound (remote ip "localhost:{port}"))',
                f'(deny network-bind (local ip "localhost:{port}"))',
                f'(deny network-inbound (local ip "localhost:{port}"))',
            ]
        )
    return lines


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
