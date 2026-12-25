"""A made-up drafter's reply: the planted kit's check and cases, in a call."""

import asyncio
from typing import Any

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.core.check_drafter import DRAFT_CHECK
from lamplighter.ports import (
    JsonObject,
    Message,
    ModelEvent,
    ModelRequest,
    TextPart,
    ToolCallPart,
    Usage,
)
from tests.model_by_request import ModelByRequest
from tests.model_samples import PROFILE
from tests.planted_kit import CASES, TOTAL

# A draft needs more right cases than a check planted by hand.
DRAFTED_CASES: dict[str, tuple[str, str | None]] = {
    **CASES,
    "right-late": ("right", "6"),
    "right-long": ("right", "6"),
}

# What the made-up drafter says it used: 1,000 tokens in and 500 out.
USAGE = Usage(input_uncached=1_000, cache_read=0, cache_write=0, output=500)


def drafted_cases(
    cases: dict[str, tuple[str, str | None]] = DRAFTED_CASES,
) -> list[dict[str, Any]]:
    """Give each case as the drafter writes it, its total in total.txt if any."""
    return [
        {
            "name": name,
            "expect": expect,
            "reply": "The total is in total.txt.",
            "changes": [],
            "reads": [],
            "files": [] if total is None else [{"path": "total.txt", "text": total}],
        }
        for name, (expect, total) in cases.items()
    ]


def drafted_arguments(check: bytes = TOTAL, **more: Any) -> JsonObject:
    """Give the arguments of a call that drafts the planted kit's check.

    Its first two lines are left out, since the harness writes those.
    """
    _, _, written = check.decode().split("\n", 2)
    given: JsonObject = {"script": written, "verifies": True}
    return {**given, "cases": drafted_cases(), **more}


def draft_reply(arguments: JsonObject | None = None) -> ScriptedReply:
    """Give a whole reply that makes one call to draft the check."""
    call = ToolCallPart(
        id="call-1",
        name=DRAFT_CHECK,
        arguments=drafted_arguments() if arguments is None else arguments,
    )
    return ScriptedReply((call,), "tool_calls", USAGE)


def played(reply: ScriptedReply | ScriptedBreak) -> list[ModelEvent]:
    """Give the events a model plays for `reply` to any request."""
    model = ModelByRequest(lambda request: reply)
    request = ModelRequest(
        system=(),
        messages=(Message(role="user", parts=(TextPart(text="Draft it."),)),),
        tools=(),
        max_output=PROFILE.max_output,
        cache_hints=(),
        deadline_ms=1_000,
        retries=0,
    )

    async def events() -> list[ModelEvent]:
        return [event async for event in model.stream(request)]

    return asyncio.run(events())
