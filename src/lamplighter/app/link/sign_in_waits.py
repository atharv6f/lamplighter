"""What waits now for you to sign in to an account again, by account."""

from collections import defaultdict
from collections.abc import Mapping, Sequence

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import job_of
from lamplighter.core.link import SessionFold
from lamplighter.ports import Failure, OccurrenceRow, awaited_account
from lamplighter.ports.owner_records import HeldUp, JobName


async def held_up_by_sign_ins(
    context: LinkContext,
) -> Mapping[str, tuple[HeldUp, ...]] | Failure:
    """Give each account's waiting chats and jobs, the longest wait first.

    A run that waits is read from its session as the feed has folded it, so
    this reads no session again. A job that has not started has no session
    yet, so it is read from the ledger.
    """
    infos = await context.log.sessions("unfinished")
    if isinstance(infos, Failure):
        return infos
    found: defaultdict[str, list[HeldUp]] = defaultdict(list)
    for info in infos:
        fold = await context.feed.fold_of(info.session_id)
        if isinstance(fold, Failure):
            return fold
        for account, held in _run_held_up(fold):
            found[account].append(held)
    rows = await _due_rows(context)
    if isinstance(rows, Failure):
        return rows
    begun = {info.session_id for info in infos}
    for row in rows:
        account = awaited_account(row)
        if account is not None and row.session_id not in begun:
            found[account].append(_job_held_up(row))
    return {
        account: tuple(sorted(waits, key=lambda held: held.since))
        for account, waits in found.items()
    }


def _run_held_up(fold: SessionFold) -> Sequence[tuple[str, HeldUp]]:
    session = fold.session
    if session is None or session.sign_in_wait is None:
        return ()
    wait = session.sign_in_wait
    held = HeldUp(session=session.id, job=session.job, since=wait.since)
    return [(account, held) for account in wait.accounts]


async def _due_rows(context: LinkContext) -> Sequence[OccurrenceRow] | Failure:
    jobs = context.own.find(JobsParts)
    # A link with no jobs, such as a test's, has no job that waits.
    return () if jobs is None else await jobs.ledger.unsettled()


def _job_held_up(row: OccurrenceRow) -> HeldUp:
    job = job_of(row)[0]
    name = JobName(job=row.job_id, private=job.private, rehearsal=False)
    return HeldUp(job=name, since=row.due_at)
