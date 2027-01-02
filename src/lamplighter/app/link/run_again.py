"""`run.again`: a run done again, as a new run. The old run stays in the record.

A chat's run is its last message sent again in its session, as an inbox
row on `mac`, so the lanes start its run as they start any other. A
job's run is a run by hand of the job as it is now, as `job.run_now`
saves one, which the tick starts in a session of its own. A run your
reply started in a job's session is a chat's run.
"""

import dataclasses

from lamplighter.app.link.act_runner import Plan, Saved
from lamplighter.app.link.by_hand_rows import run_by_hand
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.kept_here import reach_of_new
from lamplighter.app.link.mac_rows import as_set, mac_message, unfit, why_it_ends
from lamplighter.app.link.quiet_lanes import going_on
from lamplighter.core import job_of
from lamplighter.core.link import SessionFold
from lamplighter.core.session_files import files_of
from lamplighter.core.session_images import own_images
from lamplighter.core.session_links import links_of
from lamplighter.core.user_message import about_of, picked_in
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    ActChange,
    Event,
    Failure,
    Inbound,
    OccurrenceRow,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

NO_RUN = "No run has that id."
NO_MESSAGE = "The run has no message to send again."
NOT_YOURS = "Only a run of a session you talk to can be run again."
REHEARSAL = "A rehearsal is not run again: rehearse the job instead."
# The refusals' own words: unlike a message sent, nothing is saved.
CAP_REACHED = (
    "Today's limit is reached, so the run did not start. Run it again once the"
    " limit allows, or with only the model on this Mac."
)
LOCAL_MODEL_DOWN = (
    "The model on this Mac is not answering, so the run did not start. Run it"
    " again once the model answers."
)
_WORDS = {"cap_reached": CAP_REACHED, "local_model_down": LOCAL_MODEL_DOWN}
# The sessions a message of yours can start a run in.
_YOURS = ("chat", "coding", "review", "job")


async def run_again(
    context: LinkContext, params: records.RunAgainParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of a run's newest message again, in the run's session.

    Expected refusals: `no_such` for a run that is not saved or has no
    message, or a job's run whose job is gone, `bad_request` for
    a run of a session you do not talk to or of a rehearsal, and, for a
    chat, `work_going_on` while the session has a run open, which the
    message would join instead of starting its own. At the cap, or with
    the model on this Mac down when the run must stay on it, the act is
    refused and nothing is saved.
    """
    del client
    session_id = await context.log.session_of_run(params.run)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("no_such", NO_RUN)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    session = fold.session
    if session is None:
        return refusal("no_such", NO_RUN)
    if session.session_kind != "job":
        return await _your_run_again(context, params, fold, session)
    yours = await _is_yours(context, session.id, params.run)
    if isinstance(yours, Failure):
        return yours
    if yours:
        return await _your_run_again(context, params, fold, session)
    return await _job_again(context, params, session.job)


async def _is_yours(
    context: LinkContext, session_id: str, run_id: str
) -> bool | Failure:
    # Whether a message of yours started the run, as its first event says.
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    return any(
        event.type == RUN_STARTED
        and event.run_id == run_id
        and event.payload.get("trigger") == "message"
        for event in events
    )


async def _your_run_again(
    context: LinkContext,
    params: records.RunAgainParams,
    fold: SessionFold,
    session: records.Session,
) -> Plan | Refusal | Failure:
    # The run's newest message, as a new row. It stays on this Mac when
    # asked, or when its session is kept there.
    if session.session_kind not in _YOURS:
        return refusal("bad_request", NOT_YOURS)
    if fold.run is not None and fold.run.state != "ended":
        return await going_on(context, (session.id,), session.id)
    message = await _newest_message(context, session.id, params.run)
    if not isinstance(message, Event):
        return message
    on_this_mac = params.on_this_mac is True
    now = utc_text(context.clock.now())
    reach = await reach_of_new(context, session.model, None, session.kept_here)
    if isinstance(reach, Failure):
        return reach
    row = _row(params.request_id, session, reach.kept, message, on_this_mac, now)
    problem = unfit(row, context.own.get(ChatParts).max_record_bytes)
    if problem is not None:
        return problem
    why = await why_it_ends(context, reach.kept or on_this_mac, session.model, _starts)
    if isinstance(why, Failure):
        return why
    if why is not None:
        return refusal(why.reason, _WORDS[why.reason])
    result = records.RunAgainReturns(session=session.id, at_pos=0)
    return Plan(
        Saved(ActChange(accept=(row,)), result), state="", session_id=session.id
    )


async def _job_again(
    context: LinkContext, params: records.RunAgainParams, job: records.JobName | None
) -> Plan | Refusal | Failure:
    # A run by hand of the job as it is now, due at this second or the
    # next free one, with no hold: a run of the job that goes on does not
    # stop another, which waits for a lane in its own session.
    if job is None:
        return refusal("no_such", NO_RUN)
    if job.rehearsal:
        return refusal("bad_request", REHEARSAL)
    row = await run_by_hand(context, job.job, context.clock.now())
    if not isinstance(row, OccurrenceRow):
        return row
    # The job as it is now says whether its run is kept here.
    on_this_mac = params.on_this_mac is True
    now_is = job_of(row)
    why = await why_it_ends(
        context, now_is.kept_here or on_this_mac, now_is.model, _starts
    )
    if isinstance(why, Failure):
        return why
    if why is not None:
        return refusal(why.reason, _WORDS[why.reason])
    if row.session_id is None:
        raise ValueError(f"a row by hand of {job.job} names no session")
    kept = dataclasses.replace(row, on_this_mac=on_this_mac)
    result = records.RunAgainReturns(session=row.session_id, at_pos=0)
    return Plan(Saved(ActChange(ledger_row=kept), result), state=row.key)


async def _newest_message(
    context: LinkContext, session_id: str, run_id: str
) -> Event | Refusal | Failure:
    events = await context.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    said = [e for e in events if e.type == USER_MESSAGE and e.run_id == run_id]
    return said[-1] if said else refusal("no_such", NO_MESSAGE)


def _row(
    request_id: str,
    session: records.Session,
    kept: bool,
    message: Event,
    on_this_mac: bool,
    now: str,
) -> Inbound:
    # Outside text sent again is still not your own words, nor is an answer
    # you only pressed.
    payload = message.payload
    answers = payload.get("answers")
    text, skill = payload.get("text"), payload.get("skill")
    row = mac_message(
        request_id,
        session.id,
        kept,
        text if isinstance(text, str) else "",
        skill if isinstance(skill, str) else None,
        now,
        as_set(session),
    )
    return dataclasses.replace(
        row,
        images=own_images(payload),
        files=files_of(payload),
        links=links_of(payload),
        outside=payload.get("outside") is True,
        on_this_mac=on_this_mac,
        about=about_of(payload),
        answers=answers if isinstance(answers, str) else None,
        picked=picked_in(payload),
    )


async def _starts() -> bool:
    # The session has no run open, so the row starts one.
    return True
