"""A message you changed, planned as the inbox row that replaces the earlier one."""

from collections.abc import Sequence
from dataclasses import replace

from lamplighter.app.link.act_runner import Plan, Saved
from lamplighter.app.link.attached import attached
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.kept_here import reach_of_new
from lamplighter.app.link.linked import links_itself, newer_turns
from lamplighter.app.link.mac_rows import MAC_CHANNEL, mac_message, unfit, why_it_ends
from lamplighter.app.link.quiet_lanes import going_on
from lamplighter.core.live_path import Replaceable, live_path, replaceable
from lamplighter.core.user_message import about_of
from lamplighter.ports import (
    JOBS_CHANNEL,
    ActChange,
    Event,
    Failure,
    Inbound,
    inbound_event_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NOT_NOW = "That message can't be changed any more."
# The refusals' own words: unlike a new message, a changed one isn't saved.
_WORDS = {
    "cap_reached": "Today's limit is reached, so nothing was changed.",
    "local_model_down": (
        "The model on this Mac isn't answering, so nothing was changed."
    ),
}


async def send_changed(
    context: LinkContext,
    params: records.SessionSendParams,
    session: records.Session,
    message_id: str,
) -> Plan | Refusal | Failure:
    """Plan the save of a message sent in place of the one named `message_id`.

    It keeps what the earlier one was about and whether it stayed on this
    Mac, and may name its images, files and links again. The lane ends an
    open run for it.
    Expected refusals: `changed_since_shown` for a message no changed one
    can replace now, `work_going_on` while a job's brief or another changed
    message waits in the session, and what `session.send` refuses. At the
    cap, or with the model on this Mac down when the run must stay on it,
    nothing is saved, so the answer you have stays in its place.
    """
    # The rows come first: one that a lane takes in between is then in the
    # events, so a job's brief is never missed.
    waits = await _must_go_first(context, session.id)
    if isinstance(waits, Failure):
        return waits
    if waits:
        return await going_on(context, (session.id,), session.id)
    events = await context.log.read(session.id, 0)
    if isinstance(events, Failure):
        return events
    earlier = replaceable(events, message_id)
    if earlier is None:
        return refusal("changed_since_shown", NOT_NOW)
    row = await _row(context, params, session, earlier, live_path(events))
    if not isinstance(row, Inbound):
        return row
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    if not service.safe:
        kept = row.private or row.on_this_mac
        why = await why_it_ends(context, kept, session.model, _starts)
        if isinstance(why, Failure):
            return why
        if why is not None:
            return refusal(why.reason, _WORDS[why.reason])
    result = records.SessionSendReturns(
        message=inbound_event_id(MAC_CHANNEL, params.request_id),
        kept=service.safe,
        at_pos=0,
    )
    saved = Saved(ActChange(accept=(row,)), result)
    return Plan(saved, state="", session_id=session.id)


async def _must_go_first(context: LinkContext, session_id: str) -> bool | Failure:
    # A job's brief that waits would be stopped by the changed message, and
    # another changed message has not taken its place yet.
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    return any(
        row.inbound.conversation == session_id
        and not row.taken_back
        and (row.inbound.channel == JOBS_CHANNEL or row.inbound.replaces is not None)
        for row in pending
    )


async def _row(
    context: LinkContext,
    params: records.SessionSendParams,
    session: records.Session,
    earlier: Replaceable,
    path: Sequence[Event],
) -> Inbound | Refusal | Failure:
    payload = earlier.message.payload
    reach = await reach_of_new(
        context, session.model, params.send_out, session.private or earlier.on_this_mac
    )
    if isinstance(reach, Failure):
        return reach
    added = await attached(
        context, params.images, params.files, params.links, reach, payload
    )
    if isinstance(added, Refusal | Failure):
        return added
    unlinkable = links_itself(added.links, session)
    if unlinkable is not None:
        return unlinkable
    before = [event for event in path if event.seq < earlier.message.seq]
    newer = await newer_turns(context, before, reach.kept, added.links)
    if isinstance(newer, Failure):
        return newer
    row = mac_message(
        params.request_id,
        session.id,
        reach.kept,
        params.text,
        params.skill,
        utc_text(context.clock.now()),
        added,
    )
    row = replace(
        row,
        about=about_of(payload),
        on_this_mac=earlier.on_this_mac,
        replaces=earlier.message.event_id,
        newer=newer,
    )
    return unfit(row, context.own.get(ChatParts).max_record_bytes) or row


async def _starts() -> bool:
    # A changed message always starts a run of its own.
    return True
