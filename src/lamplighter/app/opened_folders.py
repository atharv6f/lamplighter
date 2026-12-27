"""The file tools and the undo, in the folders of this Mac you opened.

The work folder's own tools keep working as they did. A path that lies outside
it goes to a set of tools built on the one open folder it lies in, so each
folder is reached as the work folder is: from a handle on it, with no link
followed. What is open is read at every call, so a folder you take back is
closed at once.
"""

import contextlib
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass, replace

from lamplighter.core.disk_folders import (
    Places,
    below,
    folder_of,
    spelled_as,
    whole_path,
    why_kept_closed,
    why_not_opened,
)
from lamplighter.ports import (
    ChangeSet,
    DiskFolder,
    DiskFolderStore,
    Effect,
    Entry,
    Failure,
    JsonObject,
    Plan,
    PutBack,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    Undoer,
    entries_match,
)

_READERS = ("read_file", "search_files")
_WRITERS = ("write_file", "edit_file")
_FILE_TOOLS = (*_READERS, *_WRITERS)
NOT_OPEN = (
    "{path} is outside the work folder, and the person hasn't opened a folder it"
    " lies in. Call open_folder to ask for one."
)
ONLY_TO_READ = (
    "The person opened {folder} only to read. Call open_folder with change to ask"
    " for more."
)
GONE = "{folder} could not be opened: {error}."
SEARCHED_IN = (
    "[Each path is below {folder}. Give read_file the whole path. Hidden files and"
    " folders are not searched.]"
)
CLOSED_SINCE = "it changed a folder that is not open to change now"


class FolderGone(OSError):
    """An open folder can't be opened now, or a link stands in its place."""


# Each gives what works in one folder, for the length of a `with`. Entering raises
# FolderGone when the folder can't be opened.
type ToolsOn = Callable[[str], contextlib.AbstractContextManager[ToolProvider]]
type UndoerOn = Callable[[str], contextlib.AbstractContextManager[Undoer]]


@dataclass(frozen=True, slots=True)
class OpenedFolders:
    """What reaching the opened folders takes: which they are, and what stays closed."""

    store: DiskFolderStore
    places: Places


class FileToolsInFolders:
    """The tools given, with the file tools in opened folders too. A ToolProvider."""

    def __init__(
        self, tools: ToolProvider, folders: OpenedFolders, tools_on: ToolsOn
    ) -> None:
        """Send a path outside the work folder to the tools `tools_on` gives."""
        self._tools = tools
        self._folders = folders
        self._tools_on = tools_on

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give every entry, as the tools given list them."""
        return self._tools.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the target, a whole path for a file outside the work folder."""
        arguments = self._from_the_root(name, arguments)
        return self._outside(name, arguments) or self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read, in the folder its path lies in."""
        arguments = self._from_the_root(name, arguments)
        path = self._outside(name, arguments)
        if path is None:
            return await self._tools.call(name, arguments, confirmed)
        folder = await self._reached(name, path)
        if not isinstance(folder, DiskFolder):
            return folder
        try:
            with self._tools_on(folder.path) as tools:
                found = await tools.call(name, _moved(arguments, path, folder))
        except FolderGone as error:
            return _gone(folder, error)
        if name != "search_files" or not isinstance(found, ToolResult):
            return found
        line = SEARCHED_IN.format(folder=folder.path)
        return found if found.is_error else replace(found, text=f"{found.text}\n{line}")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change, in the folder its path lies in."""
        arguments = self._from_the_root(name, arguments)
        path = self._outside(name, arguments)
        if path is None:
            return await self._tools.plan(name, arguments)
        folder = await self._reached(name, path)
        if not isinstance(folder, DiskFolder):
            return folder
        try:
            with self._tools_on(folder.path) as tools:
                planned = await tools.plan(name, _moved(arguments, path, folder))
        except FolderGone as error:
            return _gone(folder, error)
        # The policy and the card name the file whole, not from its own folder.
        return replace(planned, target=path) if isinstance(planned, Plan) else planned

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change, unless you closed the folder since it was planned."""
        arguments = self._from_the_root(name, arguments)
        path = self._outside(name, arguments)
        if path is None:
            return await self._tools.apply(name, arguments, plan, confirmed)
        folder = await self._reached(name, path)
        if not isinstance(folder, DiskFolder):
            return folder
        try:
            with self._tools_on(folder.path) as tools:
                return await tools.apply(name, _moved(arguments, path, folder), plan)
        except FolderGone as error:
            return _gone(folder, error)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's change is there, in whichever open folder it is."""
        opened = await self._folders.store.all()
        root = probe.get("root")
        if isinstance(opened, Failure) or root not in [each.path for each in opened]:
            return await self._tools.check(probe)
        try:
            with self._tools_on(str(root)) as tools:
                return await tools.check(probe)
        except FolderGone:
            return None

    def _from_the_root(self, name: str, arguments: JsonObject) -> JsonObject:
        # A path from ~/ may lead into the work folder, whose own tools would
        # take the ~ for a folder's name.
        path = arguments.get("path")
        if name not in _FILE_TOOLS or not isinstance(path, str) or path[:1] != "~":
            return arguments
        whole = whole_path(path, self._folders.places.home)
        return arguments if whole is None else {**arguments, "path": whole}

    def _outside(self, name: str, arguments: JsonObject) -> str | None:
        # The whole path of a file tool's call that leaves the work folder.
        path = arguments.get("path")
        if name not in _FILE_TOOLS or not isinstance(path, str):
            return None
        whole = whole_path(path, self._folders.places.home)
        if whole is None:
            return None
        target = self._tools.target(name, {**arguments, "path": whole})
        return whole if target.startswith("/") else None

    async def _reached(self, name: str, path: str) -> DiskFolder | ToolResult | Failure:
        opened = await self._folders.store.all()
        if isinstance(opened, Failure):
            return opened
        folder = folder_of(path, opened)
        if folder is None:
            return ToolResult(NOT_OPEN.format(path=path), True, "none")
        # Asked again at each use, since what must stay closed can be put in a
        # folder, or named in the settings, after you opened it.
        closed = why_not_opened(folder.path, self._folders.places)
        closed = closed or why_kept_closed(path, folder)
        if closed is not None:
            return ToolResult(closed, True, "none")
        if name in _WRITERS and folder.access != "change":
            text = ONLY_TO_READ.format(folder=folder.path)
            return ToolResult(text, True, "none")
        return folder


