"""What the tools that look up, change and run your jobs from a chat are built from."""

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import (
    Clock,
    EventLog,
    Failure,
    JobLedger,
    JobStore,
    ScheduledJob,
    ToolResult,
    job_with_id,
)

NO_SUCH_SKILL = "No skill named {name} is in use. The ones in use: {others}."
SOME_PRIVATE = (
    "Private jobs are left out here. The person can ask about those in a private chat."
)


def not_private(job: ScheduledJob) -> bool:
    """Say whether a job may be seen by a chat whose model may be off this Mac."""
    return not job.private


def any_job(job: ScheduledJob) -> bool:
    """Let every job through, a private one too."""
    del job
    return True


@dataclass(frozen=True)
class JobToolsParts:
    """What the job tools of one kind of chat read and write.

    `folder` is the store's, which holds the checks folder. `saved` keeps the
    jobs. `account_tools` gives the names of the tools
    of each account connected now, by the account's name. `skill_problem`
    says why no job can work by a skill, or None when one can. `may_see` says
    whether this chat may know of a job: `not_private` for an ordinary chat,
    whose model may be off this Mac, and `any_job` for a private one.
    """

    folder: Path
    saved: JobStore
    ledger: JobLedger
    log: EventLog
    clock: Clock
    account_tools: Callable[[], Mapping[str, Sequence[str]]]
    skill_problem: Callable[[str], Awaitable[str | Failure | None]]
    may_see: Callable[[ScheduledJob], bool]


def job_named(
    parts: JobToolsParts, jobs: Sequence[ScheduledJob], job_id: str
) -> ScheduledJob | None:
    """Give the job of that id if this chat may know of it, or None."""
    job = job_with_id(jobs, job_id)
    return None if job is None or not parts.may_see(job) else job


def no_such_job(
    parts: JobToolsParts, jobs: Sequence[ScheduledJob], job_id: str
) -> ToolResult:
    """Refuse an id no job this chat may see has, and name those it may.

    A private job is told of as one with no such id, so an ordinary chat can't
    find out which private jobs there are by asking for each.
    """
    seen = [job.id for job in jobs if parts.may_see(job)]
    text = f"No job has the id {job_id}. The ids: {', '.join(seen) or 'none'}."
    return refused(text + left_out_words(parts, jobs))


def skill_not_in_use(name: str, in_use: Collection[str]) -> str | None:
    """Say why no job can work by the skill of that name, or None when it's in use."""
    if name in in_use:
        return None
    return NO_SUCH_SKILL.format(name=name, others=", ".join(sorted(in_use)) or "none")


def left_out_words(parts: JobToolsParts, jobs: Sequence[ScheduledJob]) -> str:
    """Give the sentence that says private jobs are left out, or nothing."""
    return "" if all(map(parts.may_see, jobs)) else f" {SOME_PRIVATE}"


def refused(text: str) -> ToolResult:
    """Give the result of a call that changed nothing, in the harness's own words."""
    return ToolResult(text, is_error=True, effect="none", clean=True)
