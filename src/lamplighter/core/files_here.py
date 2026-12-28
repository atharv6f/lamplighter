"""The file tools and the commands of a run, with the files a model on this Mac wrote.

What a run kept on this Mac writes is noted. Any other run is told that such a
file isn't there, its searches pass over it, and its commands can't open it. You
let a chat use one by naming it in a message of yours, or by attaching it.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.closed_files import MOST_CLOSED, ClosedPath, in_few, is_named
from lamplighter.ports import (
    CLOSED_PATHS,
    Failure,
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
# The most names you are shown at one step.
_MOST_SHOWN = 20
# The commands' target: every folder they may write in.
_EVERYWHERE = "."
# As the file tools say it of a path where nothing is.
_DENIED = "Operation not permitted"
NO_FILE = "There is no file at {path}."
NAME_TAKEN = "That name is taken. Pick another."
CANT_RUN = "That can't run in this chat now. The person is shown why."


@dataclass(frozen=True, slots=True)
class FilesReader:
    """The run that asks: its session, whether it is kept here, and your words to it.

    `typed` are the texts of your messages and the names of the files you
    attached.
    """

    session_id: str
    kept: bool
    typed: tuple[str, ...]


class WithFilesHere:
    """A provider's tools, minding the files kept on this Mac. A ToolProvider."""

    def __init__(
        self, tools: ToolProvider, files: FilesKeptHere, reader: FilesReader
    ) -> None:
        """Note in `files` what the reader writes, or close to it what is there."""
        self._tools = tools
        self._files = files
        self._reader = reader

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
        if name in _COMMANDS:
            return await self._command(name, arguments, confirmed, None)
        target = self._tools.target(name, arguments)
        closed = await self._closed(target)
        if isinstance(closed, Failure):
            return closed
        if not closed:
            return await self._tools.call(name, arguments, confirmed)
        # A file is read by its own path, and a search may start at one.
        if name == _READ or target in [each.name for each in closed]:
            return _refused(NO_FILE.format(path=arguments.get("path")), closed)
        if len(closed) > MOST_CLOSED:
            return _refused(CANT_RUN, closed)
        found = await self._tools.call(name, _with_closed(arguments, closed))
        return _showing(found, closed)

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
            done = await self._command(name, arguments, confirmed, plan)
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
        failed = await self._files.keep(target, self._reader.session_id)
        if failed is not None:
            return failed
        done = await self._tools.apply(name, arguments, plan, confirmed)
        if isinstance(done, ToolResult) and done.effect == "none" and not before:
            await self._files.drop(target)
        else:
            # The file has its number on the disk only now.
            await self._files.keep(target, self._reader.session_id)
        return done

    async def _command_noted(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None
    ) -> ToolResult | ServerQuestion | Failure:
        number = await self._files.begin(self._reader.session_id)
        if isinstance(number, Failure):
            return number
        try:
            return await self._tools.apply(name, arguments, plan, confirmed)
        finally:
            # A cancel must not leave the note, and a note that could not be
            # ended goes on closing what the command changed.
            await asyncio.shield(self._files.settle(number))

    async def _command(
        self, name: str, arguments: JsonObject, confirmed: str | None, plan: Plan | None
    ) -> ToolResult | ServerQuestion | Failure:
        closed = await self._closed(_EVERYWHERE)
        if isinstance(closed, Failure):
            return closed
        if len(closed) > MOST_CLOSED:
            return _refused(CANT_RUN, closed)
        given = _with_closed(arguments, closed)
        if plan is None:
            ran = await self._tools.call(name, given, confirmed)
        else:
            ran = await self._tools.apply(name, given, plan, confirmed)
        if not isinstance(ran, ToolResult):
            return ran
        return _showing(ran, _met(closed, str(arguments.get("command")), ran.text))

    async def _write_refused(
        self, name: str, arguments: JsonObject
    ) -> ToolResult | Failure | None:
        if self._reader.kept or name not in _WRITERS:
            return None
        closed = await self._closed(self._tools.target(name, arguments))
        if isinstance(closed, Failure):
            return closed
        if not closed:
            return None
        missing = NO_FILE.format(path=arguments.get("path"))
        return _refused(NAME_TAKEN if name == "write_file" else missing, closed)

    async def _closed(self, target: str) -> tuple[ClosedPath, ...] | Failure:
        found = await self._files.at(target)
        if isinstance(found, Failure):
            return found
        reader = self._reader
        # What a chat wrote before you sent it out goes on with it.
        closed = [
            file
            for file in found
            if file.session_id != reader.session_id
            and not is_named(file.path, reader.typed)
        ]
        return in_few(closed)


def _own(name: str, arguments: JsonObject) -> JsonObject:
    # A list the model wrote itself is never kept.
    if name not in (_READ, _SEARCH, *_WRITERS, *_COMMANDS):
        return arguments
    return {key: value for key, value in arguments.items() if key != CLOSED_PATHS}


def _with_closed(arguments: JsonObject, closed: Sequence[ClosedPath]) -> JsonObject:
    if not closed:
        return arguments
    return {**arguments, CLOSED_PATHS: [each.path for each in closed]}


def _met(closed: Sequence[ClosedPath], line: str, said: str) -> list[ClosedPath]:
    """Give the closed paths a command met, as far as its words tell.

    Every command is closed to all of them, and most have nothing to do with one.
    """
    words = f"{line}\n{said}"
    met = [each for each in closed if _last_name(each) in words]
    if not met and _DENIED in said:
        return list(closed)
    git = "git" in line.split()
    return [each for each in closed if each in met or (git and _is_git(each))]


def _last_name(each: ClosedPath) -> str:
    return each.path.rpartition("/")[2]


def _is_git(each: ClosedPath) -> bool:
    return _last_name(each) == ".git"


def _refused(text: str, closed: Sequence[ClosedPath]) -> ToolResult:
    return ToolResult(text, True, "none", left_out=_left_out(closed))


def _showing[T](result: T, closed: Sequence[ClosedPath]) -> T:
    if not isinstance(result, ToolResult):
        return result
    return replace(result, left_out=_left_out(closed))


def _left_out(closed: Sequence[ClosedPath]) -> tuple[LeftOut, ...]:
    return tuple(LeftOut("file", each.path, each.name) for each in closed[:_MOST_SHOWN])
