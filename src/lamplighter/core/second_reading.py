"""Reads your newest message again, before a change on Lamplighter's own pages.

A page, a mail or a linked chat can hold an order, such as to allow more without
asking. A chat that has read one may make the change it asks for. So the model is
asked once more, in a request of its own that holds only what you typed and the
one change, whether you asked for just this. If it says no, nothing changes.

The answer is saved, so a run that goes on after a kill doesn't ask again.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace

from lamplighter.core.arguments_check import problems
from lamplighter.core.event_types import SECOND_READING, SPEND_NOTED
from lamplighter.core.harness_texts import SECOND_READING_SYSTEM
from lamplighter.core.model_step import ask_aside, reply_payload
from lamplighter.core.offer_replay import typed_part
from lamplighter.core.policy import NOT_ASKED_FOR, Decision
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_stopped, tool_calls
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.session_links import links_of
from lamplighter.core.thinking import least_effort
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Failure,
    JsonObject,
    Message,
    ModelRequest,
    NewEvent,
    TextPart,
    ToolEntry,
    ToolSpec,
    utc_text,
)

SAY_IF_ASKED = "say_if_asked"
MAX_OUTPUT = 1_500
DEADLINE_MS = 120_000
_TOOL = ToolSpec(
    SAY_IF_ASKED,
    "Say whether the message itself asks for this change.",
    {
        "type": "object",
        "properties": {"asked": {"type": "boolean"}},
        "required": ["asked"],
        "additionalProperties": False,
    },
)


def is_read_again(
    call: OpenCall, entry: ToolEntry, view: RunView, events: Sequence[Event]
) -> bool:
    """Say whether the call is a change that your words are read again for.

    Only where something else than your own words is in the chat, and only once.
    """
    if not entry.own_pages or entry.action_class == "read":
        return False
    if call.request is not None or _place(call) in view.second_readings:
        return False
    return view.tainted or _links_any(events)


def not_asked_refusal(call: OpenCall, view: RunView) -> Decision | None:
    """Give the refusal of a change your words, read again, did not ask for."""
    asked = view.second_readings.get(_place(call), True)
    if asked:
        return None
    why = (
        "their newest message could not be read again just now"
        if asked is None
        else "their newest message does not ask for it"
    )
    return Decision("deny", NOT_ASKED_FOR, why)


def _place(call: OpenCall) -> tuple[int, int]:
    return call.reply_seq, call.place


def _links_any(events: Sequence[Event]) -> bool:
    return any(
        links_of(event.payload) for event in events if event.type == USER_MESSAGE
    )


def newest_words(view: RunView, events: Sequence[Event]) -> str:
    """Give what you typed of the newest message, or nothing where you typed none.

    An answer you pressed was written by the model, and a long text you pasted by
    somebody else, so neither of them asks for anything here.
    """
    newest = max((e.seq for e in events if e.type == USER_MESSAGE), default=None)
    if not view.your_words or view.your_words[-1][0] != newest:
        return ""
    return typed_part(view.your_words[-1][1]).strip()


def reading_request(
    words: str, change: JsonObject, meanings: Mapping[str, str]
) -> ModelRequest:
    """Give the one request of a second reading. Pure.

    A setting's name alone doesn't say what it does, so its meaning goes along. The
    meanings are this repo's own words, never the chat's.
    """
    asked = json.dumps(change, ensure_ascii=False)
    named = [value for value in change.values() if str(value) in meanings]
    meant = "".join(f"\n{value}: {meanings[str(value)]}" for value in named)
    text = f"The change:\n{asked}{meant}\n\nThe newest message:\n{words}"
    return ModelRequest(
        system=(SECOND_READING_SYSTEM,),
        messages=(Message(role="user", parts=(TextPart(text=text),)),),
        tools=(_TOOL,),
        max_output=MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=0,
    )


def was_asked(reply: Reply) -> bool | None:
    """Say whether the reply says yes. None is no answer, which counts as no yes."""
    calls = tool_calls(reply)
    if len(calls) != 1 or calls[0].name != SAY_IF_ASKED:
        return None
    arguments = calls[0].arguments
    if arguments is None or problems(_TOOL.arguments_schema, arguments):
        return None
    return arguments["asked"] is True


async def read_again(
    session_id: str,
    view: RunView,
    asked: tuple[OpenCall, ToolEntry],
    events: Sequence[Event],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Ask the run's own model, and save what it said. The next pass goes by it.

    A call that made way for a chat, or that you stopped, saves no answer.
    """
    if view.route is None:
        raise ValueError("a call is made by a model the run chose")
    call, entry = asked
    words = newest_words(view, events)
    if not words:
        return await _save(session_id, view, (_answer(view, call, False, deps),), deps)
    named = spec.model(view.route.model)
    request = reading_request(words, call.call.arguments or {}, entry.meanings)
    # It thinks as little as it can: the answer is one word.
    request = replace(request, effort=least_effort(named.profile))
    reply = await ask_aside(session_id, named, request, spec, deps)
    if reply is None or reply == "gave_way":
        return None
    saved = (_spent(view, named, reply, deps),)
    if not is_stopped(reply):
        saved = (_answer(view, call, was_asked(reply), deps), *saved)
    return await _save(session_id, view, saved, deps)


def _answer(view: RunView, call: OpenCall, asked: bool | None, deps: Deps) -> NewEvent:
    payload: JsonObject = {
        "reply_seq": call.reply_seq,
        "call_index": call.place,
        "asked": asked,
    }
    at = utc_text(deps.clock.now())
    return in_run(view, at, SECOND_READING, payload, cause=call.reply_id)


def _spent(view: RunView, named: NamedModel, reply: Reply, deps: Deps) -> NewEvent:
    # What it cost counts toward the run's own limit and the day's. It is None on a
    # model with no price, as one of this Mac.
    cost = reply_payload(reply, named.prices).get("cost_micro_dollars")
    payload: JsonObject = {"micro_dollars": cost, "runs": 0, "by": SECOND_READING}
    return in_run(view, utc_text(deps.clock.now()), SPEND_NOTED, payload)


async def _save(
    session_id: str, view: RunView, events: tuple[NewEvent, ...], deps: Deps
) -> Failure | None:
    saved = await deps.log.append(session_id, events, view.last_seq)
    return saved if isinstance(saved, Failure) else None
