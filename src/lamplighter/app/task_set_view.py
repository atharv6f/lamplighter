"""The bench's task set as the commands see it: the tasks, their split, their faults.

It is worked out from the files' plain values, and reads nothing itself.
"""

import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.app.task_files import TaskSet
from lamplighter.bench import (
    GROUPS,
    Split,
    TaskFile,
    split,
    split_added,
    task_faults,
    task_set_hash,
)
from lamplighter.ports import Failure

# The held-out side's largest size, so that a held-out experiment costs
# about ten dollars. A group is retired before another is added past it.
MOST_HELD_OUT = 40


@dataclass(frozen=True, slots=True)
class TaskSetView:
    """The tasks by name with their group, the split, the hash and every fault.

    A task whose group cannot be read has the group "". For the gate's
    set, `split` is what its split file holds, and is None when the file
    cannot be read. With no fault, it is also what the split rules give:
    the first thirty by the split function, each added group by its own,
    less the retired tasks. A tier has no split file, and every one of its
    tasks is on the dev side.
    """

    groups: dict[str, str]
    split: Split | None
    hash: str
    faults: tuple[str, ...]

    def side(self, task: str) -> str:
        """Give the side of the split a task is on, or "" when it is on none."""
        if self.split is None:
            return ""
        if task in self.split.dev:
            return "dev"
        return "held_out" if task in self.split.held_out else ""


def task_set_view(
    files: Iterable[TaskFile], ignored: Sequence[str], task_set: TaskSet
) -> TaskSetView:
    """Check the task set's files and give what they hold.

    `ignored` names the task files git leaves out, each of which is a
    fault: it would drop out of the hash without a word.
    """
    files = list(files)
    by_task: dict[str, list[TaskFile]] = {}
    faults = [
        f"{path} is left out by .gitignore, so it would not count in the hash."
        for path in ignored
    ]
    split_text: bytes | None = None
    for file in files:
        if file.path == task_set.split:
            split_text = file.data
            continue
        name, _, inner = file.path.removeprefix(f"{task_set.folder}/").partition("/")
        if not inner:
            faults.append(f"{file.path} is not inside a task's folder.")
            continue
        by_task.setdefault(name, []).append(
            TaskFile(inner, file.data, file.executable, file.link)
        )
    read = None if task_set.split is None else _split_file(task_set.split, split_text)
    added = read.added if isinstance(read, _SplitFile) else ()
    allowed = GROUPS | {group for group, _ in added}
    groups: dict[str, str] = {}
    for name, inner_files in sorted(by_task.items()):
        found_faults = task_faults(name, inner_files, task_set.form, allowed)
        faults.extend(f"{name}: {fault}" for fault in found_faults)
        groups[name] = _group(inner_files)
    if task_set.split is None or read is None:
        found, split_faults = _all_dev(groups)
    else:
        found, split_faults = _split(task_set.split, read, groups)
    return TaskSetView(groups, found, task_set_hash(files), (*faults, *split_faults))


@dataclass(frozen=True, slots=True)
class _SplitFile:
    # What split.toml holds: the seed, the two sides, each added group with
    # its tasks in the order of the file, and the retired tasks.
    seed: str
    split: Split
    added: tuple[tuple[str, tuple[str, ...]], ...]
    retired: tuple[str, ...]


def _group(files: list[TaskFile]) -> str:
    toml = next((f for f in files if f.path == "task.toml"), None)
    try:
        parsed = tomllib.loads(toml.data.decode("utf-8")) if toml else {}
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return ""
    group = parsed.get("metadata", {}).get("group")
    return group if isinstance(group, str) else ""


def _all_dev(groups: dict[str, str]) -> tuple[Split | None, list[str]]:
    # With no split, a set with no task would make a run set of nothing.
    if not groups:
        return None, ["There is no task."]
    return Split(tuple(sorted(groups)), ()), []


