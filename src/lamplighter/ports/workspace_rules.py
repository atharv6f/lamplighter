"""The pure rules a copy's tree must pass, written once for every adapter.

Every workspace adapter checks a tree with them, so a refusal reads the
same from each. A Mac's disk takes two names that differ only in
case or in how an accented letter is written as one file, so every path
here is compared by its key: Unicode form NFD, case folded.
"""

import codecs
import os
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.test_rules import TestRules
from lamplighter.ports.visible_text import visible_text

type EntryKind = Literal["blob", "tree", "commit"]
type FrozenHow = Literal["file", "folder", "kept", "locked", "name"]

# Git's modes for a link and for a nested repository, as `ls-tree` gives them.
LINK_MODE = "120000"
NESTED_MODE = "160000"
# The folder of a long job's notes, which no snapshot holds.
NOTES_FOLDER = ".lamplighter"
# A longer path is more than tools are written to take. A Mac takes at most
# 1,024 bytes in one call, which is why the export writes each file
# relative to its own folder.
MOST_PATH_BYTES = 4_096
# A wall's profile names each frozen path but a locked file, and on a Mac
# its start grows with about the square of their number: measured on a CI
# Mac, 1,000 add about 1.2 s to each command and 2,000 about 4.7 s, near
# the wall's own 5 s self-test, and from 6,000 the self-test fails.
MOST_FROZEN = 1_000
# A locked file costs the profile nothing, and each command a look at the
# file's flags before it starts.
MOST_LOCKED = 20_000
# In a copy's scratch: the save's own git folder, the folder the save
# writes its pack in, and the copy's environment.
SAVE_GIT = ".save-git"
SNAPSHOT = ".snapshot"
VENV = "venv"
# A Mac's disk takes no longer file or folder name.
MOST_NAME_BYTES = 255
# Links followed through one path before it is taken as a loop. A Mac's
# kernel gives up after 32 and Linux's after 40, so a longer chain never
# resolves on either.
_MOST_LINKS = 40
# PEP 263's pattern for a line that declares a file's coding.
_CODING = re.compile(rb"^[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")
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


@dataclass(frozen=True, slots=True)
class FrozenPath:
    """One rule of a wall that keeps a path as it is.

    A `file` can be read and not written, made, renamed or removed. A
    `locked` file is one the copy's head has, kept the same way: the disk
    itself holds it, by a flag the wall cannot clear, so the profile need
    not name it. A `folder` can be read and nothing under it written. A `kept` folder
    cannot be renamed or removed, and new files may be made in it. A
    `name` is a file name that can be made nowhere in the work folder;
    its `path` is the name alone. Every other path is absolute.
    """

    how: FrozenHow
    path: str


def name_key(text: str) -> str:
    """Give the key two names share when a Mac's disk takes them as one."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", text).casefold())


def is_under(path: str, protected: str) -> bool:
    """Say whether a relative path is the protected path or lies inside it."""
    key, under = name_key(path), name_key(protected.rstrip("/"))
    return key == under or key.startswith(under + "/")


def is_above(path: str, protected: str) -> bool:
    """Say whether a relative path is a folder the protected path lies in.

    A file or a link there could stand in for that folder, so it would
    hide the protected path or lead it somewhere else.
    """
    key, under = name_key(path), name_key(protected.rstrip("/"))
    return under.startswith(key + "/")


def is_python_path(path: str) -> bool:
    """Say whether a path names a Python file, by its ending in any case."""
    return name_key(path).endswith(".py")


def is_plain_python(data: bytes) -> bool:
    """Say whether a Python file is valid UTF-8 and declares no other coding.

    Python reads a file in the coding its first line declares, or its
    second when the first is blank or a comment, so a file in another
    coding can run what its diff, read as UTF-8, does not show. This reads
    the second line in every case, which refuses a few files Python would
    read as UTF-8, and never passes one it would not.
    """
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    for line in data.splitlines()[:2]:
        declared = _CODING.match(line)
        if declared is not None and not _is_utf8_name(declared.group(1).decode()):
            return False
    return True


def _is_utf8_name(name: str) -> bool:
    # As Python's own reader does: it takes `utf-8` and any `utf-8-` name
    # with `_` read as `-`, in any case, before it asks the codecs.
    normal = name.lower().replace("_", "-")
    if normal == "utf-8" or normal.startswith("utf-8-"):
        return True
    try:
        return codecs.lookup(name).name == "utf-8"
    except LookupError:
        return False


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


def frozen_set(
    entries: Sequence[TreeEntry], rules: TestRules, copy: str, scratch: str
) -> tuple[FrozenPath, ...]:
    """Give the wall's frozen paths for a copy whose head has these entries.

    Each protected folder locks the files and links the head has in it
    and keeps its folders, so a new file may be made there and none of
    yours changed. Any other protected path is locked when the head has
    it as a file or a link, and frozen as a file when the head lacks it,
    so it can be neither changed nor made. The
    save's own git folder, the folder its pack is written in and the
    environment in the scratch folder are frozen whole, and each runner
    file name everywhere.
    """
    # The tree's own spelling of a path, for a setting that spells it in
    # another case: the wall's rules name paths as the disk holds them.
    spelled = {name_key(e.path): e for e in entries}
    frozen: list[FrozenPath] = []
    for protected in protected_paths(rules):
        found = spelled.get(name_key(protected.rstrip("/")))
        path = protected.rstrip("/") if found is None else found.path
        if found is None:
            frozen.append(FrozenPath("file", os.path.join(copy, path)))
        elif found.kind == "tree":
            frozen.extend(_frozen_folder(entries, path, copy))
        else:
            frozen.append(FrozenPath("locked", os.path.join(copy, path)))
    frozen.extend(
        FrozenPath("folder", os.path.join(scratch, name))
        for name in (SAVE_GIT, SNAPSHOT, VENV)
    )
    frozen.extend(FrozenPath("name", name) for name in rules.runner_files)
    return tuple(dict.fromkeys(frozen))


def frozen_size_problem(frozen: Sequence[FrozenPath]) -> str | None:
    """Give why a wall could not start with this frozen set, or None when it can."""
    locked = sum(rule.how == "locked" for rule in frozen)
    if locked > MOST_LOCKED:
        return f"The protected paths hold more than {MOST_LOCKED:,} files."
    if len(frozen) - locked > MOST_FROZEN:
        return (
            f"The protected paths hold more than {MOST_FROZEN:,} folders"
            " and paths your repository lacks."
        )
    return None


def _frozen_folder(
    entries: Sequence[TreeEntry], folder: str, copy: str
) -> list[FrozenPath]:
    inside = [e for e in entries if e.path.startswith(folder + "/")]
    kept = [folder, *(e.path for e in inside if e.kind == "tree")]
    files = [e.path for e in inside if e.kind != "tree"]
    return [
        *(FrozenPath("kept", os.path.join(copy, path)) for path in kept),
        *(FrozenPath("locked", os.path.join(copy, path)) for path in files),
    ]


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
            or any(len(part) > MOST_NAME_BYTES for part in raw.split(b"/"))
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
    # A reason stays one line: a path too long to read is cut, and a tab or
    # a newline in it is shown too, so a name cannot write a line of its own.
    cut = path if len(path) <= 300 else path[:300] + "…"
    return visible_text(cut).replace("\t", "⟨U+0009⟩").replace("\n", "⟨U+000A⟩")
