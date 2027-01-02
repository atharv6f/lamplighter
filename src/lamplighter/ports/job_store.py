"""The port that keeps your jobs: how each is set up, and where it stands."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.scheduled_job import ScheduledJob, Standing
from lamplighter.ports.thing_change import ChangedBy


@dataclass(frozen=True, slots=True)
class SavedJob:
    """One job as the store holds it. `standing` is None until a run wrote one."""

    job: ScheduledJob
    made_at: str
    standing: Standing | None = None


@dataclass(frozen=True, slots=True)
class JobPut:
    """A setup to save. `was` is the hash of the one it replaces, None for a new job.

    `by` is who decided it.
    """

    job: ScheduledJob
    was: str | None
    by: ChangedBy


@dataclass(frozen=True, slots=True)
class JobRemoval:
    """A job to take away, by its id, and who decided it.

    `page` is the id of the page or sheet that goes with it, or None. It is kept
    with the deleted job, so bringing that back brings the page back too.
    """

    job_id: str
    by: ChangedBy
    page: str | None = None


class JobStore(Protocol):
    """Every job, each with its setup and where it stands.

    Callers can rely on this:
    - `all` gives every job, the one set up first coming first. A row that
      does not read as a job is a `fatal` failure, and not a job left out.
    - `put` saves a setup if the saved one still has the hash `was`. When it
      has another, or the job is gone, it gives `conflict` with
      `detail["check"]` `job_unchanged`. A new job whose id a job has or
      had, or a run was ever due for, is `conflict` with `job_id_unused`.
      Neither writes anything. Where the job stands is left as it is.
    - A setup is saved together with its links to its chat, its skill and
      its accounts, and with a line in the list of changes that holds the
      fields that changed. A setup that is as it was adds no line.
    - `stand` saves where a job stands. One of a run due earlier than the
      saved one's changes nothing, and neither does one for a job that is
      gone.
    - `keep_here` marks a job as kept on this Mac, once a run of it is to be.
      It is no decision of yours, so it adds no line to the list of changes.
      One you said to send out at `sent_out_at` is marked only for a run
      claimed after that. A job that is kept already, or is gone, is left.
    - `used_ids` gives every id that a job has or had, or that a run was
      ever due for.
    - A setup or a standing that breaks a rule of its form is
      `invalid_input`, and nothing is written.
    - Each call that writes is one transaction, forced to the drive before
      it returns.
    - An expected failure is returned, never raised.
    """

    async def all(self) -> tuple[SavedJob, ...] | Failure:
        """Give every job, oldest first, but no check whose chat is deleted."""
        ...

    async def put(self, put: JobPut, at: str) -> None | Failure:
        """Save a setup as decided at `at`."""
        ...

    async def stand(self, job_id: str, standing: Standing) -> None | Failure:
        """Save where a job stands, as one of its runs wrote it."""
        ...

    async def keep_here(self, job_id: str, claimed_at: str) -> None | Failure:
        """Mark the job as kept on this Mac, for a run of it claimed at `claimed_at`."""
        ...

    async def used_ids(self) -> frozenset[str] | Failure:
        """Give every id a job has or had, or that a run was ever due for."""
        ...


def job_with_id(jobs: Sequence[ScheduledJob], job_id: str) -> ScheduledJob | None:
    """Give the job of this id, or None."""
    return next((job for job in jobs if job.id == job_id), None)
