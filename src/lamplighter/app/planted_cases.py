"""Reads a check's planted cases: runs it should fail and runs it should pass."""

import os
import stat
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters import shown
from lamplighter.ports import (
    Change,
    EffectState,
    Expected,
    JobResult,
    JsonValue,
    ToolReads,
    group_of,
    is_job_id,
    read_saved_json,
)

# A planted case stands for a run, and is known by this in place of a
# session id and a run id.
PLANTED = "planted"
# The tool whose change is a command line, which names its group.
_SHELL = "shell"
_EXPECTED: dict[str, Expected] = {"wrong\n": "wrong", "right\n": "right"}
_KEYS = {"tool", "target", "happened", "is_error"}
_READS_KEYS = {"tool", "worked", "failed"}
# Cases copied in from the work folder wait under this name until your yes.
STAGED_PREFIX = ".from-"


@dataclass(frozen=True, slots=True)
class Case:
    """One planted case: its name, what a right check says, its run, and its folder.

    `work` is the case's work folder, which the check is run on a copy of.
    """

    name: str
    expect: Expected
    result: JobResult
    work: Path


@dataclass(frozen=True, slots=True)
class _Unread:
    """Why a file of a case cannot be read, as a sentence."""

    reason: str


def planted_folder(checks_dir: Path, name: str) -> Path:
    """Give the folder of the planted cases of the check `name`."""
    return checks_dir / f"{name}.planted"


def read_cases(folder: Path) -> tuple[Case, ...] | str:
    """Give the cases of `folder` in name order, or why one cannot be read.

    A folder that is not there has no cases. What an add of cases left
    when it was cut short refuses them all. Any other entry whose name
    starts with a dot is left out. Each other entry must be a folder,
    not a link, named by the rule of a job id, holding the files `expect`
    and `reply.txt`, the folder `work`, the file `changes.json` when the
    run changed anything, and `reads.json` when it read anything.
    """
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return ()
    except OSError as error:
        return f"{folder} could not be read: {error.strerror}."
    cases: list[Case] = []
    # A name that starts with a dot is the system's, such as Finder's
    # .DS_Store, and never a case's, which the rule of a job id keeps out.
    for name in names:
        if name.startswith(STAGED_PREFIX):
            return (
                f"{folder / name} is left from an add of cases that was cut"
                f" short. Look at the cases in {folder}, remove that folder,"
                " and plant again."
            )
        if name.startswith("."):
            continue
        case = _case(folder / name)
        if isinstance(case, str):
            return case
        cases.append(case)
    return tuple(cases)


def _case(path: Path) -> Case | str:
    if not is_job_id(path.name):
        return (
            f"{shown(str(path))} is not named as a case is: 1 to 40 of a-z, 0-9 and -."
        )
    for folder in (path, path / "work"):
        fault = _not_a(folder, stat.S_ISDIR, "folder")
        if fault is not None:
            return fault
    expect = _text(path / "expect")
    if isinstance(expect, _Unread):
        return expect.reason
    expected = _EXPECTED.get(expect)
    if expected is None:
        return f"{path / 'expect'} must hold wrong or right, and a newline."
    reply = _text(path / "reply.txt")
    if isinstance(reply, _Unread):
        return reply.reason
    changes = _changes(path / "changes.json")
    if isinstance(changes, _Unread):
        return changes.reason
    reads = _reads(path / "reads.json")
    if isinstance(reads, _Unread):
        return reads.reason
    result = JobResult(PLANTED, PLANTED, reply, changes, reads, None, 0)
    return Case(path.name, expected, result, path / "work")


def _not_a(path: Path, kind: Callable[[int], bool], noun: str) -> str | None:
    """Say why `path` is not of the kind, which no link is, or None when it is."""
    try:
        mode = os.lstat(path).st_mode
    except OSError as error:
        return f"{path} could not be read: {error.strerror}."
    if kind(mode):
        return None
    return f"{path} must be a {noun}."


def _text(path: Path) -> str | _Unread:
    fault = _not_a(path, stat.S_ISREG, "file")
    if fault is not None:
        return _Unread(fault)
    try:
        # As bytes, so a carriage return reaches the check as a run's would.
        data = path.read_bytes()
    except OSError as error:
        return _Unread(f"{path} could not be read: {error.strerror}.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return _Unread(f"{path} is not UTF-8 text.")


def _changes(path: Path) -> tuple[Change, ...] | _Unread:
    """Read the changes the case's run made: none when there is no file."""
    found = _listed(path, "changes")
    if isinstance(found, _Unread):
        return found
    changes: list[Change] = []
    for place, item in enumerate(found, start=1):
        change = _change(place, item)
        if change is None:
            return _Unread(
                f"Change {place} of {path} must have exactly tool, target,"
                " happened and is_error, command for shell, and arguments if you"
                " like."
            )
        changes.append(change)
    return tuple(changes)


def _reads(path: Path) -> tuple[ToolReads, ...] | _Unread:
    """Read how often the case's run read with each tool: none with no file."""
    found = _listed(path, "reads")
    if isinstance(found, _Unread):
        return found
    reads: list[ToolReads] = []
    for place, item in enumerate(found, start=1):
        each = _tool_reads(item)
        if each is None:
            return _Unread(
                f"Entry {place} of {path} must have exactly tool, worked and"
                " failed, with whole counts from 0."
            )
        reads.append(each)
    return tuple(reads)


def _listed(path: Path, noun: str) -> Sequence[JsonValue] | _Unread:
    """Read the list a file of the case holds: an empty one when there is no file."""
    if not os.path.lexists(path):
        return ()
    text = _text(path)
    if isinstance(text, _Unread):
        return text
    try:
        found = read_saved_json(text)
    except (ValueError, RecursionError):
        # Lists nested deeper than Python's stack are no such list either.
        return _Unread(f"{path} is not JSON.")
    if not isinstance(found, list):
        return _Unread(f"{path} must hold a list of {noun}.")
    return cast(Sequence[JsonValue], found)


def _tool_reads(item: JsonValue) -> ToolReads | None:
    if not isinstance(item, dict) or set(item) != _READS_KEYS:
        return None
    tool, worked, failed = item["tool"], item["worked"], item["failed"]
    # A yes or a no is not a count, though Python takes it as one.
    if type(worked) is not int or type(failed) is not int or min(worked, failed) < 0:
        return None
    return ToolReads(tool, worked, failed) if isinstance(tool, str) else None


def _change(place: int, item: JsonValue) -> Change | None:
    if not isinstance(item, dict):
        return None
    tool, target, command = item.get("tool"), item.get("target"), item.get("command")
    happened, is_error = item.get("happened"), item.get("is_error")
    arguments = item.get("arguments", {})
    keys = _KEYS | {"command"} if tool == _SHELL else _KEYS
    if set(item) - {"arguments"} != keys or not isinstance(arguments, dict):
        return None
    if not isinstance(tool, str) or not isinstance(target, str):
        return None
    # A count of 1 or 0 is not a yes or a no, though Python takes it as one.
    if not (happened is None or type(happened) is bool) or type(is_error) is not bool:
        return None
    if tool == _SHELL and not isinstance(command, str):
        return None
    line = command if isinstance(command, str) else None
    return Change(
        effect_id=place,
        tool=tool,
        target=target,
        group=group_of(target, line),
        state=_state(happened),
        happened=happened,
        is_error=is_error,
        command=line,
        arguments=arguments,
    )


def _state(happened: bool | None) -> EffectState:
    if happened is None:
        return "unknown"
    return "done" if happened else "failed"
