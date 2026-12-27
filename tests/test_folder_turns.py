"""Changes in the work folder take turns, so a job and a chat never write at once."""

import asyncio
import dataclasses
from dataclasses import dataclass, field, replace
from pathlib import Path

from lamplighter.adapters import MadeUpWorld, ScriptedReply, WorldTools
from lamplighter.adapters.builtin_tools import builtin_entries
from lamplighter.core import Turned, TurnEnd, run_turn
from lamplighter.core.folder_turns import FolderTurns
from lamplighter.core.run_deps import Deps
from lamplighter.ports import ModelRequest
from tests.builtin_kit import settings_for
from tests.loop_kit import Loop, in_memory, stop_now
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.run_history import SPEC, inbound
from tests.test_effect_step import DONE, Hooked, asks, put
from tests.waiting_clock import JumpingClock

CHAT, JOB = "sess-chat", "sess-job"
# How long each change takes on the clock.
SLOW_S = 10.0


@dataclass
class Folder:
    """Two sessions on one made-up folder, each of whose changes is noted."""

    loop: Loop
    tools: Hooked
    noted: list[tuple[str, float]] = field(default_factory=lambda: [])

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
            taking = turns.take(signal, made.loop.clock)
            return await asyncio.wait_for(taking, timeout=5)
        raise AssertionError("the bug was hidden")

    assert asyncio.run(scenario())


def test_the_built_in_tools_that_write_in_the_folder_say_so() -> None:
    entries = builtin_entries(settings_for(Path("/made-up")), (), True)
    named = {entry.spec.name for entry in entries if entry.in_work_folder}
    assert named == {"edit_file", "shell", "write_file"}
