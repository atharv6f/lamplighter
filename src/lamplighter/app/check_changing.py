"""The `change_check` tool: changes a check of this chat, pauses, resumes or ends it.

A change that can only make it tell you more is made at once, and you can undo it.
Any other shows the card and waits for a press, so nothing you read can talk a model
into quietly silencing a check.
"""

import dataclasses
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.app.check_asked import (
    CHANGED_SOURCE,
    TELLING_FIELDS,
    checked_job,
    plan_asked,
    words_given,
)
from lamplighter.app.check_setting_up import HAS_ONE, same_source_check
from lamplighter.app.job_tools_parts import JobToolsParts, refused
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.job_change import ended, paused_from, turned_on
from lamplighter.core.job_state import job_state
from lamplighter.core.job_words import off_words
from lamplighter.core.strange_letters import STRANGE_LETTERS, strange_letters
from lamplighter.core.watch_change import only_tells_more
from lamplighter.core.watch_job import WatchPlan
from lamplighter.core.watch_words import WatchWords, watch_words
from lamplighter.ports import (
    Failure,
    JobPut,
    JsonObject,
    JsonValue,
    OnEmail,
    Plan,
    ScheduledJob,
    ToolEntry,
    ToolResult,
    ToolSpec,
    job_hash,
    job_json,
    job_with_id,
    put_check_back,
    run_that_calls,
    to_plain,
    utc_text,
)

