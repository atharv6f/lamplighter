"""The pure rules a copy's tree must pass, written once for every adapter.

Every workspace adapter checks a tree with them, so a refusal reads the
same from each. A Mac's disk takes two names that differ only in
case or in how an accented letter is written as one file, so every path
here is compared by its key: Unicode form NFD, case folded.
"""

import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.test_rules import TestRules
from lamplighter.ports.visible_text import visible_text

type EntryKind = Literal["blob", "tree", "commit"]

# Git's modes for a link and for a nested repository, as `ls-tree` gives them.
LINK_MODE = "120000"
NESTED_MODE = "160000"
# The folder of a long job's notes, which no snapshot holds.
NOTES_FOLDER = ".lamplighter"
# Past this a path cannot be written on a Mac, and some tools cut it.
MOST_PATH_BYTES = 4_096
# Links followed through one path before it is taken as a loop, as the
# kernel's own limit is about this.
_MOST_LINKS = 40
# The code points git's `is_hfs_dotgit` leaves out when it compares a name
# with `.git`, since the Mac's older disk format leaves them out too.
_GIT_IGNORED = frozenset(
    [*range(0x200C, 0x2010), *range(0x202A, 0x202F), *range(0x206A, 0x2070), 0xFEFF]
)


@dataclass(frozen=True, slots=True)
class TreeEntry:
    """One entry of a tree, as `ls-tree -r -t` lists it.

    `kind` is `blob` for a file or a link, `tree` for a folder and
    `commit` for a nested repository. `target` is a link's target, and
    None for anything else.
    """

    mode: str
    kind: EntryKind
    sha: str
    path: str
    target: str | None = None


def name_key(text: str) -> str:
    """Give the key two names share when a Mac's disk takes them as one."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", text).casefold())


def is_under(path: str, protected: str) -> bool:
    """Say whether a relative path is the protected path or lies inside it."""
    key, under = name_key(path), name_key(protected)
    return key == under or key.startswith(under + "/")


def is_runner_name(part: str, names: Iterable[str]) -> bool:
    """Say whether a file name is one the test runner or Python loads on its own."""
    key = name_key(part)
    return any(key == name_key(name) for name in names)


def protected_paths(rules: TestRules) -> tuple[str, ...]:
    """Give the paths the rules protect: the listed ones, and each `-m` module's.

    Python looks in the current folder before its own library, so a
    `unittest.py` or `unittest/` at the top of the tree would run in place
    of the real one.
    """
    modules = (
        path
        for module in rules.modules
        for path in (f"{module.split('.')[0]}.py", module.split(".")[0])
    )
    return tuple(dict.fromkeys((*rules.protected, *modules)))


def tree_problem(entries: Sequence[TreeEntry]) -> str | None:
    """Give why a tree may not leave the stage, or None when it may.

    The rules are checked in their order, and the first that holds gives
    its reason. A path in a reason shows its hidden characters.
    """
    checks = (
        _nested,
        _bad_part,
        _git_name,
        _link_out,
        _two_names,
        _unsafe_path,
        _notes_folder,
    )
    return next(
        (found for check in checks if (found := check(entries)) is not None), None
    )


def _parts(path: str) -> list[str]:
    return path.split("/")


def _nested(entries: Sequence[TreeEntry]) -> str | None:
    for entry in entries:
        if entry.mode == NESTED_MODE:
            return f"The tree holds a nested repository at {_shown(entry.path)}."
    return None


def _bad_part(entries: Sequence[TreeEntry]) -> str | None:
    for entry in entries:
        if any(part in ("", ".", "..") for part in _parts(entry.path)):
            return (
                f"The tree holds the path {_shown(entry.path)}, which is not allowed."
            )
    return None


def _git_name(entries: Sequence[TreeEntry]) -> str | None:
    for entry in entries:
        if any(_is_dot_git(part) for part in _parts(entry.path)):
            return f"The tree holds a .git name at {_shown(entry.path)}."
    return None


def _is_dot_git(part: str) -> bool:
    kept = "".join(c for c in part if ord(c) not in _GIT_IGNORED)
    return name_key(kept) == ".git"


def _link_out(entries: Sequence[TreeEntry]) -> str | None:
    by_key = {name_key(e.path): e for e in entries}
    for entry in entries:
        if entry.mode == LINK_MODE and _leaves(entry, by_key):
            return f"The tree holds a link that leaves it at {_shown(entry.path)}."
    return None


def _leaves(link: TreeEntry, by_key: Mapping[str, TreeEntry]) -> bool:
    """Say whether a link reaches outside the tree when it is followed.

    Its target is walked one part at a time from the link's own folder,
    and each link met on the way is followed from its own folder, as the
    disk does. So a pair such as `d -> .` and `e -> d/..`, each inside as
    text, is found to reach the folder above the tree.
    """
    target = link.target or ""
    if target.startswith("/"):
        return True
    where: list[str] = _parts(link.path)[:-1]
    pending = [*_parts(target)]
    followed = 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not where:
                return True
            where.pop()
            continue
        where.append(part)
        met = by_key.get(name_key("/".join(where)))
        if met is not None and met.mode == LINK_MODE:
            followed += 1
            inner = met.target or ""
            if followed > _MOST_LINKS or inner.startswith("/"):
                return True
            where.pop()
            pending = [*_parts(inner), *pending]
    return False


def _two_names(entries: Sequence[TreeEntry]) -> str | None:
    seen: dict[str, str] = {}
    for entry in entries:
        key = name_key(entry.path)
        first = seen.setdefault(key, entry.path)
        if first != entry.path:
            return (
                "The tree holds two names for one file on a Mac:"
                f" {_shown(first)} and {_shown(entry.path)}."
            )
    return None


def _unsafe_path(entries: Sequence[TreeEntry]) -> str | None:
    for entry in entries:
        raw = entry.path.encode("utf-8", "surrogateescape")
        if (
            len(raw) > MOST_PATH_BYTES
            or any(b < 0x20 or b == 0x7F for b in raw)
            or _not_utf8(entry.path)
        ):
            return (
                "The tree holds a path that cannot be written safely:"
                f" {_shown(entry.path)}."
            )
    return None


def _not_utf8(path: str) -> bool:
    # A byte that is not UTF-8 was read as a lone surrogate. A Mac's disk
    # takes only UTF-8 names, so such a file could be saved and never
    # written out again.
    return any("\udc80" <= character <= "\udcff" for character in path)


def _notes_folder(entries: Sequence[TreeEntry]) -> str | None:
    for entry in entries:
        if name_key(_parts(entry.path)[0]) == NOTES_FOLDER:
            return f"The tree holds the notes folder {NOTES_FOLDER}."
    return None


def _shown(path: str) -> str:
    # A path too long to read is cut, so a reason stays one line.
    return visible_text(path if len(path) <= 300 else path[:300] + "…")
