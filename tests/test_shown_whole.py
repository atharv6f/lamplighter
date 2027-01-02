"""A yes holds only for what its question showed whole, and a press only for less."""

import asyncio
from collections.abc import Callable

import pytest

from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.harness_texts import SHOWN_HAS_CHANGED
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    Plan,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
    utc_text,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, typed
from tests.run_history import SESSION, SPEC
from tests.stub_tools import StubTools
from tests.test_effect_step import LosesTheResult
from tests.waiting_clock import JumpingClock


class Watering:
    """A made-up standing tool that shows which plants it would water."""

    def __init__(self, name: str = "water") -> None:
        self.name = name
        self.plants = "fern"
        self.watered: list[str] = []
        self.marks: list[JsonObject] = []

    def list_tools(self) -> tuple[ToolEntry, ...]:
        entry = ToolEntry(
            ToolSpec(self.name, "Water the made-up plants.", {"type": "object"}),
            "irreversible",
            1_000,
            taints=False,
            outward=False,
            outside=False,
            seen_by_others=False,
            standing=True,
        )
        return (entry,)

    def target(self, name: str, arguments: JsonObject) -> str:
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        raise AssertionError("a change is planned and applied")

    async def plan(self, name: str, arguments: JsonObject) -> Plan:
        whole: JsonObject = {"plants": self.plants}
        return Plan(name, None, None, whole=whole, press_is_enough=True)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        self.watered.append(self.plants)
        self.marks.append(arguments)
        return ToolResult("Watered.", is_error=False, effect="done")

    async def check(self, probe: JsonObject) -> bool | None:
        return None


def after_a_yes(tool: Watering, meanwhile: Callable[[], None]) -> tuple[Event, ...]:
    """Have a model water, say yes to its question, and give the events."""
    clock = JumpingClock()
    call = asks(ToolCallPart(id="c1", name=tool.name, arguments={}))
    tools = JoinedTools(StubTools(clock), tool)
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        for said in ("Water them.", "yes"):
            message = typed(said, said, utc_text(clock.now()))
            accepted = await loop.inbox.accept(message)
            assert not isinstance(accepted, Failure), accepted
            await run_turn(SESSION, SPEC, loop.deps)
            if said != "yes":
                meanwhile()
        return await loop.events(SESSION)

    return asyncio.run(body())


@pytest.mark.parametrize(
    ("now", "watered", "told"),
    [("fern", ["fern"], "Watered."), ("fern, cactus", [], SHOWN_HAS_CHANGED)],
)
def test_a_yes_does_what_was_shown_or_nothing(
    now: str, watered: list[str], told: str
) -> None:
    tool = Watering()

    def moves() -> None:
        tool.plants = now

    events = after_a_yes(tool, moves)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["whole"] == {"plants": "fern"}
    # The tool's word is enough in a chat that read nothing from outside.
    assert asked.payload["code_reason"] is None
    (result,) = of_type(events, "tool_result")
    assert result.payload["text"] == told
    assert tool.watered == watered


def test_a_call_that_words_a_job_is_given_your_message_it_answers() -> None:
    marks: JsonObject = {"kept_here": False, "outside": False}
    for name in ("propose_job", "change_job"):
        tool = Watering(name)
        events = after_a_yes(tool, lambda: None)
        # The message that asked for it, and not the later one that says yes.
        asked = of_type(events, "user_message")[0]
        came_from: JsonObject = {
            "from_chat": SESSION,
            "from_run": of_type(events, "tool_result")[0].run_id,
            "message": asked.seq,
        }
        assert tool.marks == [{**marks, **came_from}]
    other = Watering("rename_job")
    after_a_yes(other, lambda: None)
    assert other.marks == [marks]


def test_a_job_s_call_cut_off_before_its_result_is_settled_after_a_restart() -> None:
    # Its row holds the marks put into the call, which the model's reply lacks.
    tool = Watering("propose_job")
    clock = JumpingClock()
    call = asks(ToolCallPart(id="c1", name=tool.name, arguments={}))
    tools = JoinedTools(StubTools(clock), tool)
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        await loop.inbox.accept(typed("m1", "Set it up.", utc_text(clock.now())))
        await run_turn(SESSION, SPEC, loop.deps)
        await loop.inbox.accept(typed("m2", "yes", utc_text(clock.now())))
        log = loop.log
        loop.log = LosesTheResult(log)  # type: ignore[assignment]
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), Failure)
        loop.log = log
        assert isinstance(await run_turn(SESSION, SPEC, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    (result,) = of_type(asyncio.run(body()), "tool_result")
    assert result.payload["text"] == "Watered."
    assert len(tool.marks) == 1
