"""A reply with far too many calls: only the first ones reach their tool."""

import asyncio

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core import TurnEnd, run_turn
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY
from lamplighter.ports import Failure, JsonObject, ToolCallPart, ToolResult
from tests.kill_scenarios import calls
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, PAGE, results
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock


def test_the_calls_past_the_most_of_one_reply_never_reach_their_tool() -> None:
    asked: list[object] = []

    async def search(arguments: JsonObject) -> ToolResult:
        asked.append(arguments["q"])
        return ToolResult("Nothing.", False, "none")

    # The same five questions again and again, as a small model once wrote them.
    many = MOST_CALLS_OF_A_REPLY + 200
    runaway = [
        ToolCallPart(f"p{n}", "page", {"q": f"fruit {n % 5}"}) for n in range(many)
    ]
    tools = ScriptedTools([ScriptedTool(PAGE, search)])
    model = ModelByRequest(in_order(calls(*runaway), DONE))
    loop = in_memory(model, JumpingClock(), tools)

    async def body() -> tuple[JsonObject, ...]:
        accepted = await loop.inbox.accept(inbound("m1", "Tell me about fruit."))
        assert not isinstance(accepted, Failure), accepted
        ended = await run_turn(SESSION, SPEC, loop.deps)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        return tuple(results(await loop.events(SESSION)))

    given = asyncio.run(body())
    assert len(asked) == MOST_CALLS_OF_A_REPLY
    # Every call still has its result, as a provider asks for, and the model is
    # told of each that did not run.
    assert len(given) == many
    late = given[MOST_CALLS_OF_A_REPLY:]
    assert all(each["harness"] == "over_the_most" for each in late)
    assert late[0]["text"] == "Not run: one reply may make at most 32 calls."
