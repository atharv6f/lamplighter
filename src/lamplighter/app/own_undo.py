"""The undo of a skill or a job that a chat changed: puts back what it was.

It holds only while the skill or the job is still what the change made it. One that
was changed again since is left alone, so a later change of yours is never lost.
"""

import dataclasses
from collections.abc import Callable

from lamplighter.app.draft_in_use import VersionStores, put_in_use
from lamplighter.app.own_files import SKILL_FILE
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.app.skill_draft import (
    remove_skill_files,
    skill_files,
    with_skill_text,
    without_skill,
)
from lamplighter.app.skill_history import skill_rev, skill_texts
from lamplighter.app.skill_writes import (
    Before,
    SkillWrite,
    before_now,
    write_and_use,
)
from lamplighter.core.job_change import never_runs
from lamplighter.core.undo_step import NO_CONNECTORS
from lamplighter.ports import (
    ByYou,
    Clock,
    Compensated,
    Compensator,
    Failure,
    FailureKind,
    JobPut,
    JobStore,
    JsonObject,
    OwnChange,
    ToolResult,
    job_from_fields,
    job_hash,
    job_json,
    job_with_id,
    own_change_of,
    utc_text,
)

SKILL_BACK = "The skill is as it was before."
SKILL_GONE = "The skill is taken out again."
JOB_BACK = "The job is as it was before."
CHANGED_SINCE = "It was changed again since, so it was left as it is."
NO_TIME_LEFT = "The job was to run at a time that has passed, so it was left as it is."
NEEDS_THE_SERVICE = "Lamplighter isn't running. Open the app, then undo."
_UNDO = "undo"
_REASON = "Undone in a chat."
_SOURCE = "Compensator/own"


@dataclasses.dataclass(frozen=True, slots=True)
class OwnStores:
    """Where the skills and the jobs are kept.

    `skills` is None in a service with no settings file. `skills_changed` tells the
    open pages that a skill is another.
    """

    skills: VersionStores | None
    jobs: JobStore
    clock: Clock
    skills_changed: Callable[[], None]


class OwnUndo:
    """Takes back a change of a skill or a job. Satisfies Compensator."""

    def __init__(self, own: OwnStores | None, others: Compensator | None) -> None:
        """Undo through `own`, and give every other recipe to `others`."""
        self._own = own
        self._others = others

    async def compensate(self, recipe: JsonObject) -> Compensated | Failure:
        """Put the skill or the job back, or say why it is left as it is."""
        change = own_change_of(recipe)
        if change is None:
            if self._others is None:
                return _left(NO_CONNECTORS, "denied")
            return await self._others.compensate(recipe)
        own = self._own
        if own is None:
            return _left(NEEDS_THE_SERVICE, "needs_user")
        if change.kind == "job":
            return await _put_job_back(own, change)
        if own.skills is None:
            return _left(NEEDS_THE_SERVICE, "needs_user")
        done = await _put_skill_back(own.skills, change)
        if isinstance(done, Compensated):
            own.skills_changed()
        return done


async def _put_skill_back(
    stores: VersionStores, change: OwnChange
) -> Compensated | Failure:
    now = await before_now(stores)
    if isinstance(now, Failure):
        return now
    if isinstance(now, ToolResult):
        return _left(now.text)
    text = skill_texts(now.record).get(change.id)
    copy = skill_files(now.draft, change.id).get(SKILL_FILE)
    # A copy you edited by hand is nowhere else, so it is never written over.
    if text is None or skill_rev(text) != change.after or copy != text:
        return _left(CHANGED_SINCE)
    if change.before is None:
        return await _take_out(stores, now, change.id)
    earlier = await stores.configs.get(str(change.before))
    if isinstance(earlier, Failure):
        return earlier
    was = skill_texts(earlier)[change.id]
    write = SkillWrite(
        name=change.id,
        active=now.active,
        before=text,
        after=was,
        record=with_skill_text(now.record, change.id, was),
        chat=None,
        told="",
    )
    done = await write_and_use(stores, write)
    if isinstance(done, Failure):
        return done
    return _left(done.text) if done.is_error else Compensated(False, SKILL_BACK)


async def _take_out(
    stores: VersionStores, now: Before, name: str
) -> Compensated | Failure:
    # The version that held it keeps its text, as it does for a skill you delete.
    failed = await remove_skill_files(stores, name, skill_files(now.record, name))
    if failed is not None:
        return failed
    record = without_skill(now.record, name)
    made = await put_in_use(stores, record, now.active, _REASON)
    return made if isinstance(made, Failure) else Compensated(False, SKILL_GONE)


async def _put_job_back(own: OwnStores, change: OwnChange) -> Compensated | Failure:
    jobs = await set_up_jobs(own.jobs)
    if isinstance(jobs, Failure):
        return jobs
    job = job_with_id(jobs, change.id)
    if job is None or job_hash(job_json(job)) != change.after:
        return _left(CHANGED_SINCE)
    if not isinstance(change.before, dict):
        raise ValueError("a job's undo names no job as it was")
    was = job_from_fields(change.before)
    if isinstance(was, str):
        return _left(was)
    now = own.clock.now()
    if was.starts != job.starts and never_runs(was, now):
        return _left(NO_TIME_LEFT)
    # What the job holds now stays marked for what it has read since.
    kept = dataclasses.replace(was, kept_here=job.kept_here, outside=job.outside)
    put = JobPut(kept, change.after, ByYou(_UNDO))
    saved = await own.jobs.put(put, utc_text(now))
    if isinstance(saved, Failure):
        return _left(CHANGED_SINCE) if saved.kind == "conflict" else saved
    return Compensated(False, JOB_BACK)


def _left(why: str, kind: FailureKind = "conflict") -> Failure:
    return Failure(kind, "none", why, _SOURCE)
