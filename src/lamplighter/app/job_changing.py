"""The `change_job` tool: changes, pauses or turns back on one job, after your yes.

It writes the jobs file as a press on the Jobs page does: under the same
lock, only the lines of what changes, and never when the job has moved
since the plan. The question shows the job as it is and as it would be.
"""

import dataclasses
from collections.abc import Sequence
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    jobs_now,
    no_such_job,
    refused,
)
from lamplighter.app.jobs_file_lock import JOBS_FILE, jobs_file_held, write_jobs_file
from lamplighter.core import with_job_keys
from lamplighter.core.job_change import SCHEDULE, changed_job, only_pauses
from lamplighter.core.job_table import changed_keys, job_keys
from lamplighter.core.job_words import schedule_words, time_words
from lamplighter.core.schedule import next_after
from lamplighter.ports import (
    CLAIMS,
    Failure,
    JobsFile,
    JsonObject,
    JsonValue,
    Plan,
    ScheduledJob,
    ToolEntry,
    ToolResult,
    ToolSpec,
    job_hash,
    job_json,
    utc_text,
)

CHANGE_JOB = "change_job"
NOTHING_NEW = "That is how the job is already, so nothing was changed."
NO_SUCH_ACCOUNT = "No account named {name} is connected. The connected ones: {others}."
TIME_PASSED = "That time has passed, so the job would never run."
REST_KEPT = "Everything else about it, and every other job, is as it was."
CHECK_TAKEN_OFF = "Its check was made for the old brief, so it was taken off."
MOVED = "The job was changed by someone else just now. Look at it again."
NOT_CLEAN = (
    "jobs.toml could not be changed without touching other lines. The person"
    " can change the job there by hand."
)
BRIEF_STAYS_PRIVATE = (
    "This chat is private and that job is not, so its brief can't be written from"
    " here: another model than this Mac's would read it."
)
_PROBE_KIND = "job_changed"
_ACCOUNTS = "accounts"
# What a call may change, beside the accounts, which the file holds as tools.
_FIELDS = (*SCHEDULE, "brief", "skill", "paused")
_OUTPUT_CAP = 2_000
_SPEC = ToolSpec(
    CHANGE_JOB,
    "Change one of the person's jobs from now on, pause it, or turn it back on."
    " Give its id and only what changes. If their words fit two jobs, ask which"
    " one first. For a new brief, look at the job's setup first. The person is"
    " asked for a yes. It can't remove a job: they do that on the Jobs page.",
    {
        "type": "object",
        "properties": {
            "job": {"type": "string", "description": "The job's id."},
            "brief": {
                "type": "string",
                "description": "The whole new brief. It replaces the old one, so"
                " keep every part of that which stays.",
            },
            "times": {
                "type": "array",
                "description": "All its local times HH:MM, such as 08:30. Its days"
                " stay unless you give days too.",
            },
            "days": {
                "type": "array",
                "description": "All its days: mon, tue, wed, thu, fri, sat, sun.",
            },
            "every_minutes": {
                "type": "integer",
                "description": "In place of times. Divides 1440, at least 5.",
            },
            "once": {
                "type": "string",
                "description": "In place of times: YYYY-MM-DD HH:MM, local.",
            },
            _ACCOUNTS: {
                "type": "array",
                "description": "All the connected accounts it may use from now on,"
                " such as gmail, or [] for none. Of two of one app, each has a name,"
                " such as Gmail: Work.",
            },
            "skill": {
                "type": "string",
                "description": "The skill its runs work by from now on, named as in"
                " your list. An empty text for none.",
            },
            "paused": {
                "type": "boolean",
                "description": "true pauses it, false turns it back on.",
            },
        },
        "required": ["job"],
        "additionalProperties": False,
    },
)


@dataclasses.dataclass(frozen=True, slots=True)
class _Change:
    # The file as it was read, the job in it, and the job as it would be.
    jobs: JobsFile
    before: ScheduledJob
    after: ScheduledJob


