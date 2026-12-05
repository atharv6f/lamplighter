"""The replay's made-up world, kept in a journal so it outlives a kill.

Each change the world takes is written to `world.jsonl` in the folder,
as one line by one unbuffered `os.write`, before the tool returns: the
tool and its arguments, and the whole world after it. A new process
reads the last line back, so the world it works on holds what the killed
process changed. Only `note`, `put`, `post` and `launch` are offered, so
nothing is booked. The world's note of each tool as it starts is not
kept: the replay's rule is read from the changes alone.
"""

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lamplighter.adapters import MadeUpWorld, WorldTools
from lamplighter.ports import Clock, Failure, JsonObject, Plan, ToolEntry, ToolResult

JOURNAL = "world.jsonl"
OFFERED = ("launch", "note", "post", "put")


@dataclass(frozen=True, slots=True)
class Change:
    """One line of the journal: a change, and the whole world after it."""

    tool: str
    arguments: str
    texts: dict[str, str]
    launched: list[str]
    posted: list[tuple[str, str]]


def read_world(folder: Path) -> MadeUpWorld:
    """Give the world the journal in `folder` ends with, or a new one."""
    world = MadeUpWorld()
    for change in journal_lines(folder):
        world.texts = dict(change.texts)
        world.launched = list(change.launched)
        world.posted = list(change.posted)
        world.changed.append((change.tool, change.arguments))
    return world


def journal_lines(folder: Path) -> list[Change]:
    """Give each change written to the journal in `folder`, in order."""
    path = folder / JOURNAL
    if not path.exists():
        return []
    return [_change(json.loads(line)) for line in path.read_text().splitlines()]


def _change(line: Any) -> Change:
    return Change(
        str(line["tool"]),
        str(line["arguments"]),
        {str(name): str(text) for name, text in line["texts"].items()},
        [str(what) for what in line["launched"]],
        [(str(to), str(text)) for to, text in line["posted"]],
    )


class JournaledTools:
    """The made-up world's tools, with each change written down. Satisfies ToolProvider.

    `changed` is called once each change is in the journal, before the
    tool returns: a kill planted there lands after the change and before
    the ledger hears of it.
    """

    def __init__(self, folder: Path, clock: Clock, changed: Callable[[], None]) -> None:
        """Work on the world the journal in `folder` holds."""
        self._world = read_world(folder)
        self._tools = WorldTools(self._world, clock)
        self._journal = folder / JOURNAL
        self._changed = changed

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the four tools the replay offers."""
        return tuple(e for e in self._tools.list_tools() if e.spec.name in OFFERED)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give what a change changes, as the world's tools say."""
        return self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run a read."""
        return await self._tools.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Say what a change would touch."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Make the change, write it down, then return."""
        before = len(self._world.changed)
        result = await self._tools.apply(name, arguments, plan, confirmed)
        # An apply makes one change at most, and none when the world moved on.
        if len(self._world.changed) > before:
            self._write(*self._world.changed[-1])
            self._changed()
        return result

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether a change is in the world."""
        return await self._tools.check(probe)

    def _write(self, tool: str, arguments: str) -> None:
        world = self._world
        line = {
            "tool": tool,
            "arguments": arguments,
            "texts": world.texts,
            "launched": world.launched,
            "posted": world.posted,
        }
        # One write of one whole line, unbuffered, so a kill leaves every
        # change it wrote and no part of one.
        descriptor = os.open(
            self._journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
        )
        try:
            os.write(descriptor, (json.dumps(line) + "\n").encode())
        finally:
            os.close(descriptor)
