"""The search_files tool: lines that match a pattern, or files whose names do.

It runs the system's grep or find through the Executor, under `read_only`.
Each value is one item of the argument list, so no shell reads the pattern.
A command's two streams come as one, so a message from grep or find can
land among its records. A record from grep is told by its zero byte, and
a path from find by the `./` in front, so a message is left out. In the
rare case that one lands inside a record, or a file name holds a line
break, that one record is garbled.
"""

import asyncio
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters.builtin_tools.settings import (
    ToolSettings,
    closed_paths,
    command_env,
)
from lamplighter.adapters.builtin_tools.work_paths import Refused, path_parts
from lamplighter.ports import (
    Command,
    ExecResult,
    Executor,
    Failure,
    JsonObject,
    ToolResult,
    ToolSpec,
)

SEARCH_SECONDS = 30
CAPTURE_BYTES = 8_388_608
MOST_MATCH_CHARS = 500
MOST_AROUND = 10
# What a message of theirs starts with.
_SAID_BY = (b"grep: ", b"find: ")
_NUMBERED = re.compile(rb"(\d+)([:-])")
# What a Mac hides: every name that starts with a dot, but `.` and `..`. The slash
# is there because grep also holds a pattern against `./a`, where a search starts.
HIDDEN_NAMES = (".[!./]*", "..?*")
# Folders a tool made, whose thousands of files hide the ones you wrote.
_SKIPPED = (".git", "node_modules", ".venv", "__pycache__")

SPEC = ToolSpec(
    name="search_files",
    description=(
        "Search the work folder: the lines that match pattern, with file and line"
        " number, or the files whose name does. Skips binary files, and .git,"
        " node_modules, .venv and __pycache__ unless path names one."
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "pattern": {
                "type": "string",
                "minLength": 1,
                "maxLength": 1_000,
                "description": (
                    "An extended regular expression, or for names a shell pattern such"
                    " as *.md."
                ),
            },
            "target": {
                "type": "string",
                "enum": ["content", "names"],
                "description": "content when left out.",
            },
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4_096,
                "description": "Only in this file or folder.",
            },
            "glob": {
                "type": "string",
                "minLength": 1,
                "maxLength": 1_000,
                "description": "Only in files such as *.py.",
            },
            "around": {
                "type": "integer",
                "minimum": 0,
                "maximum": MOST_AROUND,
                "description": "Lines to give before and after each match.",
            },
        },
        "required": ["pattern"],
        "additionalProperties": False,
    },
)

_TIMED_OUT = (
    f"The search took longer than {SEARCH_SECONDS} seconds and was stopped."
    " Narrow the path or the pattern."
)
_STOPPED = (
    f"[The search output passed {CAPTURE_BYTES} bytes and was stopped. Narrow"
    " the path or the pattern.]"
)
_UNREADABLE = "[Some files could not be read.]"


async def search_files(
    settings: ToolSettings,
    executor: Executor,
    arguments: JsonObject,
    left_out: tuple[str, ...] = (),
) -> ToolResult | Failure:
    """Run the search, and give what it found.

    No file or folder whose name fits a shell pattern of `left_out` is searched.

    A search that is cancelled gives no value: the Executor kills the
    command first, and then the cancel goes on.
    """
    argv = _argv(settings, arguments, left_out)
    if isinstance(argv, ToolResult):
        return argv
    closed = closed_paths(arguments)
    skipped = await asyncio.to_thread(_skipped_here, settings, arguments)
    command = Command(
        argv=argv,
        cwd=settings.work_dir,
        env=command_env(settings),
        profile="read_only",
        wall_ms=SEARCH_SECONDS * 1000,
        capture_bytes=CAPTURE_BYTES,
        closed=closed,
    )
    ran = await executor.run(command)
    if isinstance(ran, Failure):
        return ran
    if ran.cancelled:
        raise asyncio.CancelledError
    if ran.timed_out:
        return ToolResult(_TIMED_OUT, True, "none")
    names = arguments.get("target", "content") == "names"
    if closed:
        within = [os.path.relpath(path, settings.work_dir) for path in closed]
        ran = _without(ran, within, nothing_found=0 if names else 1)
    if names:
        given = _names(ran)
    else:
        given = _content(ran, grouped=arguments.get("around", 0) != 0)
    if not skipped or given.is_error:
        return given
    # Without it, "No matches" reads as "nowhere in this folder".
    line = f"[Not searched: {', '.join(skipped)}.]"
    return replace(given, text=f"{given.text}\n{line}")


