"""Which folders of this Mac may be opened to the file tools, and where a path lies.

Pure: it reads paths as text. The tool that asks looks at the disk.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import DiskFolder, FolderAccess, name_key
from lamplighter.ports.json_value import JsonValue

# The tool that asks for one.
OPEN_FOLDER = "open_folder"
_DISKS = "/Volumes"
NOT_A_PATH = "Give the folder's whole path, from / or from ~/."
OUTSIDE_HOME = (
    "Only a folder in the user's home folder, or one on another disk, can be opened."
)
TOO_WIDE = (
    "That folder holds too much to open at once. Ask for the one folder inside it"
    " that the task needs."
)
HIDDEN = (
    "A hidden folder, or one inside ~/Library, can't be opened: programs keep their"
    " settings and passwords there."
)
HIDDEN_INSIDE = (
    "A hidden file or folder stays closed in an open folder too: programs keep"
    " their settings and passwords there."
)
LAMPLIGHTERS_OWN = "That folder holds Lamplighter's own files, so it can't be opened."
WORK_FOLDER = "That's in the work folder already. Use the file tools there."


@dataclass(frozen=True, slots=True)
class Places:
    """The folders the rule needs to know, each as its real path.

    `closed` are the ones that are never opened, such as Lamplighter's own
    code, settings and saved state.
    """

    home: str
    work: str
    closed: tuple[str, ...]


def whole_path(path: str, home: str) -> str | None:
    """Give the path from the root with `~`, `.` and `..` worked out, or None.

    None is for a path that starts at neither, since only the work folder's
    paths may be written short.
    """
    if path == "~" or path.startswith("~/"):
        path = home + path[1:]
    if not path.startswith("/") or "\0" in path:
        return None
    parts: list[str] = []
    for part in path.split("/"):
        if part == "..":
            parts = parts[:-1]
        elif part not in ("", "."):
            parts.append(part)
    return "/" + "/".join(parts)


def why_not_opened(path: str, places: Places) -> str | None:
    """Give why the folder at the whole path `path` can't be opened, or None.

    A folder that holds a closed one is refused as well as one inside it: a
    yes to a folder is a yes to everything in it.
    """
    if _holds(places.work, path):
        return WORK_FOLDER
    if any(_holds(path, each) or _holds(each, path) for each in places.closed):
        # The home folder holds them all, and is too wide before it is ours.
        return TOO_WIDE if _holds(path, places.home) else LAMPLIGHTERS_OWN
    if _holds(path, places.home) or _holds(path, places.work):
        return TOO_WIDE
    base = places.home if _holds(places.home, path) else _DISKS
    if not _holds(base, path):
        return OUTSIDE_HOME
    below = _keys(path)[len(_keys(base)) :]
    if not below or (base == _DISKS and len(below) < 2):
        return TOO_WIDE
    if any(part.startswith(".") for part in below) or _in_a_library(below):
        return HIDDEN
    if base == places.home and below[0] == name_key("Library"):
        return HIDDEN
    return None


def why_kept_closed(path: str, folder: DiskFolder) -> str | None:
    """Give why a whole path in an open folder is still not reached, or None."""
    inside = _keys(path)[len(_keys(folder.path)) :]
    hidden = any(part.startswith(".") for part in inside)
    return HIDDEN_INSIDE if hidden or _in_a_library(_keys(path)) else None


def _in_a_library(parts: tuple[str, ...]) -> bool:
    # A copy of a Mac on another disk holds each home folder's Library too.
    users, library = name_key("Users"), name_key("Library")
    return any(
        first == users and third == library
        for first, third in zip(parts, parts[2:], strict=False)
    )


def folder_asked(whole: JsonValue) -> tuple[str, FolderAccess] | None:
    """Give the folder a question would open and how, or None for another question.

    `whole` is what the call's plan showed whole, saved with the question.
    """
    if not isinstance(whole, dict):
        return None
    path, access = whole.get("folder"), whole.get("access")
    if not isinstance(path, str) or access not in ("read", "change"):
        return None
    return path, "read" if access == "read" else "change"


def folder_of(path: str, opened: Sequence[DiskFolder]) -> DiskFolder | None:
    """Give the innermost open folder the whole path lies in, or None."""
    holding = [each for each in opened if _holds(each.path, path)]
    return max(holding, key=lambda each: len(_keys(each.path)), default=None)


def replaced_by(new: DiskFolder, opened: Sequence[DiskFolder]) -> tuple[str, ...]:
    """Give the open folders a yes to `new` takes the place of, by their paths.

    They are the same folder, in any spelling, and each one inside it that
    gives no more than `new` does. So what you were just told is true of all
    of it, and a folder you opened to change before stays so.
    """
    return tuple(
        each.path
        for each in opened
        if _holds(new.path, each.path)
        and (_holds(each.path, new.path) or each.access in ("read", new.access))
    )


def closed_with(path: str, opened: Sequence[DiskFolder]) -> tuple[str, ...]:
    """Give the open folders to close so that nothing in `path` can be reached.

    An open folder around it would still give it, and maybe more of it, so
    that one closes too.
    """
    return tuple(
        each.path
        for each in opened
        if _holds(each.path, path) or _holds(path, each.path)
    )


def below(path: str, folder: DiskFolder) -> str:
    """Give the part of a whole path below the open folder it lies in, "" for itself.

    The two may spell the folder in other cases, which a Mac's disk takes as
    one, so the front is left off by its parts and not by its length.
    """
    parts = [part for part in path.split("/") if part]
    return "/".join(parts[len(_keys(folder.path)) :])


def spelled_as(path: str, folder: DiskFolder) -> str:
    """Give the whole path with its front spelled as the open folder is."""
    return f"{folder.path}/{below(path, folder)}".rstrip("/")


def same_place(one: str, other: str) -> bool:
    """Say whether two whole paths are one, as a Mac's disk takes names."""
    return _keys(one) == _keys(other)


def _holds(folder: str, path: str) -> bool:
    # Whether the path is the folder or lies in it, as a Mac's disk takes names.
    front = _keys(folder)
    return _keys(path)[: len(front)] == front


def _keys(path: str) -> tuple[str, ...]:
    return tuple(name_key(part) for part in path.split("/") if part)
