"""A command in a chat: it goes ahead with a copy taken first, and asks without one."""

import asyncio
import dataclasses
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.core import Turned, TurnEnd, Waiting, run_turn
from lamplighter.core.link import Outside, fold, new_fold
from lamplighter.core.policy import NO_RULE, NO_UNDO, Rule
from lamplighter.ports import (
    UNDO_ONLY,
    Event,
    Failure,
    JsonObject,
    Plan,
    ToolCallPart,
    ToolResult,
    utc_text,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, typed
from tests.run_history import SESSION, SPEC, inbound
from tests.test_job_asks_nothing import MadeUpTools
from tests.test_tree_copy import RefusesSecrets
from tests.test_tree_copy import command as ran_in
from tests.waiting_clock import JumpingPastThreadsClock

ALLOWED = dataclasses.replace(
    SPEC, rules=(*SPEC.rules, Rule("commands", "allow", tool="shell"))
)


@dataclass
class Folder(MadeUpTools):
    """The made-up tools, with a work folder a copy fits of, or not."""

    fits: bool = True

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        held = arguments.get(UNDO_ONLY) is True
        undo: JsonObject | None = {"kind": "copy_fits"} if held and self.fits else None
        return Plan(name, probe=None, undo=undo)


def in_a_chat(
    tools: Folder, line: str, *answers: str
) -> tuple[Turned, tuple[Event, ...]]:
    clock = JumpingPastThreadsClock()
    call = ToolCallPart("c1", "shell", {"command": line})
    loop = in_memory(ModelByRequest(in_order(asks(call), DONE)), clock, tools)

    async def body() -> tuple[Turned, tuple[Event, ...]]:
        assert not isinstance(await loop.inbox.accept(inbound("m1", "Go.")), Failure)
        ended = await run_turn(SESSION, ALLOWED, loop.deps)
        for answer in answers:
            said = typed("m2", answer, utc_text(clock.now()))
            assert not isinstance(await loop.inbox.accept(said), Failure)
            ended = await run_turn(SESSION, ALLOWED, loop.deps)
        return ended, await loop.events(SESSION)

    return asyncio.run(body())


def test_a_command_goes_ahead_held_to_what_can_be_undone() -> None:
    tools = Folder()
    ended, events = in_a_chat(tools, "sort list.txt > sorted.txt")
    assert isinstance(ended, TurnEnd) and of_type(events, "approval_asked") == []
    assert tools.ran == [
        ("shell", {"command": "sort list.txt > sorted.txt", UNDO_ONLY: True})
    ]
    # Neither the model nor a record is told how it was held.
    assert UNDO_ONLY not in repr(events)


@pytest.mark.parametrize(
    ("line", "fits", "rule"),
    [("rm -r drafts", False, NO_UNDO), ("git commit -am made", True, NO_RULE)],
)
def test_one_with_no_undo_or_for_git_asks_and_your_yes_lets_it_all_through(
    line: str, fits: bool, rule: str
) -> None:
    tools = Folder(fits=fits)
    ended, events = in_a_chat(tools, line)
    assert isinstance(ended, Waiting) and tools.ran == []
    (question,) = of_type(events, "approval_asked")
    assert question.payload["rule_id"] == rule

    tools = Folder(fits=fits)
    ended, _ = in_a_chat(tools, line, "yes")
    assert isinstance(ended, TurnEnd)
    assert tools.ran == [("shell", {"command": line})]


@dataclass
class RanInAFolder(Folder):
    """The made-up tools, whose command gives the results a real folder gave."""

    gave: tuple[ToolResult, ...] = ()

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult:
        self.ran.append((name, arguments))
        return self.gave[len(self.ran) - 1]


@pytest.mark.parametrize(
    ("line", "offered"),
    [
        ("echo one line > made.txt", True),
        # It gave an error, and changed something before it did.
        ("echo one line > made.txt; exit 1", True),
        ("cat kept.txt", False),
        ("rm gone.txt", False),
        # No undo can put these back.
        ("mkfifo pipe", False),
        ("echo made-up > .git/config", False),
        ("echo made-up > secret.txt", False),
    ],
)
def test_the_app_offers_an_undo_of_a_command_that_can_be_put_back(
    tmp_path: Path, line: str, offered: bool
) -> None:
    (tmp_path / "kept.txt").write_bytes(b"Made-up words.\n")
    (tmp_path / "secret.txt").write_bytes(b"made-up-secret\n")
    (tmp_path / ".git").mkdir()
    ran = ran_in(tmp_path, line, RefusesSecrets())
    ended, events = in_a_chat(RanInAFolder(gave=(ran,)), "made-up command")
    assert isinstance(ended, TurnEnd)
    state = new_fold(SESSION, Outside())
    for event in events:
        state = fold(state, event).fold
    assert state.run is not None and state.run.changes == 1
    assert state.run.can_undo is offered
