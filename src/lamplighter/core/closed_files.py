"""Which paths to close to a run, so it can't open a file kept on this Mac. Pure."""

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from lamplighter.ports import FileKeptHere, name_key

# The most paths one command is closed to. The wall's start grows with about the
# square of their number: on a Mac, 1,000 add about 1.2 s to each command.
MOST_CLOSED = 500
_GIT = ".git"
# What stands between a path and the text around it, in front of the path.
_APART = "\\s\"'`(\\[<“‘,:;=@*"
_LEAD = re.compile(f"[^{_APART}]*$")
_STARTS = ("", "/", "./", "../", "~/")
# One more than the longest of them.
_LEAD_ROOM = 4
# A name goes on over a letter, a dash or a slash, and over a dot only when more
# of a name follows it: a sentence may end in a file's name.
_GOES_ON = re.compile(r"[\w/-]|\.\w")
_FOLDER_GOES_ON = re.compile(r"[\w.-]")
_WORD_BEFORE = re.compile(r"\b(file|folder) [\"'`“‘]?$")
_WORD_AFTER = re.compile(r"[\"'`”’]? (file|folder)\b")
# Longer than any word before a name, with its quote.
_WORD_ROOM = 12


@dataclass(frozen=True, slots=True)
class ClosedPath:
    """One file, or a folder with all in it: its whole path, and its name to you."""

    path: str
    name: str


class NamedFiles:
    """Says which files the texts of your messages name."""

    def __init__(self, texts: Sequence[str]) -> None:
        """Look in these texts."""
        self._texts = [name_key(text) for text in texts]
        # Thousands of files can share a folder, which is looked for once.
        self._folders: dict[str, bool] = {}

    def __contains__(self, file: FileKeptHere) -> bool:
        """Say whether a text names this file, or a folder it is in.

        A file is named by its own name, or by the end of its path. A name with
        no dot in it may be any word, so it counts only beside the word "file" or
        with a folder in front. A folder counts with a slash behind it or beside
        the word "folder", and only below the work folder: that one has them all.
        """
        path = name_key(file.path)
        if any(_names_file(text, path) for text in self._texts):
            return True
        if file.name.startswith("/"):
            return False
        top = name_key(file.top)
        folder = path.rpartition("/")[0]
        while len(folder) > len(top):
            if self._names_folder(folder):
                return True
            folder = folder.rpartition("/")[0]
        return False

    def _names_folder(self, folder: str) -> bool:
        if folder not in self._folders:
            self._folders[folder] = any(
                _names_folder(text, folder) for text in self._texts
            )
        return self._folders[folder]


def in_few(files: Sequence[FileKeptHere]) -> tuple[ClosedPath, ...]:
    """Give the paths to close: each file, or a folder in place of many.

    A `.git` is closed whole, since git reads nothing of one it can read only in
    part. Past `MOST_CLOSED`, the innermost folder that makes the list short
    enough is closed whole as well. The work folder itself never is, nor the
    scratch folder, so a list of files that lie right in one can stay too long.
    """
    tops = {file.top for file in files}
    closed = {each.path: each for each in map(_file_or_git, files)}
    while len(closed) > MOST_CLOSED:
        folder = _folder_to_close(list(closed.values()), tops)
        if folder is None:
            break
        inside = f"{folder.path}/"
        closed = {
            path: each for path, each in closed.items() if not path.startswith(inside)
        }
        closed[folder.path] = folder
    return tuple(closed[path] for path in sorted(closed))


def _names_file(text: str, path: str) -> bool:
    *folders, name = path.strip("/").split("/")
    is_plain = "." not in name
    for start, end in _places(text, name):
        above = _folders_before(text, start, folders)
        if above is None or _GOES_ON.match(text, end):
            continue
        if above or not is_plain or _is_beside("file", text, start, end):
            return True
    return False


def _names_folder(text: str, path: str) -> bool:
    *folders, name = path.strip("/").split("/")
    for start, end in _places(text, name):
        above = _folders_before(text, start, folders)
        if above is None:
            continue
        if text.startswith("/", end) and not _FOLDER_GOES_ON.match(text, end + 1):
            return True
        beside = _is_beside("folder", text, start, end)
        if beside and not _GOES_ON.match(text, end):
            return True
    return False


def _places(text: str, name: str) -> Iterator[tuple[int, int]]:
    at = text.find(name)
    while at != -1:
        yield at, at + len(name)
        at = text.find(name, at + 1)


def _folders_before(text: str, start: int, folders: Sequence[str]) -> int | None:
    """Count the file's own folders written in front of it, or None for other ones."""
    count = 0
    while not _starts_path(text, start):
        if count == len(folders):
            return None
        above = f"{folders[-1 - count]}/"
        if not text.endswith(above, 0, start):
            return None
        start -= len(above)
        count += 1
    return count


def _starts_path(text: str, at: int) -> bool:
    lead = _LEAD.search(text, max(0, at - _LEAD_ROOM), at)
    return lead is None or lead.group() in _STARTS


def _is_beside(word: str, text: str, start: int, end: int) -> bool:
    before = _WORD_BEFORE.search(text, max(0, start - _WORD_ROOM), start)
    after = _WORD_AFTER.match(text, end)
    return any(found is not None and found[1] == word for found in (before, after))


def _file_or_git(file: FileKeptHere) -> ClosedPath:
    each = ClosedPath(file.path, file.name)
    for folder in _folders_above(each, {file.top}):
        if folder.path.endswith(f"/{_GIT}"):
            return folder
    return each


def _folder_to_close(closed: Sequence[ClosedPath], tops: set[str]) -> ClosedPath | None:
    counts = Counter(folder for each in closed for folder in _folders_above(each, tops))
    many = [folder for folder, count in counts.items() if count > 1]
    over = len(closed) - MOST_CLOSED
    enough = [folder for folder in many if counts[folder] > over]
    if enough:
        return max(enough, key=lambda folder: (len(folder.path), folder.path))
    return max(many, key=lambda folder: (counts[folder], folder.path), default=None)


def _folders_above(each: ClosedPath, tops: set[str]) -> list[ClosedPath]:
    above: list[ClosedPath] = []
    path, name = each.path, each.name.removesuffix("/")
    while (path := path.rpartition("/")[0]) and path not in tops:
        name = name.rpartition("/")[0]
        above.append(ClosedPath(path, f"{name}/"))
    return above
