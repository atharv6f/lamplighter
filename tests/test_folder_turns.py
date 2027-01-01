"""Changes in the work folder take turns, so a job and a chat never write at once."""

import asyncio
import dataclasses
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from lamplighter.adapters import MadeUpWorld, ScriptedReply, WorldTools
from lamplighter.adapters.builtin_tools import builtin_entries
from lamplighter.core import Turned, TurnEnd, run_turn
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION
from lamplighter.core.folder_turns import FolderTurns
from lamplighter.core.right_of_way import GivesWay, GoesFirst, RightOfWay
from lamplighter.core.run_deps import Deps
from lamplighter.ports import (
    Failure,
    JsonObject,
    ModelEvent,
    ModelRequest,
    NewEvent,
    side_log_id,
    utc_text,
)
from tests.builtin_kit import settings_for
from tests.loop_kit import Loop, in_memory, stop_now
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.run_history import SPEC, inbound
from tests.test_effect_step import DONE, Hooked, asks, put
from tests.test_pause_all_work import never
from tests.waiting_clock import JumpingClock, settle

CHAT, JOB = "sess-chat", "sess-job"
# How long each change takes on the clock.
SLOW_S = 10.0


@dataclass
class Folder:
    """Two sessions on one made-up folder, each of whose changes is noted."""

    loop: Loop
    tools: Hooked
    noted: list[tuple[str, float]] = field(default_factory=lambda: [])
    # Whether you have all work but the chats paused.
    paused: bool = False

    def __post_init__(self) -> None:
        self.way = RightOfWay(lambda: None, lambda: self.paused)

    def deps(self, turns: FolderTurns | None) -> Deps:
        return replace(self.loop.deps, folder_turns=turns)

    async def changes(self, turns: FolderTurns | None) -> list[Turned]:
        """Run one turn of each session at once, each of which makes one change."""
        for session_id in (CHAT, JOB):
            text = f"Change {session_id}."
            asked = inbound(f"m-{session_id}", text, session=session_id)
            await self.loop.inbox.accept(asked)
        deps = self.deps(turns)
        return list(
            await asyncio.gather(run_turn(CHAT, SPEC, deps), run_turn(JOB, SPEC, deps))
        )


def changes_its_own(request: ModelRequest) -> ScriptedReply:
    """Change the one thing the session's message names, then finish."""
    if assistant_turns(request):
        return DONE
    return asks(put(JOB if JOB in str(request.messages) else CHAT, "new"))


def folder(in_work_folder: bool = True) -> Folder:
    clock = JumpingClock()
    tools = Hooked(WorldTools(MadeUpWorld(), clock))
    tools.entries = tuple(
        dataclasses.replace(entry, in_work_folder=in_work_folder)
        for entry in tools.inner.list_tools()
    )
    model = ModelByRequest(changes_its_own)
    made = Folder(in_memory(model, clock, tools), tools)

    async def planned() -> None:
        made.noted.append(("plan", clock.monotonic()))

    async def applied() -> None:
        await clock.sleep(SLOW_S)
        made.noted.append(("done", clock.monotonic()))

    tools.on_plan, tools.on_apply = planned, applied
    return made


def test_a_change_is_planned_only_once_the_one_before_it_is_done() -> None:
    made = folder()
    ended = asyncio.run(made.changes(FolderTurns()))
    assert all(isinstance(end, TurnEnd) for end in ended)
    assert made.noted == [
        ("plan", 0.0),
        ("done", SLOW_S),
        ("plan", SLOW_S),
        ("done", 2 * SLOW_S),
    ]


def test_a_change_that_is_not_in_the_folder_waits_for_none() -> None:
    made = folder(in_work_folder=False)
    asyncio.run(made.changes(FolderTurns()))
    assert [kind for kind, _ in made.noted] == ["plan", "plan", "done", "done"]


def test_a_run_whose_folder_is_its_own_waits_for_none() -> None:
    made = folder()
    asyncio.run(made.changes(None))
    assert [kind for kind, _ in made.noted] == ["plan", "plan", "done", "done"]


def test_a_stop_ends_a_run_whose_change_waits_with_nothing_begun() -> None:
    made = folder()
    clock = made.loop.clock

    async def scenario() -> list[Turned]:
        async def stop_the_second() -> None:
            await clock.sleep(SLOW_S / 2)
            await stop_now(made.loop, "s1", JOB)

        stopping = asyncio.ensure_future(stop_the_second())
        ended = await made.changes(FolderTurns())
        await stopping
        return ended

    chat, job = asyncio.run(scenario())
    assert isinstance(chat, TurnEnd) and chat.reason == "done"
    assert isinstance(job, TurnEnd) and job.reason == "cancelled"
    # The one that waited was never planned, and has no row of a change.
    assert [kind for kind, _ in made.noted] == ["plan", "done"]
    assert asyncio.run(made.loop.ledger.effects_of(JOB)) == ()


