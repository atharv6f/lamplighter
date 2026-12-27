"""Which links a job's setup sets, so the job's writer saves them with it."""

from lamplighter.core.connector_grant import server_of
from lamplighter.ports import HowLinked, LinksSet, ScheduledJob, ThingName, thing_name

_HOW_A_JOB_IS_LINKED: tuple[HowLinked, ...] = ("set_up_in", "works_by", "with")


def links_of_job(job: ScheduledJob, at: str) -> tuple[LinksSet, ...]:
    """Give every link the job has from `at` on: its chat, its skill, its accounts.

    Each kind is given also when the job has none of it, so that one it had
    before goes.
    """
    accounts = sorted({server_of(tool) for tool in job.connector_tools})
    targets = (
        () if job.from_chat is None else (thing_name("chat", job.from_chat),),
        () if job.skill is None else (thing_name("skill", job.skill),),
        tuple(thing_name("account", account) for account in accounts),
    )
    return tuple(
        LinksSet(ThingName("job", job.id), how, _that_are_names(found), at)
        for how, found in zip(_HOW_A_JOB_IS_LINKED, targets, strict=True)
    )


def no_links_of_job(job_id: str, at: str) -> tuple[LinksSet, ...]:
    """Give what takes every link off a job that is removed."""
    job = ThingName("job", job_id)
    return tuple(LinksSet(job, how, (), at) for how in _HOW_A_JOB_IS_LINKED)


def _that_are_names(found: tuple[ThingName | None, ...]) -> tuple[ThingName, ...]:
    return tuple(name for name in found if name is not None)
