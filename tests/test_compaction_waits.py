"""While a question waits the context step never runs, even over its mark.

A request open means a call is open, so the loop never reaches a model
call, where the context step trims or compacts. Once the question closes,
the same context is reduced as usual.
"""

import asyncio
import dataclasses

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import TurnEnd, Waiting, harness_texts, run_turn
from lamplighter.core.policy import Rule
from lamplighter.core.token_estimate import front_bytes, messages_bytes
from lamplighter.ports import (
    Event,
    JsonObject,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    Usage,
    utc_text,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.question_kit import typed, with_rules
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import WaitingClock

LIMIT = 4_000
SMALL = with_rules(
    Rule("ask_note", "ask", tool="note"),
    spec=dataclasses.replace(
        SPEC, context=dataclasses.replace(SPEC.context, max_prompt_tokens=LIMIT)
    ),
)
NOTE = ToolSpec(
    "note",
    "Note a made-up number.",
    {"type": "object", "properties": {"n": {"type": "integer"}}},
)
# Twice the limit in tokens, at two bytes a token: the next request is over.
LONG = "A made-up line that fills the context. " * 400
REDUCED = ("context_trimmed", "compaction_request", "context_too_large")


def counted(request: ModelRequest) -> Usage:
    """Counts as a made-up tokenizer of two bytes a token gives them."""
    size = front_bytes(request.tools, request.system) + messages_bytes(request.messages)
    return Usage(input_uncached=size // 2, cache_read=0, cache_write=0, output=20)


def replies(request: ModelRequest) -> ScriptedReply:
    """A long text with a call that asks, then a summary or an answer."""
    last = request.messages[-1].parts[-1]
    if last == TextPart(harness_texts.SUMMARY_INSTRUCTION):
        return ScriptedReply((TextPart("A made-up summary."),), "end", counted(request))
    if assistant_turns(request) == 0:
        parts = (
            TextPart(LONG),
            ToolCallPart(id="c1", name="note", arguments={"n": 1}),
        )
        return ScriptedReply(parts, "tool_calls", counted(request))
    return ScriptedReply((TextPart("Done."),), "end", counted(request))


async def note(arguments: JsonObject) -> ToolResult:
    return ToolResult(f"Noted {arguments.get('n')}.", is_error=False, effect="none")


def loop() -> Loop:
    tools = ScriptedTools([ScriptedTool(NOTE, note)])
    return in_memory(ModelByRequest(replies), WaitingClock(), tools)


def kinds(events: tuple[Event, ...]) -> list[str]:
    return [event.type for event in events]


def test_with_a_question_open_and_the_context_over_its_mark_the_loop_waits() -> None:
    made = loop()

    async def scenario() -> None:
        accepted = await made.inbox.accept(inbound("m1", "Write a lot, then note."))
        assert accepted is not None
        assert isinstance(await run_turn(SESSION, SMALL, made.deps), Waiting)
        asked = await made.events(SESSION)
        # Again and again: each pass waits, and saves and asks for nothing.
        for _ in range(3):
            assert isinstance(await run_turn(SESSION, SMALL, made.deps), Waiting)
        assert await made.events(SESSION) == asked
        assert not set(kinds(asked)) & set(REDUCED)
        assert kinds(asked).count("model_request") == 1
        # Once you say no, the next model call reduces the same context.
        now = utc_text(made.clock.now())
        await made.inbox.accept(typed("m2", "no", now))
        for _ in range(20):
            if isinstance(await run_turn(SESSION, SMALL, made.deps), TurnEnd):
                break
        after = kinds(await made.events(SESSION))
        reduced = [after.index(kind) for kind in REDUCED if kind in after]
        assert reduced and after.index("approval_answered") < min(reduced)
        assert after[-1] == "run_end"

    asyncio.run(scenario())
