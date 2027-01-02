"""What your chats and jobs do once an app they asked for is connected.

A chat that asked has ended its run, so it is sent a message that says the app
is there, and that starts the next run. A job went on without the app, so it is
given the account you connected for it and runs once more. An approval in the
app does both in one save, and the service looks again as it starts, so one that
a kill cut short still carries the chats on.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import replace

from lamplighter.app.connector_approval import ApprovedCopy
from lamplighter.app.link.attention_sessions import counted_now
from lamplighter.app.link.by_hand_rows import row_by_hand
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.mac_rows import as_set, mac_message
from lamplighter.app.link.saved_job import saved_job
from lamplighter.app.link.wire_connectors import ConnectorParts
from lamplighter.core import sets_for
from lamplighter.core.connect_app import connected_text
from lamplighter.core.connector_grant import accounts_in
from lamplighter.core.job_state import job_state
from lamplighter.core.link import job_app_entries
from lamplighter.ports import (
    ActChange,
    ArrivedMail,
    ByYou,
    Failure,
    Inbound,
    JobPut,
    JsonObject,
    OccurrenceState,
    RowsQuery,
    SavedJob,
    ScheduledJob,
    job_hash,
    job_json,
    utc_text,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import AttentionEntry

_EITHER = (False, True)
# Every state of a job's row but those of one that never ran.
_HAD_A_RUN: tuple[OccurrenceState, ...] = (
    "running",
    "waiting",
    "ok",
    "failed",
    "delivery_failed",
    "expired",
)
JOB_CHANGED = "The job changed since you saw it. Look again."


async def apps_jobs_need(context: LinkContext) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for each app that a job which is on asked for and has not."""
    parts, connectors = context.own.find(JobsParts), context.own.find(ConnectorParts)
    # A link with no jobs or no connectors, such as a test's, has nothing to offer.
    if parts is None or connectors is None:
        return ()
    saved = await parts.saved.all()
    if isinstance(saved, Failure):
        return saved
    now = context.clock.now()
    on = {each.job.id: each.job for each in saved if job_state(each.job, now) == "on"}
    folds = await counted_now(context)
    if isinstance(folds, Failure):
        return folds
    return tuple(
        _with_account(entry, connectors, on) for entry in job_app_entries(folds, on)
    )


async def chats_carried_on(context: LinkContext) -> tuple[Inbound, ...] | Failure:
    """Give the message of each chat whose app was connected since it asked.

    Its id is worked out from the ask, so the same one is never saved twice. A chat
    whose answer waits already is left alone.
    """
    connectors = context.own.get(ConnectorParts)
    if not connectors.given():
        return ()
    approved = {
        kept_here: _approved_since(connectors, kept_here) for kept_here in _EITHER
    }
    folds, pending = await counted_now(context), await context.inbox.pending()
    if isinstance(folds, Failure):
        return folds
    if isinstance(pending, Failure):
        return pending
    answered = {row.inbound.answers for row in pending if not row.taken_back}
    now = utc_text(context.clock.now())
    rows: list[Inbound] = []
    for fold in folds:
        choice, session = fold.choice, fold.session
        if choice is None or choice.app is None or session is None:
            continue
        since = approved[session.kept_here].get(choice.app.service, "")
        if choice.id in answered or since <= choice.at:
            continue
        name = "connected-" + hashlib.sha256(choice.id.encode("utf-8")).hexdigest()
        text = connected_text(choice.app.title)
        row = mac_message(
            name, session.id, session.kept_here, text, None, now, as_set(session)
        )
        rows.append(replace(row, answers=choice.id))
    return tuple(rows)


async def account_given(
    context: LinkContext, job_id: str, server: str, client: str
) -> ActChange | Refusal | Failure:
    """Give the change that lets a job use an account, and has it run now.

    The job gets each tool of the account that you didn't answer with never. A run
    of it that is going on stays without them, and the new one waits its turn. A
    job that is paused or over keeps them for later and doesn't run. With no such
    tool, nothing changes.
    """
    jobs, connectors = context.own.get(JobsParts), context.own.get(ConnectorParts)
    found = await saved_job(jobs, job_id)
    if not isinstance(found, SavedJob):
        return found
    before = found.job
    tools = tools_for_job(connectors, before, server)
    if not tools:
        return ActChange()
    service = next(
        each.whose.service for each in connectors.given() if each.server == server
    )
    after = replace(
        before,
        connector_tools=tuple(sorted({*before.connector_tools, *tools})),
        without=tuple(app for app in before.without if app != service),
    )
    put = JobPut(after, job_hash(job_json(before)), ByYou(client))
    now = context.clock.now()
    if job_state(after, now) != "on":
        return ActChange(put_job=put)
    row = await row_by_hand(context, after, now)
    if isinstance(row, Failure):
        return row
    mail = await _mail_of_the_last_run(jobs, job_id)
    if isinstance(mail, Failure):
        return mail
    return ActChange(put_job=put, ledger_row=replace(row, mail=mail))


async def wake_the_work(
    context: LinkContext, params: object, answer: JsonObject
) -> JsonObject:
    """Wake the lanes for the chats that carry on, and tell the watches one waits."""
    del params
    chats = context.own.find(ChatParts)
    # A link with no chats of its own, such as a test's, has no lane to wake.
    if chats is not None:
        chats.wake_lanes()
    context.signals.waiting_changed()
    return answer


def tools_for_job(
    connectors: ConnectorParts, job: ScheduledJob, server: str
) -> tuple[str, ...]:
    """Give the tools of an account that a job may be given, or none.

    None too for an account only for models on this Mac, unless the job is kept here.
    """
    return tuple(
        tool
        for each in sets_for(connectors.given(), job.kept_here)
        if each.server == server
        for tool in each.tools
    )


async def _mail_of_the_last_run(
    jobs: JobsParts, job_id: str
) -> tuple[ArrivedMail, ...] | Failure:
    # A run that new email started asked for the app because of that email, so the
    # run that carries on has it too, and asks before web reads as that one did.
    rows = await jobs.ledger.page(RowsQuery(job_id=job_id, states=_HAD_A_RUN, limit=1))
    if isinstance(rows, Failure):
        return rows
    return rows[0].mail if rows else ()


def _with_account(
    entry: AttentionEntry, connectors: ConnectorParts, jobs: Mapping[str, ScheduledJob]
) -> AttentionEntry:
    # Names the account of the app that is connected already: its main one first.
    assert entry.job is not None and entry.app is not None, "a job asked for an app"
    usable = accounts_in(sets_for(connectors.given(), jobs[entry.job].kept_here))
    theirs = [each.id for each in usable if each.service == entry.app.service]
    return replace(entry, app=replace(entry.app, server=theirs[0] if theirs else None))


def _approved_since(connectors: ConnectorParts, kept_here: bool) -> Mapping[str, str]:
    # When an account of each app was last approved, for those a run may use now.
    usable = {each.server for each in sets_for(connectors.given(), kept_here)}
    found: dict[str, str] = {}
    for files in connectors.accounts():
        if files.server in usable and isinstance(files.copy, ApprovedCopy):
            service = files.account.service
            found[service] = max(found.get(service, ""), files.copy.approved_at)
    return found
