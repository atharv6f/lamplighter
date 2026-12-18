"""`session.stop`: stop the run you saw working, and only that run."""

from lamplighter.app.link.act_runner import Plan, Saved, Unchanged
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.mac_rows import MAC_CHANNEL, MAC_SENDER
from lamplighter.core import STOP_COMMAND
from lamplighter.ports import ActChange, Failure, Inbound, RunOpen, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal


async def session_stop(
    context: LinkContext, params: records.SessionStopParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan a stop of the run you saw working, as a stop row on `mac`.

    A run that already ended, or another run, is not stopped: only the
    request is saved, and `stopped` is false. The row is saved only while
    the run is still the session's open run, so it is never left to cut
    the next one: a run that ends as the stop is saved answers the same.
    """
    del client
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, params.session, head + 1)
    if isinstance(fold, Failure):
        return fold
    if fold.session is None:
        return refusal("no_such", "No session has that id.")
    nothing = Unchanged(
        records.SessionStopReturns(stopped=False, at_pos=0), params.session
    )
    run = fold.run
    if run is None or run.id != params.run:
        return nothing
    # The run you saw is the session's newest. Whether it still runs is
    # for the save's hold to say, at the moment the row is saved: an ended
    # run fails it, and the answer is the same as for another run.
    now = utc_text(context.clock.now())
    row = Inbound(
        channel=MAC_CHANNEL,
        native_id=params.request_id,
        conversation=params.session,
        sender=MAC_SENDER,
        kind="command",
        command=STOP_COMMAND,
        text="",
        sent_at=now,
        received_at=now,
    )
    change = ActChange(accept=(row,), holds=(RunOpen(params.session, run.id),))
    stopped = Saved(
        change,
        records.SessionStopReturns(stopped=True, at_pos=0),
        clash=nothing,
    )
    return Plan(stopped, state="", session_id=params.session)


async def after_stop(
    context: LinkContext, params: records.SessionStopParams, answer: JsonObject
) -> JsonObject:
    """Raise the session's stop flag once its stop is saved, and wake the lanes.

    The flag cuts a model call in flight at once, as a stop from the
    terminal does, so the run does not wait for it to end first.
    """
    if answer.get("stopped") is True:
        parts = context.own.get(ChatParts)
        parts.ask_stop(params.session)
        parts.wake_lanes()
    return answer
