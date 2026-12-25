"""What a job's earlier attempts already changed, told to the repair after them. Pure.

A repair starts fresh and reads none of the attempts' steps. Told only that
the check failed, it would do the whole job once more, and a mail draft made
twice cannot be taken back. So it is told each change that was made, as the
attempt's model asked for it.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.event_types import MODEL_RESPONSE, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.ports import Event, JsonObject, ToolCallPart, from_stored

MOST_TOLD = 20
# Enough to know a mail draft or a page by its first lines.
MOST_ARGUMENT_CHARS = 400


@dataclass(frozen=True, slots=True)
class EarlierChange:
    """One change of an earlier attempt: its call and what the call touched.

    `target` is None for what stays in Lamplighter, such as a saved memory.
    `known` says it surely happened. One that was cut off may have.
    """

    call: ToolCallPart
    target: str | None
    known: bool


def earlier_changes(events: Iterable[Event]) -> list[EarlierChange]:
    """Give each change the attempts made or may have made, oldest first.

    `events` are the attempts' own, oldest first. A change that did not
    happen is left out, since the repair may well try it again.
    """
    # The calls of the newest reply that have no result yet, and the target of
    # each that changes something and was started, by its id. Two calls of one
    # reply may share an id, so each result closes the first that is open.
    waiting: list[ToolCallPart] = []
    started: dict[str, str | None] = {}
    found: list[EarlierChange] = []
    for event in events:
        call_id = event.payload.get("call_id")
        if event.type == MODEL_RESPONSE:
            waiting = list(tool_calls(from_stored(Reply, event.payload)))
        elif event.type == TOOL_INTENT and isinstance(call_id, str):
            if event.payload.get("action_class") != "read":
                target = event.payload.get("target")
                started[call_id] = target if isinstance(target, str) else None
        elif event.type == TOOL_RESULT and isinstance(call_id, str):
            call = next((each for each in waiting if each.id == call_id), None)
            if call is None:
                continue
            waiting.remove(call)
            if call_id in started:
                found.extend(_change(call, started.pop(call_id), event.payload))
    return found


def _change(
    call: ToolCallPart, target: str | None, result: JsonObject
) -> list[EarlierChange]:
    if result.get("harness") in harness_texts.UNSETTLED_REASONS:
        return [EarlierChange(call, target, known=False)]
    if result.get("is_error") is True:
        return []
    return [EarlierChange(call, target, known=True)]


def changes_told(events: Iterable[Event]) -> list[str]:
    """Give one line for each of the attempts' changes, oldest first.

    Past 20, the oldest are counted and not named.
    """
    return _newest([_line(change) for change in earlier_changes(events)])


def _line(change: EarlierChange) -> str:
    asked = _asked(change.call)
    return asked if change.known else f"{asked} {harness_texts.MAY_HAVE_HAPPENED}"


def _asked(call: ToolCallPart) -> str:
    arguments = json.dumps(call.arguments, ensure_ascii=False)
    if len(arguments) > MOST_ARGUMENT_CHARS:
        arguments = f"{arguments[:MOST_ARGUMENT_CHARS]}..."
    return f"- {call.name} {arguments}"


def _newest(lines: Sequence[str]) -> list[str]:
    left_out = len(lines) - MOST_TOLD
    if left_out <= 0:
        return list(lines)
    return [harness_texts.changes_left_out(left_out), *lines[left_out:]]
