"""The questions put to you in one session, each with its call and your answer.

A rule is tried against these before it applies. A question is read from
its own event and from the reply whose call it was put for: the reply
gives the tool and its arguments, which a rule matches. A question a
rehearsal or the bench answered was never put to you, so it is left out.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Literal

from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    APPROVAL_ASKED,
    MODEL_RESPONSE,
)
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import ActionClass, Event, ToolCallPart, from_stored
from lamplighter.ports.json_value import JsonObject, JsonValue

# Who answers a question that was never put to you.
_HARNESS_ANSWERS = ("shadow", "bench")
_CLASSES: tuple[ActionClass, ...] = (
    "read",
    "reversible_write",
    "compensable",
    "irreversible",
    "external_message",
)


@dataclass(frozen=True, slots=True)
class PastQuestion:
    """One question put to you: the call it was for, who asked, and your answer.

    `rule_id` is the rule that asked, and `code_reason` why only the
    question's code could say yes, or None when a press could. `answer` is
    None for a question that ended with no answer from you.
    `after_outside_text` says the session had read text you did not type
    before the question, which may have chosen the call. A question put for
    several changes is given once for each, all with its id.
    """

    id: str
    at: str
    tool: str
    action_class: ActionClass
    args: JsonObject
    rule_id: str
    code_reason: str | None
    answer: Literal["yes", "no"] | None
    after_outside_text: bool = False


def past_questions(events: Iterable[Event]) -> tuple[PastQuestion, ...]:
    """Give the questions of one session's events, oldest first.

    A question whose call cannot be found in its reply, or whose saved
    fields are not as written, is left out: it cannot be matched by a rule.
    """
    calls: dict[int, tuple[ToolCallPart, ...]] = {}
    asked: dict[str, list[PastQuestion]] = {}
    tainted = False
    for event in events:
        # A session stays tainted once it has read outside text.
        tainted = tainted or holds_outside_text(event)
        if event.type == MODEL_RESPONSE:
            calls[event.seq] = _calls(event)
        elif event.type == APPROVAL_ASKED:
            for question in _questions(event, calls):
                known = replace(question, after_outside_text=tainted)
                asked.setdefault(question.id, []).append(known)
        elif event.type == APPROVAL_ANSWERED:
            _answered(asked, event.payload)
    return tuple(question for shared in asked.values() for question in shared)


def _calls(event: Event) -> tuple[ToolCallPart, ...]:
    try:
        return tool_calls(from_stored(Reply, event.payload))
    except ValueError:
        return ()


def _questions(
    event: Event, calls: dict[int, tuple[ToolCallPart, ...]]
) -> Iterator[PastQuestion]:
    also = event.payload.get("also", [])
    own_fields: list[JsonValue] = [{}, *(also if isinstance(also, list) else [])]
    for own in own_fields:
        if isinstance(own, dict):
            question = _question(event, {**event.payload, **own}, calls)
            if question is not None:
                yield question


def _question(
    event: Event, payload: JsonObject, calls: dict[int, tuple[ToolCallPart, ...]]
) -> PastQuestion | None:
    reply_seq, place = payload.get("reply_seq"), payload.get("call_index")
    if not isinstance(reply_seq, int) or not isinstance(place, int):
        return None
    reply = calls.get(reply_seq, ())
    if not 0 <= place < len(reply):
        return None
    call = reply[place]
    approval_id, rule_id = payload.get("approval_id"), payload.get("rule_id")
    code_reason = payload.get("code_reason")
    action_class = _class_of(payload.get("action_class"))
    if payload.get("call_id") != call.id or action_class is None:
        return None
    if not isinstance(approval_id, str) or not isinstance(rule_id, str):
        return None
    if code_reason is not None and not isinstance(code_reason, str):
        return None
    return PastQuestion(
        id=approval_id,
        at=event.at,
        tool=call.name,
        action_class=action_class,
        args=call.arguments or {},
        rule_id=rule_id,
        code_reason=code_reason,
        answer=None,
    )


def _class_of(value: object) -> ActionClass | None:
    for action_class in _CLASSES:
        if value == action_class:
            return action_class
    return None


def _answered(asked: dict[str, list[PastQuestion]], payload: JsonObject) -> None:
    approval_id, answer = payload.get("approval_id"), payload.get("answer")
    if not isinstance(approval_id, str) or approval_id not in asked:
        return
    if payload.get("answered_by") in _HARNESS_ANSWERS:
        del asked[approval_id]
        return
    if answer == "yes" or answer == "no":
        asked[approval_id] = [
            replace(each, answer=answer) for each in asked[approval_id]
        ]
