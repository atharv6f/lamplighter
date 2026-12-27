"""What the tools that look up, change and run your jobs from a chat are built from."""

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.ports import (
    Asker,
    Clock,
    CodeRepos,
    EventLog,
    Failure,
    JobLedger,
    JobsFile,
    ScheduledJob,
    ToolResult,
    may_know,
    read_jobs_file,
)

FILE_PROBLEM = (
    "jobs.toml has a problem, so its jobs can't be read until it is fixed."
    " The person can see it on the Jobs page."
)
NO_JOBS = "No job is set up."
NO_SUCH_SKILL = "No skill named {name} is in use. The ones in use: {others}."
SOME_PRIVATE = (
    "Private jobs are left out here. The person can ask about those in a private chat."
)


@dataclass(frozen=True)
class JobToolsParts:
    """What the job tools of one kind of chat read and write.

    `folder` is the store's, which holds the jobs file, and `limits` are the
    ones the file is read with. `account_tools(private)` gives the names of
    the tools of each account connected now, by what a private chat, or any
    other, calls the account. `skill_problem`
    says why no job can work by a skill, or None when one can. `asker` is
    the kind of run the chat has, which says whether it may know of a private
    job.
    """

    folder: Path
    repos: CodeRepos
    ledger: JobLedger
    log: EventLog
    clock: Clock
    account_tools: Callable[[bool], Mapping[str, Sequence[str]]]
    skill_problem: Callable[[str], Awaitable[str | Failure | None]]
    asker: Asker

    def accounts(self) -> Mapping[str, Sequence[str]]:
        """Give the tools of each account this chat may give a job, by its name."""
        return self.account_tools(self.asker != "run")

    def may_see(self, job: ScheduledJob) -> bool:
        """Say whether this chat may know of the job."""
        return may_know(self.asker, job.private)


def jobs_now(parts: JobToolsParts) -> JobsFile | ToolResult | Failure:
    """Give the jobs file as it reads now, or the result that says why it can't.

    The file's own problem may name a private job, so it isn't repeated.
    """
    data = file_bytes(parts.folder / JOBS_FILE)
    if isinstance(data, OSError):
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"jobs.toml could not be read: {data.strerror}.",
            source="jobs.toml",
        )
    if data is None:
        return ToolResult(NO_JOBS, is_error=False, effect="none", clean=True)
    read = read_jobs_file(data, parts.repos)
    return refused(FILE_PROBLEM) if isinstance(read, Failure) else read


def job_named(parts: JobToolsParts, jobs: JobsFile, job_id: str) -> ScheduledJob | None:
    """Give the job of that id if this chat may know of it, or None."""
    return next(
        (job for job in jobs.jobs if job.id == job_id and parts.may_see(job)), None
    )


def no_such_job(parts: JobToolsParts, jobs: JobsFile, job_id: str) -> ToolResult:
    """Refuse an id no job this chat may see has, and name those it may.

    A private job is told of as one with no such id, so an ordinary chat can't
    find out which private jobs there are by asking for each.
    """
    seen = [job.id for job in jobs.jobs if parts.may_see(job)]
    text = f"No job has the id {job_id}. The ids: {', '.join(seen) or 'none'}."
    return refused(text + left_out_words(parts, jobs))


def skill_not_in_use(name: str, in_use: Collection[str]) -> str | None:
    """Say why no job can work by the skill of that name, or None when it's in use."""
    if name in in_use:
        return None
    return NO_SUCH_SKILL.format(name=name, others=", ".join(sorted(in_use)) or "none")


def left_out_words(parts: JobToolsParts, jobs: JobsFile) -> str:
    """Give the sentence that says private jobs are left out, or nothing."""
    return "" if all(map(parts.may_see, jobs.jobs)) else f" {SOME_PRIVATE}"


def refused(text: str) -> ToolResult:
    """Give the result of a call that changed nothing, in the harness's own words."""
    return ToolResult(text, is_error=True, effect="none", clean=True)