def _without(ran: ExecResult, closed: Sequence[str], nothing_found: int) -> ExecResult:
    # The names of closed files are in their folder's list, and the search says
    # of each that it could not read it. The model is told neither, nor that
    # anything went wrong once nothing else did.
    paths = {path.encode() for path in closed}
    lines = ran.output.splitlines(keepends=True)
    kept = [line for line in lines if not _is_about(line, paths)]
    if len(kept) == len(lines):
        return ran
    output = b"".join(kept)
    code = ran.exit_code
    if not any(line.startswith(_SAID_BY) for line in kept):
        code = 0 if output else nothing_found
    return replace(ran, output=output, exit_code=code)


def _is_about(line: bytes, paths: set[bytes]) -> bool:
    said = next((start for start in _SAID_BY if line.startswith(start)), None)
    if said is None:
        path = line.rstrip(b"\n").partition(b"\0")[0]
    else:
        path = line.removeprefix(said).rpartition(b": ")[0]
    parts = path.removeprefix(b"./").split(b"/")
    return any(b"/".join(parts[:end]) in paths for end in range(1, len(parts) + 1))


def _skipped_here(settings: ToolSettings, arguments: JsonObject) -> list[str]:
    # Only right where the search starts, which is where a project keeps
    # these folders: a look at every depth would be a second search. .git is
    # in nearly every project and holds no file of yours, so it is not named.
    path = arguments.get("path", ".")
    parts = path_parts(str(path), settings.work_dir)
    if isinstance(parts, Refused):
        return []
    start = Path(settings.work_dir, *parts)
    return [
        name for name in _left_out(parts) if name != ".git" and (start / name).is_dir()
    ]


def _left_out(parts: Sequence[str]) -> list[str]:
    return [name for name in _SKIPPED if name not in parts]


def _argv(
    settings: ToolSettings, arguments: JsonObject, left_out: tuple[str, ...]
) -> tuple[str, ...] | ToolResult:
    pattern, target = arguments.get("pattern"), arguments.get("target", "content")
    path, glob = arguments.get("path", "."), arguments.get("glob")
    around = arguments.get("around", 0)
    if not (
        isinstance(pattern, str)
        and pattern
        and target in ("content", "names")
        and isinstance(path, str)
        and (glob is None or isinstance(glob, str))
    ):
        return _error("search_files needs a pattern, and text for path and glob.")
    if type(around) is not int or not 0 <= around <= MOST_AROUND:
        return _error(f"around is a whole number from 0 to {MOST_AROUND}.")
    if target == "names" and (glob is not None or around):
        return _error(
            "glob and around are for the target content only. Put the name pattern"
            " in pattern."
        )
    parts = path_parts(path, settings.work_dir)
    if isinstance(parts, Refused):
        return _error(parts.text)
    where = "/".join((".", *parts))
    skipped = [*_left_out(parts), *left_out]
    if target == "names":
        return _find(where, skipped, pattern)
    include = () if glob is None else (f"--include={glob}",)
    lines = () if around == 0 else (f"-C{around}",)
    return (
        "/usr/bin/grep", "-rnHIE", "--null", *lines,
        *(f"--exclude-dir={name}" for name in skipped), *include,
        # After --include, since the last of the two that fits a file counts.
        *(f"--exclude={name}" for name in left_out),
        "-e", pattern, "--", where,
    )  # fmt: skip


