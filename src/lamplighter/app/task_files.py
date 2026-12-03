"""Lists and reads the files of one of the bench's task sets, as git lists them."""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.git_output import git_output
from lamplighter.bench import TaskFile
from lamplighter.ports import Failure

SOURCE = "task_files"


@dataclass(frozen=True, slots=True)
class TaskSet:
    """Where one set of tasks lives in the checkout, from its root.

    `split` is the gate's split file. A tier has none: it is a set to
    measure with, never to gate with, so every task of it runs in every
    run set, and a run set of it names the tier where a gate run set
    names its side of the split.
    """

    name: str
    folder: str
    split: str | None


GATE = TaskSet("gate", "bench/tasks", "bench/split.toml")
# Easiest first. Each tier is a set of its own, so a run set and its
# money stop cover one tier.
TIERS = tuple(
    TaskSet(name, f"bench/tiers/{name}", None)
    for name in ("easy", "moderate", "hard", "very-hard")
)
TASK_SETS = {task_set.name: task_set for task_set in (GATE, *TIERS)}


def task_files(root: Path, task_set: TaskSet) -> list[TaskFile] | Failure:
    """Give every file of the task set's folder and split file, tracked or new.

    What `.gitignore` leaves out is not listed, nor is a tracked file that
    was deleted. Each path is from `root`, with forward slashes. A symbolic
    link is read as a link, with the text it points to, and never followed.
    """
    listed = _listed(root, task_set, "--cached", "--others", "--exclude-standard")
    if isinstance(listed, Failure):
        return listed
    files: list[TaskFile] = []
    try:
        for path in listed:
            # A tracked file deleted from the folder is listed by git, and
            # is not part of the task set any more.
            if os.path.lexists(root / path):
                files.append(_read(root, path))
    except OSError as error:
        return _unavailable(f"A task file could not be read: {error}.")
    return files


def ignored_task_files(root: Path, task_set: TaskSet) -> list[str] | Failure:
    """Give the files of the task set that `.gitignore` leaves out.

    Such a file would drop out of the task set hash without a word, so any
    one of them is a fault of the task set.
    """
    return _listed(root, task_set, "--others", "--ignored", "--exclude-standard")


def _listed(root: Path, task_set: TaskSet, *which: str) -> list[str] | Failure:
    paths = [path for path in (task_set.folder, task_set.split) if path is not None]
    found = git_output(root, "ls-files", *which, "-z", "--", *paths)
    if found is None:
        return _unavailable(f"git could not list the task files in {root}.")
    try:
        text = found.decode("utf-8")
    except UnicodeDecodeError:
        return _unavailable("A task file's name is not UTF-8.")
    # A file that is both tracked and new to the index is listed twice.
    return sorted({path for path in text.split("\0") if path})


def _read(root: Path, path: str) -> TaskFile:
    full = root / path
    mode = full.lstat().st_mode
    if stat.S_ISLNK(mode):
        target = os.readlink(full).encode("utf-8", errors="surrogateescape")
        return TaskFile(path=path, data=target, executable=False, link=True)
    executable = bool(mode & stat.S_IXUSR)
    return TaskFile(path, full.read_bytes(), executable, link=False)


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=SOURCE)