def _split(
    path: str, read: _SplitFile | str, groups: dict[str, str]
) -> tuple[Split | None, list[str]]:
    if isinstance(read, str):
        return None, [read]
    found = read.split
    if "" in groups.values():
        return found, ["The split cannot be worked out: a task has no group."]
    if not groups:
        return found, ["The split cannot be worked out: there is no task."]
    by_group: dict[str, list[str]] = {}
    for name, group in groups.items():
        by_group.setdefault(group, []).append(name)
    problem = _added_fault(path, read, by_group) or _retired_fault(
        path, read, groups, by_group
    )
    if problem is not None:
        return found, [problem]
    worked_out = _worked_out(read, by_group)
    if isinstance(worked_out, Failure):
        return found, [f"The split cannot be worked out: {worked_out.message}"]
    if (sorted(found.dev), sorted(found.held_out)) != (
        list(worked_out.dev),
        list(worked_out.held_out),
    ):
        return found, [
            f"{path} is not what the split function gives:"
            f" dev is {', '.join(worked_out.dev)}."
        ]
    if len(worked_out.held_out) > MOST_HELD_OUT:
        return found, [
            f"The held-out side has {len(worked_out.held_out)} tasks that are not"
            f" retired, over the most of {MOST_HELD_OUT}."
        ]
    return worked_out, []


def _added_fault(
    path: str, read: _SplitFile, by_group: dict[str, list[str]]
) -> str | None:
    # Each added group is new, named once, and lists exactly its tasks, and
    # no task is in a group the split does not know, which would put it on
    # neither side.
    names = [group for group, _ in read.added]
    for group, tasks in by_group.items():
        if group not in GROUPS and group not in names:
            return f"{path} does not add the group {group} of {tasks[0]}."
    for group, tasks in read.added:
        if not tasks:
            return f"{path} adds the group {group} with no tasks."
        if group in GROUPS or names.count(group) > 1:
            return f"{path} adds the group {group}, which it already has."
        if sorted(tasks) != sorted(by_group.get(group, [])):
            return (
                f"{path} lists other tasks for the group {group} than the tasks"
                " whose task.toml names it."
            )
    return None


def _retired_fault(
    path: str, read: _SplitFile, groups: dict[str, str], by_group: dict[str, list[str]]
) -> str | None:
    # A group leaves whole, or not at all.
    retired = set(read.retired)
    for task in read.retired:
        if task not in groups:
            return f"{path} retires {task}, which is not a task."
        if not retired.issuperset(by_group[groups[task]]):
            return (
                f"{path} retires part of the group {groups[task]}: retire all of"
                " its tasks or none."
            )
    return None


def _worked_out(read: _SplitFile, by_group: dict[str, list[str]]) -> Split | Failure:
    # The first thirty keep the split they had, each added group is split on
    # its own, and retired tasks are on neither side.
    first = {group: tasks for group, tasks in by_group.items() if group in GROUPS}
    base = split(read.seed, first)
    if isinstance(base, Failure):
        return base
    sides = [base, *(split_added(read.seed, tasks) for _, tasks in read.added)]
    retired = set(read.retired)
    return Split(
        tuple(sorted(t for side in sides for t in side.dev if t not in retired)),
        tuple(sorted(t for side in sides for t in side.held_out if t not in retired)),
    )


def _split_file(path: str, text: bytes | None) -> _SplitFile | str:
    if text is None:
        return f"There is no {path}."
    try:
        parsed = tomllib.loads(text.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return f"{path} is not TOML."
    seed = parsed.get("seed")
    dev, held_out = _names(parsed.get("dev")), _names(parsed.get("held_out"))
    added, retired = _added(parsed.get("added")), _names(parsed.get("retired"))
    if (
        set(parsed) != {"seed", "dev", "held_out", "added", "retired"}
        or not isinstance(seed, str)
        or dev is None
        or held_out is None
        or added is None
        or retired is None
    ):
        return (
            f"{path} needs a seed, a dev list, a held_out list, an added list"
            " and a retired list, only."
        )
    return _SplitFile(seed, Split(dev, held_out), added, retired)


def _added(value: object) -> tuple[tuple[str, tuple[str, ...]], ...] | None:
    # Each entry is a table of a group's name and its tasks, and nothing else.
    if not isinstance(value, list):
        return None
    found: list[tuple[str, tuple[str, ...]]] = []
    for entry in cast(list[object], value):
        if not isinstance(entry, dict):
            return None
        table = cast(dict[str, object], entry)
        group, tasks = table.get("group"), _names(table.get("tasks"))
        keys = set(table)
        if keys != {"group", "tasks"} or not isinstance(group, str) or tasks is None:
            return None
        found.append((group, tasks))
    return tuple(found)


def _names(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, list):
        return None
    names = [v for v in cast(list[object], value) if isinstance(v, str)]
    return tuple(names) if len(names) == len(cast(list[object], value)) else None