def _find(where: str, skipped: list[str], pattern: str) -> tuple[str, ...]:
    pruned = [part for name in skipped for part in ("-name", name, "-prune", "-o")]
    return (
        "/usr/bin/find", where, *pruned, "-type", "f", "-name", pattern, "-print",
    )  # fmt: skip


@dataclass(frozen=True, order=True, slots=True)
class _Line:
    path: str
    number: int
    text: str
    matched: bool


def _content(ran: ExecResult, grouped: bool) -> ToolResult:
    found, messages = _records(ran.output, whole_only=ran.overflowed)
    if not found:
        if ran.exit_code == 1 and not ran.output:
            return ToolResult("No matches.", False, "none")
        if ran.exit_code != 0 or ran.signal is not None:
            return _failed(messages)
    found.sort()
    matches = [line for line in found if line.matched]
    files = len({line.path for line in matches})
    lines = [f"{len(matches)} matching lines in {files} files."]
    before: _Line | None = None
    for line in found:
        if grouped and not _follows(line, before):
            lines.append("")
        mark = ":" if line.matched else "-"
        text = line.text[:MOST_MATCH_CHARS]
        lines.append(f"{line.path}{mark}{line.number}{mark} {text}")
        before = line
    return _with_last_line(lines, ran)


def _follows(line: _Line, before: _Line | None) -> bool:
    return before is not None and (line.path, line.number) == (
        before.path,
        before.number + 1,
    )


def _names(ran: ExecResult) -> ToolResult:
    text = ran.output.decode("utf-8", errors="replace")
    pieces = text.split("\n")
    if ran.overflowed:
        # The last piece may be half a path.
        pieces = pieces[:-1]
    paths = sorted(
        piece.removeprefix("./") for piece in pieces if piece.startswith("./")
    )
    messages = [piece for piece in pieces if piece and not piece.startswith("./")]
    if not paths:
        if ran.exit_code == 0 and not ran.output:
            return ToolResult("No files match.", False, "none")
        if ran.exit_code != 0 or ran.signal is not None:
            return _failed(messages)
    return _with_last_line([f"{len(paths)} files.", *paths], ran)


def _records(output: bytes, whole_only: bool) -> tuple[list[_Line], list[str]]:
    # A record is a path, a zero byte, a line number, a colon, the line and a
    # line break. A line that only stands near a match has a dash for the
    # colon. The zero byte tells a file named a:b.txt from its number. A line
    # with no zero byte in it is a message, or the "--" between two groups.
    # `whole_only` drops a record that the capture limit cut.
    found: list[_Line] = []
    messages: list[str] = []
    at = 0
    while at < len(output):
        zero, newline = output.find(b"\0", at), output.find(b"\n", at)
        if newline != -1 and (zero == -1 or newline < zero):
            messages.append(_text(output[at:newline]))
            at = newline + 1
            continue
        end = len(output) if newline == -1 else newline
        if (newline == -1 and whole_only) or zero == -1:
            break
        read = _NUMBERED.match(output, zero + 1, end)
        if read is not None:
            path = _text(output[at:zero]).removeprefix("./")
            text = _text(output[read.end() : end])
            found.append(_Line(path, int(read[1]), text, read[2] == b":"))
        at = end + 1
    return found, messages


def _with_last_line(lines: list[str], ran: ExecResult) -> ToolResult:
    if ran.overflowed:
        lines.append(_STOPPED)
    elif ran.exit_code != 0:
        lines.append(_UNREADABLE)
    return ToolResult("\n".join(lines), False, "none")


def _failed(messages: list[str]) -> ToolResult:
    said = " ".join(message.strip() for message in messages if message.strip())
    return _error(f"The search failed: {said[:MOST_MATCH_CHARS]}")


def _text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


def _error(text: str) -> ToolResult:
    return ToolResult(text, True, "none")
