"""Has the text that a job is about to send by itself read first, and saves the find.

The reading is a model call of its own, made by the model that the job's run used, so
nothing goes to one that hasn't seen it. What it found is saved with what it cost
before anything is sent, so a kill after it pays for no second one.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.event_types import (
    ROUTE_DECIDED,
    RUN_STARTED,
    SEND_READ,
    SPEND_NOTED,
)
from lamplighter.core.held_texts import SendRead
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_sends import Sending, to_send
from lamplighter.core.limits import time_left_ms
from lamplighter.core.model_step import ask_aside, reply_payload
from lamplighter.core.reply_shape import final_text, is_stopped, is_whole
from lamplighter.core.right_of_way import GaveWay, may_call_here
from lamplighter.core.route_step import is_private
from lamplighter.core.route_table import NamedModel
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.send_checks import ToSend
from lamplighter.core.send_reading import (
    Held,
    held_for,
    send_reading_request,
)
from lamplighter.ports import (
    Event,
    Failure,
    NewEvent,
    to_plain,
    utc_text,
)

# A quote copied wrong is the reading's fault and not the text's, so the same text
# is read once more.
_READINGS = 2
_TOO_MUCH = "the job read more than can be gone through before a text goes out"
_NO_MODEL = "no model that may read it was there to go through it"
_NO_ANSWER = "it couldn't be read through"


async def read_before_sending(
    session_id: str,
    view: RunView,
    call: OpenCall,
    sending: Sending,
    events: Sequence[Event],
    spec: RunSpec,
    deps: Deps,
) -> GaveWay | Failure | None:
    """Read the text as those who get it would, and save what was found.

    A text that can't be read is put to you, and never sent unread. When a stop of
    yours or a chat that needs the model comes first, only what it cost is saved, and
    the next pass begins again.
    """
    text = to_send(sending, events, spec)
    if text.is_too_much:
        return await _save(session_id, view, call, sending, _unread(_TOO_MUCH), deps)
    caps = await deps.daily_cap()
    if isinstance(caps, Failure):
        return caps
    named = _model_of_the_job(events, spec, deps)
    # With the day's money used up, only a model of this Mac is called.
    spent = caps.micro_dollars is not None
    stays = spent or is_private(view, spec) or deps.keep_here()
    if named is None or (stays and not named.profile.stays_on_mac):
        return await _save(session_id, view, call, sending, _unread(_NO_MODEL), deps)
    if named.profile.stays_on_mac and not may_call_here(deps.way):
        return GaveWay(session_id, "the_chat_is_done")
    read = await _read(session_id, view, named, sending, text, spec, deps)
    return await _save(session_id, view, call, sending, read, deps)


@dataclass(frozen=True, slots=True)
class _Read:
    # What was found, None when a stop or a chat cut it short, whether the model may
    # write the text again, and what each reading cost: None for one with no price.
    held: Held | None
    may_rewrite: bool
    costs: tuple[int | None, ...] = ()


def _unread(why: str) -> _Read:
    # Another text would fare no better, so you are asked at once.
    return _Read(Held((why,)), may_rewrite=False)


def _model_of_the_job(
    events: Sequence[Event], spec: RunSpec, deps: Deps
) -> NamedModel | None:
    # The model that the job's newest attempt worked with last, if it can be called.
    runs = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in JOB_TRIGGERS
    }
    names = [
        event.payload.get("model")
        for event in events
        if event.type == ROUTE_DECIDED and event.run_id in runs
    ]
    known = {each.name: each for each in spec.models if each.name in deps.models}
    name = names[-1] if names else None
    return known.get(name) if isinstance(name, str) else None


async def _read(
    session_id: str,
    view: RunView,
    named: NamedModel,
    sending: Sending,
    text: ToSend,
    spec: RunSpec,
    deps: Deps,
) -> _Read:
    costs: list[int | None] = []
    held = Held()
    for _ in range(_READINGS):
        deadline_ms = max(1, min(spec.model_deadline_ms, time_left_ms(view, spec)))
        request = send_reading_request(
            text, named.profile.max_output, deadline_ms, spec.model_retries
        )
        reply = await ask_aside(session_id, named, request, spec, deps)
        if reply is None or reply == "gave_way":
            return _Read(None, may_rewrite=False, costs=tuple(costs))
        cost = reply_payload(reply, named.prices).get("cost_micro_dollars")
        costs.append(cost if isinstance(cost, int) else None)
        if is_stopped(reply):
            return _Read(None, may_rewrite=False, costs=tuple(costs))
        if not is_whole(reply):
            # No fault of the text's, and the model may be away for a while.
            return replace(_unread(_NO_ANSWER), costs=tuple(costs))
        held = held_for(text, final_text(reply), not sending.words_looked_at)
        if not held.may_be_misread:
            break
    return _Read(held, may_rewrite=not held.no_answer, costs=tuple(costs))


async def _save(
    session_id: str,
    view: RunView,
    call: OpenCall,
    sending: Sending,
    read: _Read,
    deps: Deps,
) -> Failure | None:
    at = utc_text(deps.clock.now())
    batch: list[NewEvent] = []
    if read.held is not None:
        found = SendRead(
            call_id=call.call.id,
            reply_seq=call.reply_seq,
            tool=sending.line.tool,
            place=sending.rule.to,
            to=sending.line.to,
            text=sending.text,
            said_in=sending.rule.texts,
            reasons=read.held.reasons,
            told=read.held.told,
            may_rewrite=read.may_rewrite,
            only_new_words=read.held.only_new_words,
        )
        batch.append(in_run(view, at, SEND_READ, {"read": to_plain(found)}))
    # Its cost counts for the day as any work beside a run's own steps does.
    batch.extend(
        in_run(
            view,
            at,
            SPEND_NOTED,
            {"micro_dollars": cost, "runs": 0, "by": "send_reading"},
        )
        for cost in read.costs
    )
    if not batch:
        return None
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None
