"""The `look_at_jobs` tool: your jobs, how each is set up, and what its runs said.

A chat reads the same three places the Jobs page does: the jobs file, the
run ledger and the log of each run's own session.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    jobs_now,
    left_out_words,
    no_such_job,
    refused,
)
from lamplighter.core.event_types import APPROVAL_ASKED, REPLY_READY
from lamplighter.core.job_ending import JobEnding, JobEndingKind
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_words import (
    accounts_words,
    outcome_words,
    schedule_words,
    time_words,
)
from lamplighter.core.link.due_times import day_span
from lamplighter.core.question import CLASS_WORDS
from lamplighter.core.schedule import next_after
from lamplighter.core.session_privacy import session_is_private
from lamplighter.core.taint import holds_outside_text
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ActionClass,
    Event,
    Failure,
    JobsFile,
    JsonObject,
    OccurrenceRow,
    Plan,
    RowsQuery,
    ScheduledJob,
    ToolEntry,
    ToolResult,
    ToolSpec,
    awaited_account,
    from_stored,
    may_know,
    utc_text,
)

LOOK_AT_JOBS = "look_at_jobs"
SAY_WHICH = "Say which job: give job, its id as show all gives it."
WAITS = "It waits for the person's answer on its card. You can't give it."
NOT_A_DAY = "day must be a day written YYYY-MM-DD, such as 2026-11-27."
# The runs one look gives, newest first. A person asks about the last few.
MOST_RUNS = 5
MOST_REPLY_CHARS = 6_000
# How much is given of each reply but the newest, enough to tell them apart.
OLDER_REPLY_CHARS = 600
_BRIEF_CHARS = 160
_OUTPUT_CAP = 14_000
_INDENT = "   "
_SPEC = ToolSpec(
    LOOK_AT_JOBS,
    "Look up the person's jobs, which run on their own at set times. all lists"
    " every job: its id, when it runs, its accounts, how its last run went and"
    " what waits for the person. setup gives one job's whole brief and settings;"
    " look at it before you change the job. results gives what a job's runs"
    " found, or why one failed.",
    {
        "type": "object",
        "properties": {
            "show": {"type": "string", "enum": ["all", "setup", "results"]},
            "job": {
                "type": "string",
                "description": "The job's id. Needed for setup and results.",
            },
            "day": {
                "type": "string",
                "description": "YYYY-MM-DD, for results: the runs of that day only."
                " Left out, the newest runs.",
            },
        },
        "required": ["show"],
        "additionalProperties": False,
    },
)


class JobLookup:
    """The one tool that reads your jobs. Satisfies ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read the jobs through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a read that stays on this Mac.

        What a run said may repeat a page or an email it read, so it counts as
        text from outside, but for a result that is marked clean.
        """
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=True,
                seen_by_others=False,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `job:<id>`, or `jobs` for all of them."""
        del name
        job = arguments.get("job")
        return "jobs" if job is None else f"job:{job}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give every job in short, or one job's setup, or what its runs said."""
        del name, confirmed
        jobs = jobs_now(self._parts)
        if not isinstance(jobs, JobsFile):
            return jobs
        show, job_id = arguments.get("show"), arguments.get("job")
        if show == "all":
            return await self._every_job(jobs)
        if not isinstance(job_id, str):
            return refused(SAY_WHICH)
        job = job_named(self._parts, jobs, job_id)
        if job is None:
            return no_such_job(self._parts, jobs, job_id)
        if show == "setup":
            return self._setup(jobs, job)
        return await self._results(jobs, job, arguments.get("day"))

    async def _every_job(self, jobs: JobsFile) -> ToolResult | Failure:
        seen = [job for job in jobs.jobs if self._parts.may_see(job)]
        lines = [f"{self._now_line(jobs)}{left_out_words(self._parts, jobs)}"]
        if not seen:
            lines.append("There is no job to show.")
        for job in seen:
            newest = await self._parts.ledger.page(RowsQuery(job_id=job.id, limit=1))
            if isinstance(newest, Failure):
                return newest
            told = await self._in_short(jobs, job, newest)
            if isinstance(told, Failure):
                return told
            lines.extend(told)
        # The words of a job that came from outside are left out of this list,
        # so it never makes a chat count as one that read outside text.
        return ToolResult("\n".join(lines), is_error=False, effect="none", clean=True)

    async def _in_short(
        self, jobs: JobsFile, job: ScheduledJob, newest: Sequence[OccurrenceRow]
    ) -> list[str] | Failure:
        zone = ZoneInfo(jobs.zone)
        accounts = accounts_words(job, self._parts.account_tools())
        uses = "" if accounts is None else f" Uses {accounts}."
        when = f"{schedule_words(job)}. {self._next_words(jobs, job)}"
        lines = [f"- {job.id}: {when}{uses}"]
        if job.outside:
            lines.append(f"{_INDENT}Its brief holds text from outside: see its setup.")
        else:
            lines.append(f"{_INDENT}Brief: {_cut(_on_one_line(job.brief))}")
        for row in newest:
            events = await self._events_of(row)
            if isinstance(events, Failure):
                return events
            outcome = outcome_words(row, _said_how(events))
            lines.append(
                f"{_INDENT}Last run: {time_words(row.due_at, zone)}, {outcome}."
            )
            if row.state == "waiting" and awaited_account(row) is None:
                hidden = not self._may_see_run(events)
                asks = "" if hidden else _asked(events)
                lines.append(f"{_INDENT}{asks}{WAITS}")
        return lines if newest else [*lines, f"{_INDENT}It has not run yet."]

    def _setup(self, jobs: JobsFile, job: ScheduledJob) -> ToolResult:
        accounts = accounts_words(job, self._parts.account_tools())
        lines = [
            self._now_line(jobs),
            f"Job {job.id} runs {schedule_words(job)}. {self._next_words(jobs, job)}",
            f"Accounts it may use: {accounts or 'none'}.",
            f"Its replies go to {_PLACES[job.channel]}.",
        ]
        if job.skill is not None:
            lines.append(f"Each run works by the skill {job.skill}.")
        if job.private:
            lines.append("It is private: only the model on this Mac runs it.")
        if job.code is not None:
            lines.append(f"It works on code in {job.code}.")
        lines.extend(("Its brief, whole:", *_indented(job.brief)))
        return ToolResult(
            "\n".join(lines), is_error=False, effect="none", clean=not job.outside
        )

    async def _results(
        self, jobs: JobsFile, job: ScheduledJob, day: object
    ) -> ToolResult | Failure:
        zone = ZoneInfo(jobs.zone)
        query = RowsQuery(job_id=job.id, limit=MOST_RUNS)
        if day is not None:
            span = day_span(str(day), zone)
            if span is None:
                return refused(NOT_A_DAY)
            start, end = map(utc_text, span)
            query = replace(query, start=start, end=end)
        rows = await self._parts.ledger.page(query)
        if isinstance(rows, Failure):
            return rows
        head = self._now_line(jobs)
        if not rows:
            when = "yet" if day is None else f"on {day}"
            text = f"{head}\nJob {job.id} has no run {when}."
            return ToolResult(text, is_error=False, effect="none", clean=True)
        lines = [head, f"The runs of {job.id}, newest first:"]
        clean = True
        room = MOST_REPLY_CHARS
        for row in rows:
            events = await self._events_of(row)
            if isinstance(events, Failure):
                return events
            outcome = outcome_words(row, _said_how(events))
            lines.append(f"- {time_words(row.due_at, zone)}: {outcome}.")
            reply = _reply_of(events)
            if reply is None:
                continue
            if not self._may_see_run(events):
                lines.append("This run was private, so what it said is left out here.")
                continue
            clean = clean and not any(map(holds_outside_text, events))
            lines.extend(("It said:", *_indented(_cut(reply, room))))
            room = OLDER_REPLY_CHARS
        return ToolResult("\n".join(lines), is_error=False, effect="none", clean=clean)

    def _may_see_run(self, events: Sequence[Event]) -> bool:
        # What was said in a private run stays private after the job no longer is.
        return may_know(self._parts.asker, session_is_private(events))

    async def _events_of(self, row: OccurrenceRow) -> Sequence[Event] | Failure:
        # A time that was skipped has no session, so nothing was said.
        if row.session_id is None:
            return ()
        return await self._parts.log.read(row.session_id, 0)

    def _now_line(self, jobs: JobsFile) -> str:
        now = time_words(utc_text(self._parts.clock.now()), ZoneInfo(jobs.zone))
        return f"It is {now} in {jobs.zone}, the zone of every time here."

    def _next_words(self, jobs: JobsFile, job: ScheduledJob) -> str:
        if not job.enabled:
            return "PAUSED: it doesn't run until it is turned back on."
        at = next_after(job, jobs.zone, self._parts.clock.now())
        if at is None:
            return "It has no time left to run."
        return f"Next: {time_words(utc_text(at), ZoneInfo(jobs.zone))}."

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool is a read, which has nothing to plan."""
        del arguments
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments, plan, confirmed
        return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: this tool changes nothing, so no probe is its own."""
        del probe
        return None


