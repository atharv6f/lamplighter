"""The actions a shadow run wanted and did not get, read from its log.

A rehearsal skips each change and each outward call, and answers no at once to a
read that others see and whose server asks you first. `loop show` and `loop promote`
list them, so you see what the candidate would have done before your yes.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    MODEL_RESPONSE,
    TOOL_RESULT,
)
from lamplighter.ports import Event, JsonObject

type NotDone = Literal["skipped", "answered no"]


@dataclass(frozen=True, slots=True)
class WantedAction:
    """One call a shadow run made that was not done.

    `arguments` are the call's as the model gave them, or None when the
    latest reply before its result does not hold the call.
    """

    tool: str
    arguments: JsonObject | None
    how: NotDone


def wanted_actions(events: Sequence[Event]) -> tuple[WantedAction, ...]:
    """Give the calls of a session's log that its rehearsal did not do, in order.

    A run that is not a rehearsal has none: only a rehearsal skips a call
    or has its question answered by `shadow`.
    """
    answered_no = {
        str(event.payload.get("approval_id"))
        for event in events
        if event.type == APPROVAL_ANSWERED
        and event.payload.get("answered_by") == "shadow"
    }
    # A call's id is unique only in its reply, so a result is matched with
    # the calls of the latest reply before it.
    calls: dict[str, JsonObject] = {}
    wanted: list[WantedAction] = []
    for event in events:
        if event.type == MODEL_RESPONSE:
            calls = _calls(event)
        if event.type != TOOL_RESULT:
            continue
        how = _not_done(event.payload, answered_no)
        if how is None:
            continue
        call = calls.get(str(event.payload.get("call_id")))
        tool = "an unknown tool" if call is None else str(call.get("name"))
        arguments = None if call is None else call.get("arguments")
        wanted.append(
            WantedAction(tool, arguments if isinstance(arguments, dict) else None, how)
        )
    return tuple(wanted)


def _not_done(result: JsonObject, answered_no: set[str]) -> NotDone | None:
    harness = result.get("harness")
    if harness == "shadow_skipped":
        return "skipped"
    # A question answered no by the rehearsal ends as `declined`, as any
    # question answered no does; the answer says whose no it was.
    approval = result.get("approval_id")
    if harness == "declined" and isinstance(approval, str) and approval in answered_no:
        return "answered no"
    return None


def _calls(reply: Event) -> dict[str, JsonObject]:
    # Each tool call of one reply, by its id.
    message = reply.payload.get("message")
    parts = message.get("parts") if isinstance(message, dict) else None
    if not isinstance(parts, list):
        return {}
    return {
        str(part.get("id")): part
        for part in parts
        if isinstance(part, dict) and part.get("kind") == "tool_call"
    }
