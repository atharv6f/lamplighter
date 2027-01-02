"""The `look_at_jobs` tool: your jobs, how each is set up, and what its runs said.

A chat reads the same three places the Jobs page does: the saved jobs, the
run ledger and the log of each run's own session.
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    no_such_job,
    refused,
)
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core import job_of
from lamplighter.core.event_types import APPROVAL_ASKED, REPLY_READY
from lamplighter.core.job_ending import JobEnding, JobEndingKind
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.job_told import told_since
from lamplighter.core.job_words import (
    accounts_words,
    off_words,
    outcome_words,
    schedule_words,
    time_words,
)
from lamplighter.core.link.due_times import day_span
from lamplighter.core.mail_starts import starts_by_mail
from lamplighter.core.question import CLASS_WORDS
from lamplighter.core.schedule import next_after
from lamplighter.core.sent_out_things import time_of_yes, version_of_yes
from lamplighter.core.session_privacy import session_is_kept
from lamplighter.core.taint import holds_outside_text
from lamplighter.core.watch_words import watch_words
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    ActionClass,
    Event,
    Failure,
    JsonObject,
    LeftOut,
    OccurrenceRow,
    Plan,
    RowsQuery,
    ScheduledJob,
    ToolEntry,
    ToolResult,
    ToolSpec,
    awaited_account,
    from_stored,
    job_hash,
    job_json,
    job_with_id,
    may_know,
    told_text,
    utc_text,
)

LOOK_AT_JOBS = "look_at_jobs"
NO_JOBS = "No job is set up."
SAY_WHICH = "Say which job: give job, its id as show all gives it."
WAITS = "It waits for the person's answer on its card. You can't give it."
IN_ITS_CHAT = "That is a check. What it found is in the chat it lives in."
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
    "Look up the user's jobs, which run on their own.",
    {
        "type": "object",
        "properties": {
            "show": {
                "type": "string",
                "enum": ["all", "setup", "results"],
                "description": (
                    "all: every job with its id, when it runs, its accounts, how"
                    " its last run went and what waits for the user. setup: one"
                    " job's whole brief and settings. results: what a job's runs"
                    " found, or why one failed."
                ),
            },
            "job": {
                "type": "string",
                "description": "The job's id, for setup and results.",
            },
            "day": {
                "type": "string",
                "description": (
                    "YYYY-MM-DD, for results: that day only. The newest runs when left"
                    " out."
                ),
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
        """Give every job in short, or one job's setup, or what its runs said.

        Your yes to send out a job kept on this Mac opens the job as it was then:
        its setup while that is the same, and the runs that had ended by then. A
        job you gave a model elsewhere has your yes for its own earlier runs.
        """
        del name, confirmed
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        show, job_id = arguments.get("show"), arguments.get("job")
        if show == "all":
            return await self._every_job(jobs)
        if not isinstance(job_id, str):
            return refused(SAY_WHICH)
        job = job_named(self._parts, jobs, job_id)
        if job is None:
            job = _sent_out(jobs, job_id, arguments)
        if job is None:
            return no_such_job(self._parts, jobs, job_id)
        if job.watch is not None:
            return self._check(job) if show == "setup" else refused(IN_ITS_CHAT)
        if show == "setup":
            return await self._setup(job)
        return await self._results(job, arguments.get("day"), time_of_yes(arguments))

    async def _every_job(self, jobs: Sequence[ScheduledJob]) -> ToolResult | Failure:
        seen = [job for job in jobs if self._parts.may_see(job)]
        left_out = self._parts.left_out(jobs)
        if not seen:
            return replace(_clean(NO_JOBS), left_out=left_out)
        zone = seen[0].zone
        lines = [self._now_line(zone)]
        for job in seen:
            if job.watch is not None:
                hidden = " Its words hold text from outside: see its setup."
                said = hidden if job.outside else f" {self._check_words(job)}"
                lines.append(f"- {job.id}, a check in a chat.{said}")
                continue
            told = await self._in_short(job, zone)
            if isinstance(told, Failure):
                return told
            lines.extend(told)
        # The words of a job that came from outside are left out of this list,
        # so it never makes a chat count as one that read outside text.
        return replace(_clean("\n".join(lines)), left_out=left_out)

    async def _in_short(self, job: ScheduledJob, listed_in: str) -> list[str] | Failure:
        zone = ZoneInfo(job.zone)
        connected = self._parts.account_tools(job.kept_here)
        accounts = accounts_words(job, connected)
        uses = "" if accounts is None else f" Uses {accounts}."
        when = f"{schedule_words(job, connected)}. {self._next_words(job)}"
        named = job.id if job.outside else f'{job.id} ("{job.name}")'
        lines = [f"- {named}: {when}{uses}"]
        if job.zone != listed_in:
            lines.append(f"{_INDENT}Its times are in {job.zone}.")
        if job.outside:
            lines.append(f"{_INDENT}Its words hold text from outside: see its setup.")
        else:
            lines.append(f"{_INDENT}Brief: {_cut(_on_one_line(told_text(job)))}")
        last = await self._last_run(job, zone)
        return last if isinstance(last, Failure) else [*lines, *last]

    async def _last_run(self, job: ScheduledJob, zone: ZoneInfo) -> list[str] | Failure:
        # The newest run this chat may know of. One kept on this Mac is passed
        # over, so how it went is not told either.
        rows = await self._parts.ledger.page(RowsQuery(job_id=job.id, limit=MOST_RUNS))
        if isinstance(rows, Failure):
            return rows
        for row in rows:
            events = await self._events_of(row)
            if isinstance(events, Failure):
                return events
            if not self._may_see_run(row, events, None):
                continue
            outcome = outcome_words(row, _said_how(events))
            last = f"{_INDENT}Last run: {time_words(row.due_at, zone)}, {outcome}."
            if row.state == "waiting" and awaited_account(row) is None:
                return [last, f"{_INDENT}{_asked(events)}{WAITS}"]
            return [last]
        none = "It has no run to show." if rows else "It has not run yet."
        return [f"{_INDENT}{none}"]

    def _check(self, job: ScheduledJob) -> ToolResult:
        lines = [
            self._now_line(job.zone),
            f"{job.id} is a check. It lives in a chat.",
        ]
        text = "\n".join((*lines, self._check_words(job)))
        return ToolResult(text, is_error=False, effect="none", clean=not job.outside)

    def _check_words(self, job: ScheduledJob) -> str:
        now = self._parts.clock.now()
        connected = self._parts.account_tools(job.kept_here)
        words = watch_words(job, connected, now.astimezone(ZoneInfo(job.zone)).date())
        off = off_words(job, now)
        return f'"{job.name}": {words.text}{"" if off is None else f" {off}"}'

    def _replies_to(self, job: ScheduledJob) -> str:
        there = job.channel == "terminal" or self._parts.phone_paired()
        return _PLACES[job.channel if there else "terminal"]

    async def _setup(self, job: ScheduledJob) -> ToolResult:
        connected = self._parts.account_tools(job.kept_here)
        accounts = accounts_words(job, connected)
        lines = [
            self._now_line(job.zone),
            f'Job {job.id}, named "{job.name}", runs'
            f" {schedule_words(job, connected)}. {self._next_words(job)}",
            *_until_lines(job),
            f"Accounts it may use: {accounts or 'none'}.",
            f"Its replies go to {self._replies_to(job)}.",
        ]
        if job.skill is not None:
            lines.append(f"Each run works by the skill {job.skill}.")
        if job.model is not None:
            shown = await self._parts.model_shown(job)
            lines.append(f"It runs on the model {shown}.")
        if job.code is not None:
            lines.append(f"It works on code in {job.code}.")
        lines.extend(("Its brief, whole:", *_indented(job.told[0].text)))
        since = told_since(job)
        if since:
            lines.append("What the person told it since, a line for each:")
            lines.extend(f"{_INDENT}- {_on_one_line(line.text)}" for line in since)
        return ToolResult(
            "\n".join(lines), is_error=False, effect="none", clean=not job.outside
        )

    async def _results(
        self, job: ScheduledJob, day: object, opened_at: str | None
    ) -> ToolResult | Failure:
        # `opened_at` is when you said to send the job to this chat's model.
        zone = ZoneInfo(job.zone)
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
        head = self._now_line(job.zone)
        if not rows:
            when = "yet" if day is None else f"on {day}"
            return _clean(f"{head}\nJob {job.id} has no run {when}.")
        lines = [head, f"The runs of {job.id}, newest first:"]
        clean, left_out = True, False
        room = MOST_REPLY_CHARS
        for row in rows:
            events = await self._events_of(row)
            if isinstance(events, Failure):
                return events
            if not self._may_see_run(row, events, opened_at):
                left_out = True
                continue
            outcome = outcome_words(row, _said_how(events))
            lines.append(f"- {time_words(row.due_at, zone)}: {outcome}.")
            reply = _reply_of(events)
            if reply is None:
                continue
            clean = clean and not any(map(holds_outside_text, events))
            lines.extend(("It said:", *_indented(_cut(reply, room))))
            room = OLDER_REPLY_CHARS
        if len(lines) == 2:
            lines[1] = f"Job {job.id} has no run to show."
        passed_over = (LeftOut("job", job.id, job.name),) if left_out else ()
        return ToolResult(
            "\n".join(lines),
            is_error=False,
            effect="none",
            clean=clean,
            left_out=passed_over,
        )

    def _may_see_run(
        self, row: OccurrenceRow, events: Sequence[Event], opened_at: str | None
    ) -> bool:
        # What was said in a run kept on this Mac stays here after the job no
        # longer does. Your yes opens a run that had ended when you gave it.
        kept = job_of(row).kept_here or session_is_kept(events)
        if may_know(self._parts.asker, kept):
            return True
        if opened_at is None or row.due_at > opened_at:
            return False
        return all(each.at <= opened_at for each in events)

    async def _events_of(self, row: OccurrenceRow) -> Sequence[Event] | Failure:
        # A time that was skipped has no session, so nothing was said.
        if row.session_id is None:
            return ()
        return await self._parts.log.read(row.session_id, 0)

    def _now_line(self, zone: str) -> str:
        now = time_words(utc_text(self._parts.clock.now()), ZoneInfo(zone))
        return f"It is {now} in {zone}, the zone of every time here."

    def _next_words(self, job: ScheduledJob) -> str:
        now = self._parts.clock.now()
        off = off_words(job, now)
        if off is not None:
            return off
        at = next_after(job, now)
        if at is None and starts_by_mail(job):
            return "It waits for new email."
        if at is None:
            return "It has no time left to run."
        return f"Next: {time_words(utc_text(at), ZoneInfo(job.zone))}."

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


def _sent_out(
    jobs: Sequence[ScheduledJob], job_id: str, arguments: JsonObject
) -> ScheduledJob | None:
    # The job you said to send to this chat's model, if it is still as it was.
    job = job_with_id(jobs, job_id)
    if job is None or job_hash(job_json(job)) != version_of_yes(arguments):
        return None
    return job


_PLACES = {"telegram": "the person's phone", "terminal": "this Mac"}


def _clean(text: str) -> ToolResult:
    # An answer with no text from outside in it.
    return ToolResult(text, is_error=False, effect="none", clean=True)


def _until_lines(job: ScheduledJob) -> list[str]:
    # When the job is over, a line for its last day and one for its words.
    if job.until is None:
        return []
    day = [] if job.until.date is None else [f"Its last day is {job.until.date}."]
    words = job.until.words
    return day if words is None else [*day, f"It is over when: {words}"]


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