_PLACES = {"telegram": "the person's phone", "terminal": "this Mac"}


def _runs_of_the_job(events: Sequence[Event]) -> set[str | None]:
    # A run the person started in the job's session with a message of their
    # own is no run of the job.
    return {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in JOB_TRIGGERS
    }


def _said_how(events: Sequence[Event]) -> JobEndingKind | None:
    # How the job's newest run said the job went. Its headline is left out,
    # since it may repeat outside text, and the whole reply says more.
    ours = _runs_of_the_job(events)
    said = [
        event.payload.get("job_ending")
        for event in events
        if event.type == RUN_END and event.run_id in ours
    ]
    if not said or said[-1] is None:
        return None
    return from_stored(JobEnding, said[-1]).ending


def _reply_of(events: Sequence[Event]) -> str | None:
    # What the job's newest run said.
    ours = _runs_of_the_job(events)
    said = [
        event.payload.get("text")
        for event in events
        if event.type == REPLY_READY and event.run_id in ours
    ]
    newest = said[-1] if said else None
    return newest if isinstance(newest, str) and newest.strip() else None


def _asked(events: Sequence[Event]) -> str:
    # Only the tool and the kind of change. The reason and the arguments may
    # repeat outside text, such as an address a rule found in a search.
    asked = [event.payload for event in events if event.type == APPROVAL_ASKED]
    if not asked:
        return ""
    also = asked[-1].get("also")
    if isinstance(also, list):
        return f"It asks for one yes to {len(also) + 1} changes. "
    tool, _, _ = str(asked[-1].get("summary")).partition(" ")
    action_class = asked[-1].get("action_class")
    if action_class is None:
        # A question saved before questions held the kind of change.
        return f"It asks for a yes to {tool}. "
    kind = CLASS_WORDS[cast(ActionClass, action_class)]
    return f"It asks for a yes to {tool}, {kind}. "


def _on_one_line(text: str) -> str:
    return " ".join(text.split())


def _cut(text: str, most: int = _BRIEF_CHARS) -> str:
    return text if len(text) <= most else f"{text[:most].rstrip()} ..."


def _indented(text: str) -> list[str]:
    # Only the harness writes a line that is not indented, so nothing a run
    # said can pass for another run or another job.
    return [f"{_INDENT}{line}".rstrip() for line in text.splitlines()]
