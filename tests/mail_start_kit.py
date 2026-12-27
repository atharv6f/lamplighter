"""A made-up job that new email starts, for the tests of what does that."""

import dataclasses

from lamplighter.ports import OnEmail, ScheduledJob, Start
from tests.schedule_kit import job

# A made-up tool of the account that the job reads its mail with.
READ_MAIL = "gmail__get_message"


def mail_job(
    job_id: str = "post-room",
    accounts: tuple[str, ...] = ("gmail",),
    senders: tuple[str, ...] = (),
    also: tuple[Start, ...] = (),
) -> ScheduledJob:
    """Give a job started by new email in each account, and by `also`."""
    return dataclasses.replace(
        job(job_id),
        starts=(*also, *(OnEmail(account, senders) for account in accounts)),
        connector_tools=tuple(f"{account}__get_message" for account in accounts),
    )
