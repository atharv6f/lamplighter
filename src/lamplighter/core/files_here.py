"""The file tools and the commands of a run, with the files a model on this Mac wrote.

What a run kept on this Mac writes is noted. Any other run is told that such a
file isn't there, its searches pass over it, and its commands can't open it. You
let a chat use one by naming it in a message of yours, or by attaching it.
"""

import asyncio
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath

from lamplighter.core.closed_files import MOST_CLOSED, ClosedPath, NamedFiles, in_few
from lamplighter.ports import (
    CLOSED_PATHS,
    Failure,
    FileKeptHere,
    FilesKeptHere,
    JsonObject,
    LeftOut,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

_WRITERS = ("write_file", "edit_file")
_COMMANDS = ("shell", "read_only_shell")
_SEARCH = "search_files"
_READ = "read_file"
# The most names you are shown at one step. The app says "or more" from there on.
_MOST_SHOWN = 100
# The commands' target: every folder they may write in.
_EVERYWHERE = "."
# What a program says of a path the wall closes.
_DENIED = "Operation not permitted"
# What stands around a path in a command or its output.
_AROUND_A_NAME = re.compile(r"[\s/\"'`:;,()<>|&=\0]+")
# How often a read starts again, as another run kept a file while it ran.
_MOST_STARTS = 3
# As the file tools say it of a path where nothing is.
NO_FILE = "There is no file at {path}."
NAME_TAKEN = "That name is taken. Pick another."
CANT_RUN = "That can't run in this chat now. The person is shown why."


@dataclass(frozen=True, slots=True)
class FilesReader:
    """The run that asks: who writes, whether it is kept here, and your words to it.

    `writer` is its chat, or its job: what one run of a job wrote is the next
    one's too. `typed` are the texts of your messages and the names of the files
    you attached.
    """

    writer: str
    kept: bool
    typed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Closed:
    # The paths one read or command is closed to, and those of them you are
    # told of whatever it finds. A command tells only of what it met.
    paths: tuple[ClosedPath, ...] = ()
    told: tuple[ClosedPath, ...] = ()


class WithFilesHere:
    """A provider's tools, minding the files kept on this Mac. A ToolProvider."""

    def __init__(
        self, tools: ToolProvider, files: FilesKeptHere, reader: FilesReader
    ) -> None:
        """Note in `files` what the reader writes, or close to it what is there."""
        self._tools = tools
        self._files = files
        self._reader = reader
        self._named = NamedFiles(reader.typed)

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries."""
        return self._tools.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the provider's target."""
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read, but for what is closed to the reader."""
        arguments = _own(name, arguments)
        if self._reader.kept or name not in (_READ, _SEARCH, *_COMMANDS):
            return await self._tools.call(name, arguments, confirmed)
        closed = await self._closed_for(name, arguments)
        for _ in range(_MOST_STARTS):
            if not isinstance(closed, _Closed):
                return closed
            given = _with_closed(arguments, closed.paths)
            read = await self._tools.call(name, given, confirmed)
            # Only changes take turns, so a run kept here may have written a file
            # meanwhile, which this read then opened.
            after = await self._closed_for(name, arguments)
            if isinstance(after, _Closed) and _covers(closed.paths, after.paths):
                return _showing(read, name, arguments, closed)
            closed = after
        return _refused(CANT_RUN, closed.paths if isinstance(closed, _Closed) else ())

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change, unless its file is closed to the reader."""
        arguments = _own(name, arguments)
        refused = await self._write_refused(name, arguments)
        return refused or await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change, and note what a kept run wrote."""
        arguments = _own(name, arguments)
        if name not in (*_WRITERS, *_COMMANDS):
            return await self._tools.apply(name, arguments, plan, confirmed)
        if self._reader.kept:
            noted = self._command_noted if name in _COMMANDS else self._write_noted
            return await noted(name, arguments, plan, confirmed)
        # Asked again: you may have answered the question about it hours later.
        refused = await self._write_refused(name, arguments)
        if refused is not None:
            return refused
        # A file of its own at the name of one that is gone is not kept here.
        gone = await self._files.gone()
        if isinstance(gone, Failure):
            return gone
        if name in _COMMANDS:
            done = await self._command(name, arguments, plan, confirmed)
        else:
            done = await self._tools.apply(name, arguments, plan, confirmed)
        await asyncio.shield(self._files.let_go(gone))
        return done

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)

    async def _write_noted(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None
    ) -> ToolResult | ServerQuestion | Failure:
        target = self._tools.target(name, arguments)
        before = await self._files.at(target)
        if isinstance(before, Failure):
            return before
        # Before the write, so a kill in between leaves no file unmarked.
        failed = await self._files.keep(target, self._reader.writer)
        if failed is not None:
            return failed
        done = await self._tools.apply(name, arguments, plan, confirmed)
        if isinstance(done, ToolResult) and done.effect == "none" and not before:
            await self._files.drop(target)
        else:
            # The file has its number on the disk only now, by which it is known
            # once it is moved. Should this fail, the next look gives it one.
            await self._files.keep(target, self._reader.writer)
        return done

    async def _command_noted(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None
    ) -> ToolResult | ServerQuestion | Failure:
        number = await self._files.begin(self._reader.writer)
        if isinstance(number, Failure):
            return number
        try:
            return await self._tools.apply(name, arguments, plan, confirmed)
        finally:
            # A cancel must not leave the note, and a note that could not be
            # ended goes on closing what the command changed.
            await asyncio.shield(self._files.settle(number))

    async def _command(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None
    ) -> ToolResult | ServerQuestion | Failure:
        # It has the folder's turn, so no run kept here writes a file meanwhile.
        closed = await self._closed_for(name, arguments)
        if not isinstance(closed, _Closed):
            return closed
        given = _with_closed(arguments, closed.paths)
        done = await self._tools.apply(name, given, plan, confirmed)
        return _showing(done, name, arguments, closed)

    async def _write_refused(
        self, name: str, arguments: JsonObject
    ) -> ToolResult | Failure | None:
        if self._reader.kept or name not in _WRITERS:
            return None
        files = await self._files_closed(self._tools.target(name, arguments))
        if isinstance(files, Failure):
            return files
        itself = in_few([file for file in files if file.is_target])
        if not itself:
            return None
        missing = NO_FILE.format(path=arguments.get("path"))
        return _refused(NAME_TAKEN if name == "write_file" else missing, itself)

    async def _closed_for(
        self, name: str, arguments: JsonObject
    ) -> _Closed | ToolResult | Failure:
        """Give what a read or a command is closed to, or its answer without a run."""
        is_command = name in _COMMANDS
        target = _EVERYWHERE if is_command else self._tools.target(name, arguments)
        under = await self._files_closed(target)
        if isinstance(under, Failure):
            return under
        itself = in_few([file for file in under if file.is_target])
        if itself and not is_command:
            return _refused(NO_FILE.format(path=arguments.get("path")), itself)
        if name == _READ:
            return _Closed()
        # All of them, wherever it starts: a link may lead it out of there.
        everywhere = target == _EVERYWHERE
        every = under if everywhere else await self._files_closed(_EVERYWHERE)
        if isinstance(every, Failure):
            return every
        paths = in_few(tuple({file.path: file for file in (*every, *under)}.values()))
        if len(paths) > MOST_CLOSED:
            return _refused(CANT_RUN, paths)
        # A search of the work folder never comes to the scratch folder.
        told = [file for file in under if not everywhere or file.path != file.name]
        return _Closed(paths, () if is_command else in_few(told))

    async def _files_closed(self, target: str) -> list[FileKeptHere] | Failure:
        found = await self._files.at(target)
        if isinstance(found, Failure):
            return found
        # Looking for thousands of names takes a while, and others wait here.
        return await asyncio.to_thread(self._not_its_own, found)

    def _not_its_own(self, files: Sequence[FileKeptHere]) -> list[FileKeptHere]:
        # What a chat wrote before you sent it out goes on with it.
        return [
            file
            for file in files
            if file.writer != self._reader.writer and file not in self._named
        ]


def _own(name: str, arguments: JsonObject) -> JsonObject:
    # A list the model wrote itself is never kept.
    if name not in (_READ, _SEARCH, *_WRITERS, *_COMMANDS):
        return arguments
    return {key: value for key, value in arguments.items() if key != CLOSED_PATHS}


def _with_closed(arguments: JsonObject, closed: Sequence[ClosedPath]) -> JsonObject:
    if not closed:
        return arguments
    return {**arguments, CLOSED_PATHS: [each.path for each in closed]}


def _covers(before: Iterable[ClosedPath], after: Iterable[ClosedPath]) -> bool:
    """Say whether all that is closed now was closed before."""
    paths = {each.path for each in before}
    return all(
        any(
            str(path) in paths
            for path in (each.path, *PurePosixPath(each.path).parents)
        )
        for each in after
    )


def _met(closed: Sequence[ClosedPath], line: str, said: str) -> list[ClosedPath]:
    """Give the closed paths a command met, as far as its words tell.

    Every command is closed to all of them, and most have nothing to do with one.
    """
    text = f"{line}\n{said}"
    words = set(_AROUND_A_NAME.split(text))
    met = [each for each in closed if _is_in(text, words, _last_name(each))]
    if not met and _DENIED in said:
        return list(closed)
    git = "git" in line.split()
    return [each for each in closed if each in met or (git and _is_git(each))]


def _is_in(text: str, words: set[str], name: str) -> bool:
    # A name with a space in it is no single word.
    return name in (text if _AROUND_A_NAME.search(name) else words)


def _last_name(each: ClosedPath) -> str:
    return each.path.rpartition("/")[2]


def _is_git(each: ClosedPath) -> bool:
    return _last_name(each) == ".git"


def _refused(text: str, closed: Sequence[ClosedPath]) -> ToolResult:
    return ToolResult(text, True, "none", left_out=_left_out(closed))


def _showing[T](result: T, name: str, arguments: JsonObject, closed: _Closed) -> T:
    if not isinstance(result, ToolResult):
        return result
    told: Sequence[ClosedPath] = closed.told
    if name in _COMMANDS:
        told = _met(closed.paths, str(arguments.get("command")), result.text)
    return replace(result, left_out=_left_out(told))


def _left_out(closed: Sequence[ClosedPath]) -> tuple[LeftOut, ...]:
    return tuple(LeftOut("file", each.path, each.name) for each in closed[:_MOST_SHOWN])
