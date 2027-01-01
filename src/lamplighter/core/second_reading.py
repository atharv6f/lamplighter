"""Reads your newest message again, before a change on Lamplighter's own pages.

A page, a mail or a linked chat can hold an order, such as to allow more without
asking. A chat that has read one may make the change it asks for. So the model is
asked once more, in a request of its own that holds only what you typed and the
one change, whether you asked for just this. If it says no, nothing changes.

The answer is saved, so a run that goes on after a kill doesn't ask again.
"""

import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date
from decimal import Decimal

from lamplighter.core.event_types import SECOND_READING, SPEND_NOTED
from lamplighter.core.harness_texts import SECOND_READING_SYSTEM
from lamplighter.core.model_step import ask_aside, reply_payload
from lamplighter.core.offer_replay import typed_part
from lamplighter.core.policy import NOT_ASKED_FOR, Decision
from lamplighter.core.prompt_limit import own_output
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import final_text, is_stopped
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.session_links import links_of
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Failure,
    JsonObject,
    Message,
    ModelRequest,
    NewEvent,
    ReasoningPart,
    TextPart,
    ToolEntry,
    utc_text,
)

# Room for the model's own thinking. With the least it can think, the one of this Mac
# didn't see which way a change goes. Most readings take two seconds.
MAX_OUTPUT = 3_000
DEADLINE_MS = 120_000
# What its last line says. A model of this Mac often wrote the call of a tool as text
# here, and a word can't be written wrong.
_ANSWERS = {"yes": True, "no": False}
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_AMOUNT = re.compile(rf"\$?({_NUMBER.pattern})(?: ?[a-z]+)?", re.IGNORECASE)
# Asks a model one thing. None is for an asking that was cut short.
type Ask = Callable[[ModelRequest], Awaitable[Reply | None]]
_HOLDS = re.compile(r"\{what\}|\{to\}")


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
    words: str, change: JsonObject, meanings: Mapping[str, str], day: date
) -> ModelRequest:
    """Give the one request of a second reading. Pure.

    The change is told as what is so after it. A model of this Mac took a setting's
    name with "allow" beside it for what "never" asked for, and the plain line says
    it. `day` is today, for a message that names a day.
    """
    text = (
        f"After the change the person would read: {_line_of(change, meanings)}"
        f"\n\nThe newest message, written on {day:%A} {day.day} {day:%B %Y}:\n{words}"
    )
    return ModelRequest(
        system=(SECOND_READING_SYSTEM,),
        messages=(Message(role="user", parts=(TextPart(text=text),)),),
        tools=(),
        max_output=MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=0,
    )


def _line_of(change: JsonObject, meanings: Mapping[str, str]) -> str:
    do, what, to = (str(change.get(each, "")).strip() for each in ("do", "what", "to"))
    value = to.casefold()
    keys = (f"{do} {what} {value}", f"{do} {what}", f"{do} {value}", do)
    line = next((meanings[key] for key in keys if key in meanings), None)
    if line is None:
        # A change there is no such thing for, which its page will turn down.
        return json.dumps(change, ensure_ascii=False)
    # The values stand in quotes, since the model that wants the change wrote them.
    told = {"{what}": what, "{to}": to or "none"}
    return _HOLDS.sub(
        lambda found: json.dumps(told[found[0]], ensure_ascii=False), line
    )


def was_asked(reply: Reply) -> bool | None:
    """Say whether the reply says yes. None is no answer, which counts as no yes."""
    last = final_text(reply).strip().rpartition("\n")[2]
    return _ANSWERS.get(last.strip(" .*\"'").casefold())


def is_other_amount(words: str, change: JsonObject) -> bool:
    """Say whether the change sets an amount, and the message names only others.

    A model can take 400 for 40, and this needs none. A message that writes no number
    in digits, such as "ten dollars", is for the model to judge.
    """
    wanted = _AMOUNT.fullmatch(str(change.get("to", "")).strip())
    said = [_number(each) for each in _NUMBER.findall(words)]
    if wanted is None or not said:
        return False
    # 50 cents may be written as 0.5 dollars, and 2 hours as 120 minutes.
    meant = {number * unit for number in said for unit in (1, Decimal("0.01"), 60)}
    return _number(wanted[1]) not in meant


def _number(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


async def answers_of(request: ModelRequest, ask: Ask) -> tuple[Reply | None, ...]:
    """Ask, and ask once more after an answer that came with no thinking.

    The model of this Mac now and then answers at once. Its one wrong yes in 92 was
    such an answer, and so was one wrong no in 132. None stands for an asking that
    was cut short.
    """
    first = await ask(request)
    if first is None or _thought(first):
        return (first,)
    return (first, await ask(request))


def settled(replies: Sequence[Reply]) -> bool | None:
    """Say what the answers come to: the last one counts.

    But two answers that differ, with no thinking in either, are no yes.
    """
    asked = was_asked(replies[-1])
    if asked and not _thought(replies[-1]) and not was_asked(replies[0]):
        return False
    return asked


def _thought(reply: Reply) -> bool:
    return any(isinstance(part, ReasoningPart) for part in reply.message.parts)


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
    change = call.call.arguments or {}
    if not words or is_other_amount(words, change):
        return await _save(session_id, view, (_answer(view, call, False, deps),), deps)
    named = spec.model(view.route.model)
    day = deps.clock.now().astimezone(deps.zone() or UTC).date()
    request = reading_request(words, change, entry.meanings, day)
    request = replace(request, max_output=own_output(named.profile, MAX_OUTPUT))

    async def ask(request: ModelRequest) -> Reply | None:
        reply = await ask_aside(session_id, named, request, spec, deps)
        return None if reply == "gave_way" else reply

    replies = await answers_of(request, ask)
    saved = tuple(_spent(view, named, each, deps) for each in replies if each)
    last = replies[-1]
    if last is not None and not is_stopped(last):
        asked_for = settled([each for each in replies if each])
        saved = (_answer(view, call, asked_for, deps), *saved)
    return await _save(session_id, view, saved, deps) if saved else None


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
