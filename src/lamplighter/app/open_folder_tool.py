"""The `open_folder` tool: asks you to open one folder of this Mac to the file tools.

The tool opens nothing. Your answer on the card does, in the same save as the
answer, so no other way of running this tool can open a folder. After your yes
the tool looks at what you opened, and says so.
"""

import asyncio
import os
import stat
from collections.abc import Mapping

from lamplighter.core.disk_folders import (
    NOT_A_PATH,
    Places,
    folder_of,
    whole_path,
    why_not_opened,
)
from lamplighter.ports import (
    DiskFolder,
    DiskFolderStore,
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

OPEN_FOLDER = "open_folder"
_OUTPUT_CAP = 2_000
_PROBE_KIND = "disk_folder"
_SPEC = ToolSpec(
    OPEN_FOLDER,
    "Ask the person to open one folder of their Mac to you, beside the work"
    " folder. Use it when they name a folder or a file that lies elsewhere, such"
    " as ~/Documents/Taxes. Ask for the smallest folder that does, and for change"
    " only when you'll write there. They may open it only to read. It stays open"
    " in later chats, and read_file, search_files, write_file and edit_file then"
    " take its whole path. A command never reaches it.",
    {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "minLength": 1,
                "maxLength": 1_000,
                "description": "The whole path, from / or from ~/.",
            },
            "access": {"type": "string", "enum": ["read", "change"]},
        },
        "required": ["path", "access"],
        "additionalProperties": False,
    },
)
_MAY: Mapping[str, str] = {
    "read": "You may read what's in it, and change nothing.",
    "change": "You may read and change what's in it.",
}
NOT_OPENED = "The person didn't open it."
NO_FOLDER = "There is no folder at that path."
THROUGH_A_LINK = "That path goes through a link. The folder is at {real}."


class OpenFolderTool:
    """The one tool that asks for a folder. Satisfies ToolProvider."""

    def __init__(self, folders: DiskFolderStore, places: Places) -> None:
        """Read what is open from `folders`, and keep `places` closed."""
        self._folders = folders
        self._places = places

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: more power, so it always asks, and on the Mac."""
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the folder's whole path."""
        del name
        path = str(arguments.get("path"))
        return whole_path(path, self._places.home) or path

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return _refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give what your card shows, or say why nothing is asked.

        A folder that is open as far as the call wants needs no question.
        """
        path = whole_path(str(arguments.get("path")), self._places.home)
        if path is None:
            return _refused(NOT_A_PATH)
        opened = await self._folders.all()
        if isinstance(opened, Failure):
            return opened
        access = str(arguments.get("access"))
        found = folder_of(path, opened)
        if found is not None and found.access in (access, "change"):
            return _said(found)
        refused = why_not_opened(path, self._places) or await asyncio.to_thread(
            _not_there, path
        )
        if refused is not None:
            return _refused(refused)
        return Plan(
            target=self.target(name, arguments),
            probe={"kind": _PROBE_KIND, "path": path},
            undo=None,
            whole={"folder": path, "access": access},
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Say what your answer opened, which may be less than was asked."""
        del name, arguments, confirmed
        opened = await self._folders.all()
        if isinstance(opened, Failure):
            return opened
        found = folder_of(str((plan.probe or {}).get("path")), opened)
        return _refused(NOT_OPENED) if found is None else _said(found)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's folder is open, or None for another probe."""
        if probe.get("kind") != _PROBE_KIND:
            return None
        opened = await self._folders.all()
        if isinstance(opened, Failure):
            return None
        return folder_of(str(probe.get("path")), opened) is not None


def _not_there(path: str) -> str | None:
    # The card names the folder that would be opened, so a path that leads
    # somewhere else through a link is not asked about.
    try:
        found = os.lstat(path)
    except OSError:
        return NO_FOLDER
    real = os.path.realpath(path)
    if real != path:
        return THROUGH_A_LINK.format(real=real)
    return None if stat.S_ISDIR(found.st_mode) else NO_FOLDER


def _said(folder: DiskFolder) -> ToolResult:
    text = f"{folder.path} is open to you. {_MAY[folder.access]}"
    return ToolResult(text=text, is_error=False, effect="none")


def _refused(text: str) -> ToolResult:
    return ToolResult(text=text, is_error=True, effect="none")