def test_a_change_that_fails_gives_its_turn_back() -> None:
    made = folder()
    turns = FolderTurns()

    async def broken() -> None:
        raise ValueError("made-up bug")

    made.tools.on_apply = broken

    async def scenario() -> bool:
        await made.loop.inbox.accept(inbound("m1", "Change it.", session=CHAT))
        try:
            await run_turn(CHAT, SPEC, made.deps(turns))
        except ValueError:
            signal = made.loop.running.signal_for(CHAT)
            taking = turns.take(CHAT, signal, made.loop.clock)
            return await asyncio.wait_for(taking, timeout=5) == "at_once"
        raise AssertionError("the bug was hidden")

    assert asyncio.run(scenario())


def test_the_built_in_tools_that_write_in_the_folder_say_so() -> None:
    entries = builtin_entries(settings_for(Path("/made-up")), (), True)
    named = {entry.spec.name for entry in entries if entry.in_work_folder}
    assert named == {"edit_file", "shell", "write_file"}


def waits(made: Folder, meanwhile: Callable[[], Awaitable[None]], job: Deps) -> None:
    """Run the job's change while the chat's has the folder, and `meanwhile`."""
    clock = made.loop.clock

    async def half_way() -> None:
        await clock.sleep(SLOW_S / 2)
        await meanwhile()

    async def scenario() -> None:
        for session_id in (CHAT, JOB):
            text = f"Change {session_id}."
            await made.loop.inbox.accept(
                inbound(f"m-{session_id}", text, session=session_id)
            )
        chats = replace(job, way=GoesFirst(made.way, never))
        doing = asyncio.ensure_future(half_way())
        await asyncio.gather(run_turn(CHAT, SPEC, chats), run_turn(JOB, SPEC, job))
        await doing

    asyncio.run(scenario())


async def now_read_only(made: Folder) -> None:
    """Set the job's session to read only, as you would in the app."""
    at = utc_text(made.loop.clock.now())
    payload: JsonObject = {
        "session": JOB,
        "to": "read_only",
        "was": "auto",
        "by": "you",
        "client": "made-up client",
    }
    changed = NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)
    saved = await made.loop.log.append(side_log_id(JOB), (changed,), 0)
    assert not isinstance(saved, Failure), saved


def test_a_change_that_waited_is_held_by_a_mode_you_changed_meanwhile() -> None:
    made = folder()

    waits(made, partial(now_read_only, made), made.deps(FolderTurns()))
    assert [kind for kind, _ in made.noted] == ["plan", "done"]
    assert asyncio.run(made.loop.ledger.effects_of(JOB)) == ()


class NeedsTheFolder(ModelByRequest):
    """A model that finds the folder's turn free at the job's later calls, or fails."""

    def __init__(self, made: Folder, turns: FolderTurns) -> None:
        super().__init__(changes_its_own)
        self.made, self.turns = made, turns

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        if assistant_turns(request) and JOB in str(request.messages):
            signal = self.made.loop.running.signal_for("sess-other")
            took = await self.turns.take("sess-other", signal, self.made.loop.clock)
            assert took == "at_once"
            self.turns.give_back()
        async for event in super().stream(request):
            yield event


def test_a_change_refused_after_its_wait_keeps_no_turn_while_its_model_works() -> None:
    made = folder()
    turns = FolderTurns()
    made.loop.model = NeedsTheFolder(made, turns)
    waits(made, partial(now_read_only, made), made.deps(turns))
    assert [kind for kind, _ in made.noted] == ["plan", "done"]
    assert made.loop.model.closed == 4


def test_a_change_that_waited_is_held_by_a_pause_and_lets_the_folder_go() -> None:
    made = folder()
    turns = FolderTurns()

    async def pause() -> None:
        made.paused = True

    waits(made, pause, replace(made.deps(turns), way=GivesWay(made.way)))
    assert [kind for kind, _ in made.noted] == ["plan", "done"]
    assert asyncio.run(made.loop.ledger.effects_of(JOB)) == ()
    signal = made.loop.running.signal_for(CHAT)
    assert asyncio.run(turns.take(CHAT, signal, made.loop.clock)) == "at_once"


def test_no_other_change_goes_in_between_a_wait_and_the_change_it_was_for() -> None:
    clock = JumpingClock()
    turns = FolderTurns()
    signal = folder().loop.running.signal_for(CHAT)

    async def scenario() -> list[str]:
        assert await turns.take(CHAT, signal, clock) == "at_once"
        waiting = asyncio.ensure_future(turns.take(JOB, signal, clock))
        await settle()
        turns.give_back()
        assert await waiting == "after_a_wait"
        taken: list[str] = []

        async def another() -> None:
            await turns.take(CHAT, signal, clock)
            taken.append(CHAT)

        other = asyncio.ensure_future(another())
        await settle()
        assert await turns.take(JOB, signal, clock) == "at_once"
        taken.append(JOB)
        turns.give_back()
        await other
        return taken

    assert asyncio.run(scenario()) == [JOB, CHAT]
