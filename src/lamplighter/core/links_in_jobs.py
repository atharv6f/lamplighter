"""Which links a job's setup sets, so the job's writer saves them with it."""

from lamplighter.core.connector_grant import server_of
from lamplighter.ports import HowLinked, LinksSet, ScheduledJob, ThingName, thing_name

_HOW_A_JOB_IS_LINKED: tuple[HowLinked, ...] = (
    "set_up_in",
    "works_by",
    "with",
    "keeps",
)


def links_of_job(job: ScheduledJob, at: str) -> tuple[LinksSet, ...]:
    """Give every link the job has from `at` on: its chat, skill, accounts and page.

    Each kind is given also when the job has none of it, so that one it had
    before goes.
    """
    accounts = sorted({server_of(tool) for tool in job.connector_tools})
    targets = (
        () if job.from_chat is None else (thing_name("chat", job.from_chat),),
        () if job.skill is None else (thing_name("skill", job.skill),),
        tuple(thing_name("account", account) for account in accounts),
        () if job.keeps is None else (thing_name("artifact", job.keeps),),
    )
    return tuple(
        LinksSet(ThingName("job", job.id), how, _that_are_names(found), at)
        for how, found in zip(_HOW_A_JOB_IS_LINKED, targets, strict=True)
    )


def _that_are_names(found: tuple[ThingName | None, ...]) -> tuple[ThingName, ...]:
    return tuple(name for name in found if name is not None)