class JobChanges:
    """The one tool that changes a job. Satisfies ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read and write the jobs through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change with no undo, which stands."""
        return (
            ToolEntry(
                _SPEC,
                "irreversible",
                _OUTPUT_CAP,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                standing=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`."""
        del name
        return f"job:{arguments.get('job')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the job as it is and as it would be, or why it can't be so.

        A job this chat may not see is told of as one that isn't there.
        """
        skill = arguments.get("skill")
        if skill:
            unknown = await self._parts.skill_problem(str(skill))
            if unknown is not None:
                return refused(unknown) if isinstance(unknown, str) else unknown
        change = self._change(arguments, utc_text(self._parts.clock.now()))
        if not isinstance(change, _Change):
            return change
        zone = change.jobs.zone
        before, after = job_json(change.before, zone), job_json(change.after, zone)
        shown = after
        if change.before.enabled and not change.after.enabled:
            # The time of a pause is the yes's, which the question can't know.
            shown = job_json(dataclasses.replace(change.after, paused_at=None), zone)
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "path": str(self._parts.folder / JOBS_FILE),
                "id": change.before.id,
                "before": job_hash(before),
                "after": job_hash(after),
                "paused_at": change.after.paused_at,
            },
            undo=None,
            whole={
                "job": shown,
                "check": None,
                "first_look": None,
                "replaces": before,
            },
            press_is_enough=only_pauses(change.before, change.after),
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Write the change, or change nothing and say why.

        Nothing waits between the file's read and its write, and the lock is
        held from one to the other, so no other save falls between them.
        """
        del name, confirmed
        probe = plan.probe or {}
        try:
            with jobs_file_held(self._parts.folder):
                return self._changed(arguments, probe)
        except OSError as error:
            return Failure(
                kind="unavailable",
                effect="unknown",
                message=f"jobs.toml could not be changed: {error.strerror}.",
                source=CHANGE_JOB,
            )

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the file holds the probe's job as changed, or as it was.

        None for another tool's probe, and when the job is neither: it was
        changed again since, or taken away.
        """
        path = str(self._parts.folder / JOBS_FILE)
        if probe.get("kind") != _PROBE_KIND or probe.get("path") != path:
            return None
        jobs = jobs_now(self._parts)
        if not isinstance(jobs, JobsFile):
            return None
        job = next((one for one in jobs.jobs if one.id == probe.get("id")), None)
        now = None if job is None else job_hash(job_json(job, jobs.zone))
        if now == probe.get("after"):
            return True
        return False if now == probe.get("before") else None

    def _changed(
        self, arguments: JsonObject, probe: JsonObject
    ) -> ToolResult | Failure:
        # Worked out again under the lock. The pause keeps the plan's time,
        # so the job saved is the one the probe looks for.
        change = self._change(arguments, str(probe.get("paused_at")))
        if not isinstance(change, _Change):
            return change
        jobs, before, after = change.jobs, change.before, change.after
        hashes = [job_hash(job_json(job, jobs.zone)) for job in (before, after)]
        # The accounts' tools may have changed since the plan, and the job not.
        if hashes != [probe.get("before"), probe.get("after")]:
            return refused(MOVED)
        repos = self._parts.repos
        keys = changed_keys(job_keys(before), job_keys(after))
        text = (self._parts.folder / JOBS_FILE).read_bytes().decode("utf-8")
        new = with_job_keys(text, jobs, after, keys, repos)
        if new is None:
            return refused(NOT_CLEAN)
        write_jobs_file(self._parts.folder, new)
        told = [f"Changed job {after.id}.", self._runs_words(after, jobs.zone)]
        if after.check != before.check:
            told.append(CHECK_TAKEN_OFF)
        return ToolResult(" ".join((*told, REST_KEPT)), is_error=False, effect="done")

    def _change(self, arguments: JsonObject, at: str) -> _Change | ToolResult | Failure:
        jobs = jobs_now(self._parts)
        if not isinstance(jobs, JobsFile):
            return jobs
        job_id = str(arguments.get("job"))
        before = job_named(self._parts, jobs, job_id)
        if before is None:
            return no_such_job(self._parts, jobs, job_id)
        tools = self._tools_of(arguments, before)
        if isinstance(tools, str):
            return refused(tools)
        given = {key: arguments[key] for key in _FIELDS if key in arguments}
        reader = (jobs.zone, self._parts.repos)
        after = changed_job(before, given, tools, reader, at)
        if isinstance(after, str):
            return refused(after)
        if after.brief != before.brief:
            if arguments.get("private") is True and not before.private:
                return refused(BRIEF_STAYS_PRIVATE)
            # A brief written after the chat read outside text may hold it,
            # so the job's runs start as ones that read it too.
            outside = before.outside or arguments.get("outside") is True
            # A check judges whether a run did what the brief asks. The old
            # brief's would fail good runs of the new one, or pass bad ones.
            after = dataclasses.replace(after, outside=outside, check=CLAIMS)
        if after == before:
            return refused(NOTHING_NEW)
        if any(key in given for key in SCHEDULE) and self._never_runs(after, jobs):
            return refused(TIME_PASSED)
        return _Change(jobs, before, after)

    def _never_runs(self, job: ScheduledJob, jobs: JobsFile) -> bool:
        return next_after(job, jobs.zone, self._parts.clock.now()) is None

    def _tools_of(
        self, arguments: JsonObject, job: ScheduledJob
    ) -> Sequence[str] | None | str:
        # The tools of every account named, None when none was given, or why
        # an account can't be used. The job's own privacy decides, not this
        # chat's: an account only for private chats would stop any other job.
        if _ACCOUNTS not in arguments:
            return None
        connected = self._parts.account_tools(job.private)
        names = [str(each) for each in cast(list[JsonValue], arguments[_ACCOUNTS])]
        for name in names:
            if name not in connected:
                others = ", ".join(sorted(connected)) or "none"
                return NO_SUCH_ACCOUNT.format(name=name, others=others)
        return sorted({tool for name in names for tool in connected[name]})

    def _runs_words(self, job: ScheduledJob, zone: str) -> str:
        # Said back, so the model tells the person what was saved and not what
        # it meant to save.
        if not job.enabled:
            return "It is paused and doesn't run until it is turned back on."
        at = next_after(job, zone, self._parts.clock.now())
        runs = f"It runs {schedule_words(job)} ({zone})."
        if at is None:
            return runs
        return f"{runs} Next: {time_words(utc_text(at), ZoneInfo(zone))}."