CHANGE_CHECK = "change_check"
NOTHING_NEW = "That is how the check is already, so nothing was changed."
MOVED = "The check was changed by someone else just now. Look at it again."
WHICH_ONE = "This chat has no single check that is on, so give its id. The ids: {ids}."
NO_SUCH_CHECK = "This chat has no check with the id {id}. The ids: {ids}."
_PROBE_KIND = "check_changed"
_OUTPUT_CAP = 2_000
_WATCHED = ("name", *CHANGED_SOURCE, *TELLING_FIELDS)
_SPEC = ToolSpec(
    CHANGE_CHECK,
    "Change a check of this chat, pause it, turn it back on or end it. Give only"
    " what changes, each field whole: for one more topic give all its topics."
    " Telling more, sooner or for longer is done at once. Anything else asks the person"
    " first, by itself.",
    {
        "type": "object",
        "properties": {
            "check": {
                "type": "string",
                "description": "Its id. Left out, the chat's only check.",
            },
            "state": {
                "type": "string",
                "enum": ["on", "paused", "ended"],
                "description": "paused stops it for now, and ended for good.",
            },
            "name": {"type": "string", "minLength": 1, "maxLength": 60},
            **CHANGED_SOURCE,
            **TELLING_FIELDS,
        },
        "required": [],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class _Change:
    before: ScheduledJob
    after: ScheduledJob


class CheckChanges:
    """The one tool that changes a check. Satisfies ToolProvider."""

    def __init__(self, parts: JobToolsParts) -> None:
        """Read and write the checks through `parts`."""
        self._parts = parts

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that stands, and that an undo takes back."""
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
                only_tells=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `check:` and the check's id, or that it is the chat's only one."""
        del name
        return f"check:{arguments.get('check', 'the only one')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the check as it is and as it would be, or why it can't be so."""
        now = self._parts.clock.now()
        change = await self._change(arguments, now)
        if not isinstance(change, _Change):
            return change
        before, after = change.before, change.after
        shown = after
        pauses = [job_state(job, now) for job in (before, after)] == ["on", "paused"]
        ends = job_state(after, now) == "ended"
        if pauses or ends:
            # The time of it is the press's, which the question can't know.
            shown = dataclasses.replace(after, paused_at=None, ended_at=None)
        return Plan(
            target=self.target(name, arguments),
            probe={
                "kind": _PROBE_KIND,
                "store": str(self._parts.folder),
                "id": before.id,
                "before": job_hash(job_json(before)),
                "after": job_hash(job_json(after)),
                "at": utc_text(now),
            },
            undo=put_check_back(before, after),
            whole={
                "job": job_json(shown),
                "pauses": pauses,
                "ends": ends,
                "check": None,
                "first_look": None,
                "replaces": job_json(before),
                "watch": to_plain(self._words(after, now)),
            },
            said=self._said(after, now),
            needs_no_yes=only_tells_more(before, after, now),
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Save the change, or change nothing and say why."""
        del name, confirmed
        probe = plan.probe or {}
        # Worked out again from the check as it is now, at the plan's time, so a
        # pause saves the job the probe looks for.
        at = datetime.fromisoformat(str(probe.get("at")))
        change = await self._change(arguments, at)
        if not isinstance(change, _Change):
            return change
        hashes = [job_hash(job_json(job)) for job in (change.before, change.after)]
        # The accounts' tools may have changed since the plan, and the check not.
        if hashes != [probe.get("before"), probe.get("after")]:
            return refused(MOVED)
        now = self._parts.clock.now()
        put = JobPut(change.after, hashes[0], run_that_calls(arguments))
        saved = await self._parts.saved.put(put, utc_text(now))
        if isinstance(saved, Failure):
            return refused(MOVED) if saved.kind == "conflict" else saved
        text = f"Changed the check {change.after.id}. {self._said(change.after, now)}"
        return ToolResult(text, is_error=False, effect="done")

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's check is saved as changed, or as it was.

        None for another tool's probe, and when the check is neither.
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

    async def _change(
        self, arguments: JsonObject, now: datetime
    ) -> _Change | ToolResult | Failure:
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        chat, named = str(arguments["from_chat"]), arguments.get("check")
        # What a check says it says in its own chat, so only there is it changed.
        every = [job for job in jobs if job.watch is not None and job.from_chat == chat]
        here = [job for job in every if self._parts.may_see(job)]
        if named is None:
            on = [job for job in here if job_state(job, now) != "ended"]
            before = on[0] if len(on) == 1 else None
        else:
            before = job_with_id(here, str(named))
        if before is None:
            return self._no_such(every, here, named)
        events = await self._parts.log.read(chat, 0)
        if isinstance(events, Failure):
            return events
        strange = strange_letters(words_given(arguments), events)
        if strange is not None:
            return refused(STRANGE_LETTERS.format(letters=strange))
        after = self._after(before, arguments, now)
        if isinstance(after, str):
            return refused(after)
        if after == before:
            return refused(NOTHING_NEW)
        # Two checks can come to one source by other ways, and each can still be
        # paused, renamed or ended.
        reads_anew = after.watch != before.watch or job_state(before, now) == "ended"
        same = same_source_check(after, here, now) if reads_anew else None
        if same is not None:
            return refused(HAS_ONE.format(id=same.id, words=self._said(same, now)))
        return _Change(before, after)

    def _no_such(
        self, every: list[ScheduledJob], here: list[ScheduledJob], named: JsonValue
    ) -> ToolResult:
        # One kept on this Mac is to the model as one that never was, and you are
        # shown that it was left out.
        ids = ", ".join(job.id for job in here) or "none"
        hidden = [job for job in every if job not in here]
        if named is None:
            text = WHICH_ONE.format(ids=ids)
        else:
            text = NO_SUCH_CHECK.format(id=named, ids=ids)
            hidden = [job for job in hidden if job.id == named]
        left_out = self._parts.left_out(hidden)
        return dataclasses.replace(refused(text), left_out=left_out)

    def _after(
        self, before: ScheduledJob, arguments: JsonObject, now: datetime
    ) -> ScheduledJob | str:
        after = before
        if any(key in arguments for key in _WATCHED):
            made = self._watching(before, arguments, now)
            if isinstance(made, str):
                return made
            after = made
        match arguments.get("state"):
            case "on":
                return turned_on(after, now)
            case "paused":
                return paused_from(after, now)
            case "ended":
                return ended(after, now)
            case _:
                return after

    def _watching(
        self, before: ScheduledJob, arguments: JsonObject, now: datetime
    ) -> ScheduledJob | str:
        if before.watch is None:
            raise ValueError("only a check is changed here")
        connected = self._parts.account_tools(before.private)
        by_clock = tuple(s for s in before.starts if not isinstance(s, OnEmail))
        was = WatchPlan(before.name, before.watch, by_clock, before.until, connected)
        plan = plan_asked(arguments, was, connected)
        if isinstance(plan, str):
            return plan
        # Words written after the chat read outside text may hold it.
        outside = before.outside or arguments.get("outside") is True
        base = dataclasses.replace(before, outside=outside)
        return checked_job(base, plan, now)

    def _words(self, job: ScheduledJob, now: datetime) -> WatchWords:
        connected = self._parts.account_tools(job.private)
        today = now.astimezone(ZoneInfo(job.zone)).date()
        return watch_words(job, connected, today)

    def _said(self, job: ScheduledJob, now: datetime) -> str:
        words = self._words(job, now).text
        off = off_words(job, now)
        return words if off is None else f"{words} {off}"
