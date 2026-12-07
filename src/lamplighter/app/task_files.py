"""Lists and reads the files of one of the bench's task sets, as git lists them."""

import io
import os
import stat
import tarfile
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.git_output import git_output
from lamplighter.bench import TaskFile, TaskForm
from lamplighter.ports import Failure

SOURCE = "task_files"


@dataclass(frozen=True, slots=True)
class TaskSet:
    """Where one set of tasks lives in the checkout, from its root.

    `split` is the gate's split file. A tier has none: it is a set to
    measure with, never to gate with, so every task of it runs in every
    run set, and a run set of it names the tier where a gate run set
    names its side of the split. `form` is what its tasks' task.toml says.
    """

    name: str
    folder: str
    split: str | None
    form: TaskForm


# The shipped run limit is 1,200 seconds, and the long-run configs' is
# 3,600. Harbor's timeout is a backstop 300 seconds behind each.
_SHORT = 1500.0
_LONG = 3900.0
GATE = TaskSet("gate", "bench/tasks", "bench/split.toml", TaskForm(None, _SHORT))
# Easiest first. Each tier is a set of its own, so a run set and its
# money stop cover one tier. Hard and very hard run under the long configs.
TIERS = tuple(
    TaskSet(name, f"bench/tiers/{name}", None, TaskForm(name, timeout))
    for name, timeout in (
        ("easy", _SHORT),
        ("moderate", _SHORT),
        ("hard", _LONG),
        ("very-hard", _LONG),
    )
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


def task_files_at(
    root: Path, task_set: TaskSet, revision: str
) -> list[TaskFile] | Failure:
    """Give every file of the task set's folder and split file in commit `revision`.

    It reads the commit, never the folder, so what a later commit or an
    edit not yet committed changed does not count.
    """
    paths = [path for path in (task_set.folder, task_set.split) if path is not None]
    archive = git_output(root, "archive", "--format=tar", revision, "--", *paths)
    if archive is None:
        return _unavailable(f"git could not read the task files of {revision}.")
    files: list[TaskFile] = []
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if member.issym():
                target = member.linkname.encode("utf-8", errors="surrogateescape")
                files.append(TaskFile(member.name, target, False, link=True))
            elif member.isfile():
                data = tar.extractfile(member)
                assert data is not None  # A regular file always has its bytes.
                executable = bool(member.mode & stat.S_IXUSR)
                files.append(TaskFile(member.name, data.read(), executable, False))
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
