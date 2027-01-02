"""What the tools that look up, change and run your jobs from a chat are built from."""

import dataclasses
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.send_places import FindPlaces
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import (
    ArtifactHead,
    Asker,
    Clock,
    EventLog,
    Failure,
    JobLedger,
    JobStore,
    LeftOut,
    ScheduledJob,
    ToolResult,
    job_with_id,
    may_know,
)

NO_SUCH_SKILL = "No skill named {name} is in use. The ones in use: {others}."

type PageToKeep = Callable[[str, bool], Awaitable[ArtifactHead | str | Failure]]


@dataclass(frozen=True)
class JobToolsParts:
    """What the job tools of one kind of chat read and write.

    `folder` is the store's, which holds the checks folder. `saved` keeps the jobs.
    `account_tools(kept_here)` gives the names of the tools of each account that a job
    kept on this Mac may use, or any other, by what the account is called there.
    `skill_problem(name, kept_here)` says why no job can work by a skill, or None when
    one can, for a job kept on this Mac or any other. `page_to_keep(id, kept_here)`
    gives the artifact that a job is to keep up to date, or says why it can't. `places`
    looks up the places a job may send to by itself. `asker` is the kind of run the chat
    has, which says whether it may know of a job kept on this Mac. `starts_here(model)`
    says whether a job with this model of its own, or None for your main one, starts on
    a model on this Mac now. `models` gives the models a job can be given.
    `phone_paired()` says whether a phone is there to get a reply.
    """

    folder: Path
    saved: JobStore
    ledger: JobLedger
    log: EventLog
    clock: Clock
    account_tools: Callable[[bool], Mapping[str, Sequence[str]]]
    skill_problem: Callable[[str, bool], Awaitable[str | Failure | None]]
    page_to_keep: PageToKeep
    places: FindPlaces
    asker: Asker
    starts_here: Callable[[str | None], Awaitable[bool | Failure]]
    models: Callable[[], Awaitable[Sequence[NamedModel] | Failure]]
    phone_paired: Callable[[], bool]

    def may_see(self, job: ScheduledJob) -> bool:
        """Say whether this chat may know of the job."""
        return may_know(self.asker, job.kept_here)

    async def model_shown(self, job: ScheduledJob) -> str:
        """Give what the app calls the job's model, so that a reply calls it so too."""
        model = job.model
        if model is None:
            # One kept here goes on here, whatever the main model is.
            return "a model on this Mac" if job.kept_here else "the main model"
        models = await self.models()
        named = () if isinstance(models, Failure) else models
        return next((each.shown for each in named if each.name == model), model)

    def left_out(self, jobs: Sequence[ScheduledJob]) -> tuple[LeftOut, ...]:
        """Give those of `jobs` this chat may not know of, to show you."""
        hidden = (job for job in jobs if not self.may_see(job))
        return tuple(LeftOut("job", job.id, job.name) for job in hidden)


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

    A job kept on this Mac is told of as one with no such id, so the model can't
    find out which there are by asking for each. You are shown that it was
    left out.
    """
    seen = [job.id for job in jobs if parts.may_see(job)]
    text = f"No job has the id {job_id}. The ids: {', '.join(seen) or 'none'}."
    named = job_with_id(jobs, job_id)
    left_out = () if named is None else parts.left_out([named])
    return dataclasses.replace(refused(text), left_out=left_out)


def skill_not_in_use(name: str, in_use: Collection[str]) -> str | None:
    """Say why no job can work by the skill of that name, or None when it's in use."""
    if name in in_use:
        return None
    return NO_SUCH_SKILL.format(name=name, others=", ".join(sorted(in_use)) or "none")


def refused(text: str) -> ToolResult:
    """Give the result of a call that changed nothing, in the harness's own words."""
    return ToolResult(text, is_error=True, effect="none", clean=True)
