"""Which paths to close to a run, so it can't open a file kept on this Mac. Pure."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import FileKeptHere

# The most paths one command is closed to. A longer list would pass what a
# command line may hold.
MOST_CLOSED = 2_000
_GIT = ".git"
# Where a path may start in a text: at the start, after a space, a quote, a
# bracket or a comma, or after the ~/ or ./ in front of it.
_START = r"""(?:(?<![^\s"'`(\[<“‘,:;=])|(?<=[~.]/))"""
# A name goes on over a letter, a dash or a slash, and over a dot only when more
# of a name follows it: a sentence may end in a file's name.
_END = r"(?![\w/-])(?!\.\w)"
_IN_FOLDER_END = r"(?![\w.-])"


@dataclass(frozen=True, slots=True)
class ClosedPath:
    """One file, or a folder with all in it: its whole path, and its name to you."""

    path: str
    name: str


def is_named(path: str, texts: Sequence[str]) -> bool:
    """Say whether one of the texts names this file, or a folder it is in.

    A file is named by its own name, or by the end of its path. A name with no
    dot in it may be any word, so it counts only beside the word "file" or with
    a folder in front. A folder counts with a slash behind it or beside the word
    "folder".
    """
    parts = path.strip("/").split("/")
    ends = ["/".join(parts[at:]) for at in range(len(parts))]
    named = [f"{_START}/?{re.escape(end)}{_END}" for end in ends[:-1]]
    own = re.escape(parts[-1])
    if "." in parts[-1].strip("."):
        named.append(f"{_START}{own}{_END}")
    else:
        named.append(_beside("file", own))
    for last in range(1, len(parts)):
        above = parts[:last]
        named.extend(
            f"{_START}/?{re.escape('/'.join(above[at:]))}/{_IN_FOLDER_END}"
            for at in range(last)
        )
        named.append(_beside("folder", re.escape(above[-1])))
    found = re.compile("|".join(named), re.IGNORECASE)
    return any(found.search(text) for text in texts)


def in_few(files: Sequence[FileKeptHere]) -> tuple[ClosedPath, ...]:
    """Give the paths to close: each file, or a folder in place of many.

    A `.git` is closed whole, since git reads nothing of one it can read only in
    part. Past `MOST_CLOSED`, the innermost folder that makes the list short
    enough is closed whole as well. The work folder itself never is, so a list
    of files that lie right in it can stay too long.
    """
    closed = {each.path: each for each in map(_file_or_git, files)}
    while len(closed) > MOST_CLOSED:
        folder = _folder_to_close(list(closed.values()))
        if folder is None:
            break
        inside = f"{folder.path}/"
        closed = {
            path: each for path, each in closed.items() if not path.startswith(inside)
        }
        closed[folder.path] = folder
    return tuple(closed[path] for path in sorted(closed))


def _beside(word: str, name: str) -> str:
    quoted = f"[\"'`“‘]?{name}[\"'`”’]?"
    return rf"\b{word} {quoted}{_END}|{_START}{quoted} {word}\b"


def _file_or_git(file: FileKeptHere) -> ClosedPath:
    for folder in _folders_above(ClosedPath(file.path, file.name)):
        if folder.path.endswith(f"/{_GIT}"):
            return folder
    return ClosedPath(file.path, file.name)


def _folder_to_close(closed: Sequence[ClosedPath]) -> ClosedPath | None:
    counts = Counter(folder for each in closed for folder in _folders_above(each))
    many = [folder for folder, count in counts.items() if count > 1]
    over = len(closed) - MOST_CLOSED
    enough = [folder for folder in many if counts[folder] > over]
    if enough:
        return max(enough, key=lambda folder: (len(folder.path), folder.path))
    return max(many, key=lambda folder: (counts[folder], folder.path), default=None)


def _folders_above(each: ClosedPath) -> list[ClosedPath]:
    # A name from the work folder says which folders lie in it. A whole one
    # doesn't say where to stop, so no folder is closed for it.
    if each.name.startswith("/"):
        return []
    above: list[ClosedPath] = []
    path, name = each.path, each.name.removesuffix("/")
    while "/" in name:
        path, name = path.rpartition("/")[0], name.rpartition("/")[0]
        above.append(ClosedPath(path, f"{name}/"))
    return above
