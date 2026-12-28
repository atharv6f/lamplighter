"""The time of a yes that came with a message, as the tools are told it."""

import asyncio
from dataclasses import replace

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core import run_turn
from lamplighter.core.event_types import READ_VERSION, USER_MESSAGE
from lamplighter.core.sent_out_things import sent_out_things
from lamplighter.core.user_message import user_message_payload
from lamplighter.ports import (
    Event,
    JsonObject,
    SentLink,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import asks
from tests.run_history import SESSION, SPEC, inbound
from tests.test_run_rules import DONE

SENT = "2026-11-26T07:35:12.345Z"
SAVED_LATER = "2026-11-26T09:00:00.000Z"


def test_a_yes_is_from_when_you_pressed_send_and_not_when_it_was_read() -> None:
    # The message waited for a run, and the job ran again meanwhile.
    link = SentLink("job", "old-letters", "Letters", "", False, sent_out="v1")
    message = replace(inbound("m1", "Look."), links=(link,), received_at=SENT)
    saved = Event(
        session_id="sess-a",
        seq=1,
        pos=1,
        event_id="e-1",
        type=USER_MESSAGE,
        v=READ_VERSION[USER_MESSAGE],
        payload=user_message_payload(message),
        at=SAVED_LATER,
        run_id=None,
        step=None,
        duration_ms=None,
        cause=None,
    )
    assert sent_out_things([saved]) == {
        ("job", "old-letters"): {"version": "v1", "at": SENT}
    }


def test_a_run_of_a_job_you_sent_out_looks_at_its_job_with_your_yes() -> None:
    given: list[JsonObject] = []

    async def look(arguments: JsonObject) -> ToolResult:
        given.append(arguments)
        return ToolResult("Made up.", is_error=False, effect="none")

    schema: JsonObject = {"type": "object", "properties": {}}
    spec = ToolSpec("look_at_jobs", "Look at jobs.", schema)
    asked = ToolCallPart("c1", "look_at_jobs", {"job": "old-letters"})
    model = ModelByRequest(in_order(asks(asked), DONE))
    loop = in_memory(model, tools=ScriptedTools([ScriptedTool(spec, look)]))
    run = replace(SPEC, own_job_sent_out=("old-letters", SENT))

    async def scenario() -> None:
        await loop.inbox.accept(inbound("m1"))
        await run_turn(SESSION, run, loop.deps)

    asyncio.run(scenario())
    assert given == [{"job": "old-letters", "sent_out": {"version": "", "at": SENT}}]
