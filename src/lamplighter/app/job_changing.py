"""The `change_job` tool: changes, pauses or turns back on one job.

A new time or new words need no yes, and the chat can undo them. Anything else asks.
It saves the job as a press on the Jobs page does, and never when the job
has moved since the plan. The question shows the job as it is and as it would be.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import cast
from zoneinfo import ZoneInfo

from lamplighter.adapters import MORE_TIMES, ON_EMAIL
from lamplighter.app.job_tools_parts import (
    JobToolsParts,
    job_named,
    no_such_job,
    refused,
)
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.job_change import (
    changed_job,
    never_runs,
    only_another_model,
    only_pauses,
    only_sends_less,
    only_time_or_words,
)
from lamplighter.core.job_kept import needs_your_yes, sends_out, sent_out
from lamplighter.core.job_state import job_state
from lamplighter.core.job_words import off_words, schedule_words, time_words
from lamplighter.core.model_called import model_called
from lamplighter.core.schedule import next_after
from lamplighter.core.wish_to_be_told import wish_of
from lamplighter.core.wish_to_last import may_mean_once_or_always
from lamplighter.ports import (
    CLAIMS,
    JOB_PARTS,
    MOST_PART_NAME_CHARS,
    START_FIELDS,
    USER_MESSAGE,
    ArtifactHead,
    Event,
    Failure,
    JobPut,
    JsonObject,
    JsonValue,
    OnEmail,
    OwnChange,
    Plan,
    ScheduledJob,
    ToolEntry,
    ToolResult,
    ToolSpec,
    job_fields,
    job_hash,
    job_json,
    job_with_id,
    mail_accounts_named,
    run_that_calls,
    send_places_schema,
    to_plain,
    told_text,
    undo_of,
    utc_text,
)

CHANGE_JOB = "change_job"
IS_A_CHECK = "That is a check. Change it with change_check."
NOTHING_NEW = "That is how the job is already, so nothing was changed."
NO_SUCH_ACCOUNT = "No account named {name} is connected. The connected ones: {others}."
TIME_PASSED = "That time has passed, so the job would never run."
REST_KEPT = "Everything else about it, and every other job, is as it was."
NEXT_RUN_ON = "Its next run uses {model}. A run going on keeps the model it has."
CHECK_TAKEN_OFF = "Its check was made for what it was told before, so it was taken off."
MOVED = "The job was changed by someone else just now. Look at it again."
LAST_DAY_PASSED = (
    "Its last day, {day}, has passed. Turning it back on takes that day away, so the"
    " person does it on the Jobs page, which says so."
)
_PROBE_KIND = "job_changed"
_ACCOUNTS = "accounts"
_SENDS = "sends"
_MODEL = "model"
_FROM_NOW_ON = "from_now_on"
_NO_LONGER = "no_longer"
_PAGE_PARTS = "page_parts"
# No limit stands in the schema: a local model held to one while it writes stops in
# the middle of a word, and the cut line would be saved.
MOST_LINE_CHARS = 400
ONCE_OR_ALWAYS = (
    "Not changed yet. They asked for it another way, and their words don't say whether"
    " they mean this time or every time. So do it for this time only: take what the job"
    " found last from look_at_jobs, with results, and give it to them that way. Beside"
    " that, show them the button for every time with offer_from_now_on. Send this call"
    " again only if their words do say that it holds for every time."
)
LINE_TOO_LONG = (
    f"One thing to hold from now on is at most {MOST_LINE_CHARS} characters. Say it"
    " in one short sentence."
)
# What a call may change, beside the accounts, which a job holds as tools.
_FIELDS = (
    *START_FIELDS,
    "name",
    "brief",
    _NO_LONGER,
    _FROM_NOW_ON,
    "skill",
    _MODEL,
    "page",
    _PAGE_PARTS,
    "paused",
)
# Where a new brief came from, as the harness puts it in the call.
_CAME_FROM = ("from_chat", "message")
_PAGE: JsonObject = {
    "type": "string",
    "description": "The id of the page or sheet each run keeps up to date from now"
    " on. An empty text for none.",
}
_PARTS: JsonObject = {"type": "string", "enum": [*JOB_PARTS]}
_MOVES: JsonObject = {
    "type": "array",
    "description": "Moves parts of the job's own page in the app, one after the other."
    " Changes nothing the job does. Each has to or under, or a name.",
    "minItems": 1,
    "maxItems": 10,
    "items": {
        "type": "object",
        "properties": {
            "part": _PARTS,
            "to": {
                "type": "string",
                "enum": ["top", "left", "right", "off"],
                "description": "First in that place. off takes it off the page.",
            },
            "under": {**_PARTS, "description": "Right under this part."},
            "name": {
                "type": "string",
                "description": "Its heading, for done_lately or coming_up only, at"
                f" most {MOST_PART_NAME_CHARS} characters. An empty text for its own"
                " again.",
            },
        },
        "required": ["part"],
        "additionalProperties": False,
    },
}
_OUTPUT_CAP = 2_000
_SPEC = ToolSpec(
    CHANGE_JOB,
    "Change one of the person's jobs from now on, pause it, or turn it back on."
    " Give its id and only what changes. If their words fit two jobs, ask which"
    " one first. What they say of this time only is no change of the job. For a new"
    " brief, look at the job's setup first. A new name, brief, line or time, and"
    " its page's look, is changed at once, and the person can undo it. Anything else"
    " asks them for a yes. It can't remove a job: they do that on the Jobs page.",
    {
        "type": "object",
        "properties": {
            "job": {"type": "string", "description": "The job's id."},
            "name": {
                "type": "string",
                "description": "What the person calls it from now on, at most 60"
                " characters. Its id stays.",
            },
            _FROM_NOW_ON: {
                "type": "string",
                "minLength": 1,
                "description": "One thing that holds in every run from now on, in one"
                " short sentence, such as: Leave out recruiters. It is added to what"
                " the job was told. Use it in place of brief for a thing like that.",
            },
            _NO_LONGER: {
                "type": "string",
                "description": "A thing it was told since its brief that holds no"
                " more, word for word as its setup gives it.",
            },
            "brief": {
                "type": "string",
                "description": "The whole new brief, for a job that is to do"
                " something else. It replaces the old one and all it was told since,"
                " so keep every part of that which stays, word for word.",
            },
            "times": {
                "type": "array",
                "description": "All its local times HH:MM, such as 08:30. Its days"
                " stay unless you give days too. [] when only on_email is to start"
                " it.",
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
            "more_times": MORE_TIMES,
            "on_email": ON_EMAIL,
            _ACCOUNTS: {
                "type": "array",
                "description": "All the connected accounts it may use from now on,"
                " such as gmail, or [] for none. Of two of one app, each has a name,"
                " such as Gmail: Work.",
            },
            _SENDS: send_places_schema(
                "All the places it may send to by itself from now on, or [] for none."
                " Only when the person asked for it. A new brief takes away those it"
                " had, unless you give them again."
            ),
            "skill": {
                "type": "string",
                "description": "The skill its runs work by from now on, named as in"
                " your list. An empty text for none.",
            },
            _MODEL: {
                "type": "string",
                "description": "The model its runs use from the next one on, as the"
                " person calls it, such as Opus. An empty text for the main one.",
            },
            "page": _PAGE,
            _PAGE_PARTS: _MOVES,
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
    # The job as it is saved, and as it would be.
    before: ScheduledJob
    after: ScheduledJob


class JobChanges:
    """The one tool that changes a job. Satisfies ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read and write the jobs through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that stands."""
        return (
            ToolEntry(
                _SPEC,
                "compensable",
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
            unknown = await self._parts.skill_problem(
                str(skill), arguments.get("kept_here") is True
            )
            if unknown is not None:
                return refused(unknown) if isinstance(unknown, str) else unknown
        unclear = await self._once_or_always(arguments)
        if unclear is not None:
            return unclear
        now = self._parts.clock.now()
        change = await self._change(arguments, now)
        if not isinstance(change, _Change):
            return change
        page = await self._new_page(change)
        if isinstance(page, str | Failure):
            return refused(page) if isinstance(page, str) else page
        before, after = job_json(change.before), job_json(change.after)
        shown = change.after
        states = [job_state(job, now) for job in (change.before, change.after)]
        pauses = states == ["on", "paused"]
        if pauses:
            # The time of a pause is the yes's, which the question can't know.
            shown = dataclasses.replace(shown, paused_at=None)
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "store": str(self._parts.folder),
                "id": change.before.id,
                "before": job_hash(before),
                "after": job_hash(after),
                "at": utc_text(now),
            },
            undo=_undo(change, now),
            whole={
                "job": job_json(shown),
                "pauses": pauses,
                "check": None,
                "first_look": None,
                "page": None if page is None else page.title,
                "replaces": before,
                "sends_out": sends_out(change.before, change.after),
            },
            press_is_enough=only_pauses(change.before, change.after, now)
            or only_sends_less(change.before, change.after)
            or only_another_model(change.before, change.after),
            said=_starts_words(
                change, self._parts.account_tools(change.after.kept_here)
            ),
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Save the change, or change nothing and say why."""
        del name, confirmed
        probe = plan.probe or {}
        # Worked out again from the job as it is now, at the plan's time, so
        # a pause saves the job the probe looks for.
        change = await self._change(
            arguments, datetime.fromisoformat(str(probe.get("at")))
        )
        if not isinstance(change, _Change):
            return change
        before, after = change.before, change.after
        hashes = [job_hash(job_json(job)) for job in (before, after)]
        # The accounts' tools may have changed since the plan, and the job not.
        if hashes != [probe.get("before"), probe.get("after")]:
            return refused(MOVED)
        saved = await self._parts.saved.put(
            JobPut(after, hashes[0], run_that_calls(arguments)),
            utc_text(self._parts.clock.now()),
        )
        if isinstance(saved, Failure):
            return refused(MOVED) if saved.kind == "conflict" else saved
        told = [f"Changed job {after.id}.", self._runs_words(after)]
        told.extend(_lines_changed(before, after))
        if after.model != before.model:
            told.append(NEXT_RUN_ON.format(model=await self._parts.model_shown(after)))
        if after.check != before.check:
            told.append(CHECK_TAKEN_OFF)
        return ToolResult(" ".join((*told, REST_KEPT)), is_error=False, effect="done")

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's job is saved as changed, or as it was.

        None for another tool's probe, and when the job is neither: it was
        changed again since, or taken away.
        """
        store = str(self._parts.folder)
        if probe.get("kind") != _PROBE_KIND or probe.get("store") != store:
            return None
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return None
        job = job_with_id(jobs, str(probe.get("id")))
        now = None if job is None else job_hash(job_json(job))
        if now == probe.get("after"):
            return True
        return False if now == probe.get("before") else None

    async def _once_or_always(
        self, arguments: JsonObject
    ) -> ToolResult | Failure | None:
        # Turned back once for each message of yours, so a model that is sure gets its
        # change, and so does one you wrote to in another language.
        if _FROM_NOW_ON not in arguments or "from_chat" not in arguments:
            return None
        events = await self._parts.log.read(str(arguments["from_chat"]), 0)
        if isinstance(events, Failure):
            return events
        wish = wish_of(events)
        if not may_mean_once_or_always(wish) or _was_told(events, ONCE_OR_ALWAYS):
            return None
        return dataclasses.replace(refused(ONCE_OR_ALWAYS), refused=True)

    async def _new_page(self, change: _Change) -> ArtifactHead | str | Failure | None:
        after = change.after
        if after.keeps is None or after.keeps == change.before.keeps:
            return None
        return await self._parts.page_to_keep(after.keeps, after.kept_here)

    async def _change(
        self, arguments: JsonObject, now: datetime
    ) -> _Change | ToolResult | Failure:
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        job_id = str(arguments.get("job"))
        before = job_named(self._parts, jobs, job_id)
        if before is None:
            return no_such_job(self._parts, jobs, job_id)
        if before.watch is not None:
            return refused(IS_A_CHECK)
        return await self._change_of(before, arguments, now)

    async def _change_of(
        self, before: ScheduledJob, arguments: JsonObject, now: datetime
    ) -> _Change | ToolResult | Failure:
        tools = self._tools_of(arguments, before)
        if isinstance(tools, str):
            return refused(tools)
        given = await self._given_in(arguments, before)
        if isinstance(given, Failure):
            return given
        if isinstance(given, str):
            return refused(given)
        sends = await self._sends_of(arguments, before, tools)
        if isinstance(sends, str):
            return refused(sends)
        if isinstance(sends, Failure):
            return sends
        if sends is not None:
            given[_SENDS] = sends
        came_from = {key: arguments[key] for key in _CAME_FROM if key in arguments}
        after = changed_job(before, {**given, **came_from}, tools, now)
        if not isinstance(after, str):
            after = _with_words(before, after, arguments)
        if isinstance(after, str):
            return refused(after)
        after = await self._kept_or_sent(before, after, now)
        if isinstance(after, Failure):
            return after
        problem = _why_not(before, after, given, now)
        return _Change(before, after) if problem is None else refused(problem)

    async def _kept_or_sent(
        self, before: ScheduledJob, after: ScheduledJob, now: datetime
    ) -> ScheduledJob | Failure:
        # What a chat kept on this Mac says stays here, and so does what a kept job
        # has read. When the job's runs won't, the question says so, and your yes
        # to it sends the words out.
        new_words = after.kept_here and not before.kept_here
        if not new_words and after.model == before.model:
            return after
        here = await self._parts.starts_here(after.model)
        if isinstance(here, Failure):
            return here
        out = needs_your_yes(after, here) or (new_words and not here)
        return sent_out(after, now) if out else after

    async def _given_in(
        self, arguments: JsonObject, before: ScheduledJob
    ) -> dict[str, JsonValue] | str | Failure:
        # What the call changes, each account of email by its id and a model by its
        # name in the settings, or why one can't be so.
        given = {key: arguments[key] for key in _FIELDS if key in arguments}
        if len(str(given.get(_FROM_NOW_ON, ""))) > MOST_LINE_CHARS:
            return LINE_TOO_LONG
        if told_text(before) == str(given.get("brief", "")).strip():
            # The same words back keep the lines they are, and their check.
            del given["brief"]
        if arguments.get(_MODEL):
            models = await self._parts.models()
            if isinstance(models, Failure):
                return models
            found = model_called(str(arguments[_MODEL]), models)
            if isinstance(found, str):
                return found
            given[_MODEL] = found.name
        named = mail_accounts_named(given, self._parts.account_tools(before.kept_here))
        return named if isinstance(named, str) else dict(named)

    def _tools_of(
        self, arguments: JsonObject, job: ScheduledJob
    ) -> Sequence[str] | None | str:
        # The tools of every account named, None when none was given, or why
        # an account can't be used. What the job is decides, not what this chat
        # is: an account only for runs on this Mac would stop any other job.
        if _ACCOUNTS not in arguments:
            return None
        connected = self._parts.account_tools(job.kept_here)
        names = [str(each) for each in cast(list[JsonValue], arguments[_ACCOUNTS])]
        for name in names:
            if name not in connected:
                others = ", ".join(sorted(connected)) or "none"
                return NO_SUCH_ACCOUNT.format(name=name, others=others)
        return sorted({tool for name in names for tool in connected[name]})

    async def _sends_of(
        self, arguments: JsonObject, job: ScheduledJob, tools: Sequence[str] | None
    ) -> list[JsonValue] | None | str | Failure:
        # The places given as a job saves them, None when none were given, or why
        # one can't be. Each is looked up with the tools the job will have.
        if _SENDS not in arguments:
            return None
        usable = job.connector_tools if tools is None else tools
        connected = self._parts.account_tools(job.kept_here)
        its_own = {
            name: [tool for tool in its if tool in usable]
            for name, its in connected.items()
            if set(its) & set(usable)
        }
        lines = await self._parts.places(arguments[_SENDS], its_own)
        if not isinstance(lines, tuple):
            return lines
        return [to_plain(line) for line in lines]

    def _runs_words(self, job: ScheduledJob) -> str:
        # Said back, so the model tells the person what was saved and not what
        # it meant to save.
        now = self._parts.clock.now()
        off = off_words(job, now)
        if off is not None:
            return off
        at = next_after(job, now)
        connected = self._parts.account_tools(job.kept_here)
        runs = f"It runs {schedule_words(job, connected)} ({job.zone})."
        if at is None:
            return runs
        return f"{runs} Next: {time_words(utc_text(at), ZoneInfo(job.zone))}."


def _starts_words(
    change: _Change, connected: Mapping[str, Sequence[str]]
) -> str | None:
    # What starts the job before and after. The arguments name only what is new,
    # and an empty list in them does not say that it lets anyone in.
    before, after = change.before, change.after
    if before.starts == after.starts:
        return None
    return (
        f"It runs {schedule_words(before, connected)} now, and"
        f" {schedule_words(after, connected)} after your yes."
    )


def _lines_changed(before: ScheduledJob, after: ScheduledJob) -> list[str]:
    # Said back word for word, so the model tells the person what is saved.
    added = [line.text for line in after.told if line not in before.told]
    gone = [line.text for line in before.told if line not in after.told]
    if before.told[0] != after.told[0]:
        # A new brief is long, and the model has just written it.
        return []
    return [
        *(f"From now on it is told: {text}" for text in added),
        *(f"It is told no longer: {text}" for text in gone),
    ]


def _undo(change: _Change, now: datetime) -> JsonObject | None:
    # None for a change that gives the job more to use, takes away what you agreed to,
    # or sends words kept on this Mac out, which is only made on your yes.
    if not only_time_or_words(change.before, change.after, now):
        return None
    before, after = change.before, job_hash(job_json(change.after))
    return undo_of(OwnChange("job", before.id, job_fields(before), after))


def _senders(job: ScheduledJob) -> set[str]:
    mail = (start for start in job.starts if isinstance(start, OnEmail))
    return {sender for start in mail for sender in start.senders}


def _was_told(events: Sequence[Event], text: str) -> bool:
    # Since your newest message.
    for event in reversed(events):
        if event.type == USER_MESSAGE:
            return False
        if event.type == TOOL_RESULT and event.payload.get("text") == text:
            return True
    return False


def _with_words(
    before: ScheduledJob, after: ScheduledJob, arguments: JsonObject
) -> ScheduledJob:
    # The changed job with the marks its new words give it. Nothing to do when
    # none of its words are new.
    named, told = after.name != before.name, after.told != before.told
    senders = not _senders(after) <= _senders(before)
    if not named and not told and not senders:
        return after
    kept_here = before.kept_here or arguments.get("kept_here") is True
    # Words written after the chat read outside text may hold it, so the
    # job's runs start as ones that read it too.
    outside = before.outside or arguments.get("outside") is True
    # A check judges whether a run did what the brief asks. The old
    # brief's would fail good runs of the new one, or pass bad ones.
    check = CLAIMS if told else before.check
    return dataclasses.replace(after, kept_here=kept_here, outside=outside, check=check)


def _why_not(
    before: ScheduledJob,
    after: ScheduledJob,
    given: Mapping[str, JsonValue],
    now: datetime,
) -> str | None:
    # Why the change can't be asked about, or None.
    if after == before:
        return NOTHING_NEW
    if before.until is not None and after.until != before.until:
        # The question would show only that the job is turned on.
        return LAST_DAY_PASSED.format(day=before.until.date)
    if any(key in given for key in START_FIELDS) and never_runs(after, now):
        return TIME_PASSED
    return None
