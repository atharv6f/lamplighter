"""A rehearsal of a job you ask for over the owner link: one run that changes nothing.

The act saves the rehearsal's brief in the inbox with its long work, in
one transaction. The workers carry the rehearsal on as any session: its
run takes the config in use and reads the web and the job's accounts as
the job would, and the policy skips every change. The work waits for the
run's end and gives what it showed. No ledger row is written: a rehearsal
is not a run of the job.
"""

from collections.abc import Mapping

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link.act_runner import ActRow, Plan, Started
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.job_rehearsing import (
    JobRehearsing,
    cap_reached,
    no_local_model,
)
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.rehearsal_wait import rehearsal_shown
from lamplighter.core import (
    facts_of,
    owner_rehearsal_inbound,
)
from lamplighter.ports import (
    ActChange,
    Failure,
    OccurrenceRow,
)
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import JobRehearseParams

NO_SUCH_JOB = "No job in force has that id."
LOCAL_MODEL_DOWN = (
    "This job is private, so its rehearsal runs only on a model of this Mac,"
    " and none is up."
)
SKILL_GONE = (
    "The skill {} this job works by is not in use. Put it back, or change the job."
)
JOB_GONE = "The job left the jobs in force before its rehearsal started."


async def job_rehearse(
    context: LinkContext, params: JobRehearseParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a rehearsal of the job in force, on the config in use.

    It is refused with `cap_reached` once half the day's dollars are spent and
    it would begin on a paid model, since it ends there, with `no_such` when
    the job's skill is not in use, and with `local_model_down` for a private
    job when no model of this Mac is up.
    """
    parts = context.own.get(JobsParts)
    rehearsing = context.own.get(JobRehearsing)
    in_force = parts.reading().in_force
    jobs = in_force.jobs if in_force is not None else ()
    job = next((one for one in jobs if one.id == params.job), None)
    if in_force is None or job is None:
        return refusal("no_such", NO_SUCH_JOB)
    cannot = await cap_reached(context, rehearsing, job.private)
    if cannot is None and job.skill is not None:
        cannot = await _skill_gone(rehearsing, job.skill)
    if cannot is None and job.private:
        cannot = await no_local_model(rehearsing, LOCAL_MODEL_DOWN)
    if cannot is not None:
        return cannot
    second = context.clock.now().replace(microsecond=0)
    hashes = check_hashes(parts.folder, in_force, file_bytes)
    row = facts_of(job, in_force, hashes, second).rehearsed(second)
    brief = owner_rehearsal_inbound(row)

    async def work(progress: Progress) -> JsonValue | Refusal | Failure:
        return await _rehearsed(context, rehearsing, row, progress)

    return Plan(Started(work, ActChange(accept=(brief,))), state=row.key)


async def _skill_gone(
    rehearsing: JobRehearsing, skill: str
) -> Refusal | Failure | None:
    # The job's own runs are refused without it, so a rehearsal that went on
    # would show what the job never does.
    names = await rehearsing.skills()
    if isinstance(names, Failure):
        return names
    if names is not None and skill in names:
        return None
    return refusal("no_such", SKILL_GONE.format(skill))


async def _rehearsed(
    context: LinkContext,
    rehearsing: JobRehearsing,
    row: OccurrenceRow,
    progress: Progress,
) -> JsonValue | Refusal | Failure:
    brief = owner_rehearsal_inbound(row)
    return await rehearsal_shown(context, rehearsing, brief, JOB_GONE, progress)


ACTS: Mapping[str, ActRow] = {"job.rehearse": ActRow(handler=job_rehearse)}
