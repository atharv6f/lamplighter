"""Lists a bench trial's work folder from inside its container, file by file.

A trial of a coding task has no copy and no save: its container's work
folder is the copy. So its `run_tests` lists the folder at the trial's
start and again at each call, and the two lists stand in for the base
and the save. The listing runs behind the trial's own wall, as the
agent's commands do, so nothing the agent made is ever opened outside it.
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast

from lamplighter.ports import Command, Executor, Failure

type ListedKind = Literal["file", "link", "unreadable", "other"]

# The most bytes of one file whose text is kept for the diff. A larger
# file is shown as changed or not by its hash alone, and its lines are
# counted inside the container.
MOST_TEXT_BYTES = 1_000_000
# Git takes a file for a binary when a zero byte is in its first 8,000.
_BINARY_PROBE_BYTES = 8_000
# The most the listing may print. A folder whose list is larger cannot be
# judged, as a save too large to make cannot.
MOST_LISTING_BYTES = 64 * 1024 * 1024
LISTING_SECONDS = 120
_SOURCE = "ToolProvider/trial_tests"
# Says whether a folder's own .gitignore ignores everything in it, as
# pytest's cache, a venv and a tool's cache each write one, so git leaves
# the whole folder out of a save. It reads the file only when it is a
# plain file, never through a link or from a pipe. No other .gitignore
# rule is read: the bench's coding tasks carry no .gitignore of their own.
GIT_IGNORES_ALL = r"""
import os, stat
def git_ignores_all(folder):
    try:
        opened = os.open(
            os.path.join(folder, ".gitignore"),
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
    except OSError:
        return False
    try:
        if not stat.S_ISREG(os.fstat(opened).st_mode):
            return False
        data = os.read(opened, 4096)
    finally:
        os.close(opened)
    lines = [line.strip() for line in data.decode("utf-8", "replace").splitlines()]
    return [line for line in lines if line and not line.startswith("#")] == ["*"]
"""
# Each entry of the work folder, without following a link. What a save
# leaves out is left out: Python's byte cache and each folder git ignores
# whole, as the copy's .gitignore and git's own rules leave them out, and
# the notes folder at the top. A folder that cannot be listed is one
# unreadable entry.
_SCRIPT = (
    GIT_IGNORES_ALL
    + r"""
import hashlib, json, sys
root, most, probe = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
found = []
def add(path, rel):
    try:
        info = os.lstat(path)
    except OSError:
        found.append({"path": rel, "kind": "unreadable"}); return
    if stat.S_ISLNK(info.st_mode):
        found.append({"path": rel, "kind": "link", "target": os.readlink(path)})
    elif stat.S_ISDIR(info.st_mode):
        if not git_ignores_all(path):
            walk(path, rel)
    elif not stat.S_ISREG(info.st_mode):
        found.append({"path": rel, "kind": "other"})
    else:
        try:
            with open(path, "rb") as opened:
                data = opened.read()
        except OSError:
            found.append({"path": rel, "kind": "unreadable"}); return
        try:
            text = data.decode("utf-8") if len(data) <= most else None
        except UnicodeDecodeError:
            text = None
        found.append({
            "path": rel, "kind": "file", "size": len(data),
            "executable": bool(info.st_mode & 0o100),
            "sha256": hashlib.sha256(data).hexdigest(), "text": text,
            "lines": data.count(b"\n") + (1 if data and data[-1:] != b"\n" else 0),
            "binary": b"\0" in data[:probe],
        })
def walk(path, rel):
    try:
        names = sorted(os.listdir(path))
    except OSError:
        found.append({"path": rel, "kind": "unreadable"}); return
    for name in names:
        if name == "__pycache__":
            continue
        if not rel and name.casefold() == ".lamplighter":
            continue
        add(os.path.join(path, name), f"{rel}/{name}" if rel else name)
walk(root, "")
print(json.dumps(found))
"""
)


@dataclass(frozen=True, slots=True)
class ListedFile:
    """One entry of the work folder, by its path from the folder.

    A `file` has its size, its owner's execute bit, its SHA-256, its
    number of lines, whether git would take it for a binary, and its text
    when it is UTF-8 and at most `MOST_TEXT_BYTES`. A `link` has its
    target. An `unreadable` or `other` entry, such as a pipe, has neither.
    """

    path: str
    kind: ListedKind
    size: int = 0
    executable: bool = False
    sha256: str = ""
    text: str | None = None
    target: str | None = None
    lines: int = 0
    binary: bool = False


async def list_folder(
    executor: Executor, python: str, folder: str, cwd: str, env: Mapping[str, str]
) -> tuple[ListedFile, ...] | Failure:
    """List every entry of `folder` from inside the container, with its `python`.

    `cwd` is the work folder, where every command of the trial starts.
    `-I -S` reads no variable, no folder of the user's and no site file,
    so nothing the agent left can change how the listing runs.
    """
    command = Command(
        argv=(
            python,
            "-I",
            "-S",
            "-c",
            _SCRIPT,
            folder,
            str(MOST_TEXT_BYTES),
            str(_BINARY_PROBE_BYTES),
        ),
        cwd=cwd,
        env=env,
        profile="read_only",
        wall_ms=LISTING_SECONDS * 1000,
        capture_bytes=MOST_LISTING_BYTES,
    )
    ended = await executor.run(command)
    if isinstance(ended, Failure):
        return ended
    # The port gives a cancelled command a result. The cancel goes on, as
    # the copy's tool passes on a stopped run.
    if ended.cancelled:
        raise asyncio.CancelledError
    if ended.overflowed:
        return _not_listed(f"its list is over {MOST_LISTING_BYTES:,} bytes")
    if ended.exit_code != 0:
        return _not_listed("the listing did not end well")
    return _parsed(ended.output)


def _parsed(output: bytes) -> tuple[ListedFile, ...] | Failure:
    # The script prints one JSON list of objects, each with the keys of its
    # kind. Anything else means the folder was not listed.
    try:
        found = json.loads(output)
    except ValueError:
        return _not_listed("its list is not JSON")
    if not isinstance(found, list):
        return _not_listed("its list is not a list")
    listed: list[ListedFile] = []
    for raw in cast(list[object], found):
        entry = _entry(raw)
        if entry is None:
            return _not_listed("an entry of its list is not one the listing makes")
        listed.append(entry)
    return tuple(listed)


def _entry(raw: object) -> ListedFile | None:
    if not isinstance(raw, dict):
        return None
    entry = cast(dict[str, object], raw)
    path, kind = entry.get("path"), entry.get("kind")
    if not isinstance(path, str) or not path:
        return None
    if kind == "link":
        target = entry.get("target")
        return (
            ListedFile(path, "link", target=target) if isinstance(target, str) else None
        )
    if kind in ("unreadable", "other"):
        return ListedFile(path, cast(ListedKind, kind))
    if kind == "file":
        return _file(path, entry)
    return None


def _file(path: str, entry: dict[str, object]) -> ListedFile | None:
    size, executable = entry.get("size"), entry.get("executable")
    sha, text = entry.get("sha256"), entry.get("text")
    lines, binary = entry.get("lines"), entry.get("binary")
    if (
        type(size) is not int
        or not isinstance(executable, bool)
        or not isinstance(sha, str)
        or not (text is None or isinstance(text, str))
        or type(lines) is not int
        or not isinstance(binary, bool)
    ):
        return None
    return ListedFile(
        path, "file", size, executable, sha, text, lines=lines, binary=binary
    )


def _not_listed(why: str) -> Failure:
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"The work folder could not be listed: {why}.",
        source=_SOURCE,
    )