class UndoInFolders:
    """The undoer given, for the opened folders too. Satisfies Undoer.

    A path outside the work folder is given whole, from `/`.
    """

    def __init__(
        self, undoer: Undoer, folders: DiskFolderStore, undoer_on: UndoerOn
    ) -> None:
        """Send what was changed in an open folder to the undoer `undoer_on` gives."""
        self._undoer = undoer
        self._folders = folders
        self._undoer_on = undoer_on

    async def changes(self, effect: Effect) -> ChangeSet | Failure:
        """Give the paths undoing the effect would put back, or why it cannot."""
        root = (effect.undo or {}).get("root")
        given = await self._undoer.changes(effect)
        if isinstance(given, Failure) or not given.reason or not isinstance(root, str):
            return given
        if not effect.action.target.startswith("/"):
            return given
        # The file may lie in a folder opened since, inside the one it was in.
        for path in (root, effect.action.target):
            folder = await self._folder_of(path)
            if isinstance(folder, Failure):
                return folder
            if folder is None:
                return ChangeSet(reason=CLOSED_SINCE)
        try:
            with self._undoer_on(root) as undoer:
                found = await undoer.changes(effect)
        except FolderGone:
            return ChangeSet(reason=CLOSED_SINCE)
        if isinstance(found, Failure):
            return found
        whole = (replace(each, path=f"{root}/{each.path}") for each in found.changes)
        return replace(found, changes=tuple(whole))

    async def now(self) -> dict[str, Entry] | Failure:
        """Give the work folder now. An open folder can be too large to walk."""
        return await self._undoer.now()

    async def entry_of(self, path: str) -> Entry | None:
        """Give the path's entry now, or None when nothing is there."""
        if not path.startswith("/"):
            return await self._undoer.entry_of(path)
        folder = await self._folder_of(path)
        if not isinstance(folder, DiskFolder):
            return Entry("other")
        within = below(path, folder)
        try:
            if not within:
                return Entry("dir", stat.S_IMODE(os.lstat(folder.path).st_mode))
            with self._undoer_on(folder.path) as undoer:
                return await undoer.entry_of(within)
        except FolderGone:
            return Entry("other")

    async def put_back(
        self, path: str, after: Entry | None, before: Entry | None
    ) -> PutBack | Failure:
        """Make the path its `before` side, when its folder is open to change."""
        if not path.startswith("/"):
            return await self._undoer.put_back(path, after, before)
        folder = await self._folder_of(path)
        if isinstance(folder, Failure):
            return folder
        if folder is None:
            return PutBack("failed", CLOSED_SINCE)
        within = below(path, folder)
        if not within:
            # No tool changes the open folder itself, so it is as it was, or you
            # changed it.
            same = entries_match(await self.entry_of(path), before)
            return PutBack("already" if same else "changed_since")
        try:
            with self._undoer_on(folder.path) as undoer:
                return await undoer.put_back(within, after, before)
        except FolderGone as error:
            return PutBack(
                "failed", GONE.format(folder=folder.path, error=error.strerror)
            )

    async def _folder_of(self, path: str) -> DiskFolder | None | Failure:
        opened = await self._folders.all()
        if isinstance(opened, Failure):
            return opened
        # The innermost says what may be done there, as it does for the tools.
        folder = folder_of(path, opened)
        return folder if folder is not None and folder.access == "change" else None


def _moved(arguments: JsonObject, path: str, folder: DiskFolder) -> JsonObject:
    return {**arguments, "path": spelled_as(path, folder)}


def _gone(folder: DiskFolder, error: OSError) -> ToolResult:
    text = GONE.format(folder=folder.path, error=error.strerror or error)
    return ToolResult(text, True, "none")
