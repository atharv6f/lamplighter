"""The `set_up_check` tool: sets up a check in the chat, after you press Start.

The card shows the check as a sentence that code wrote from what it watches, so what
you say yes to is what its looks do. Start is a plain press: a check only reads what
is connected and tells you.
"""

import re
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from lamplighter.app.check_asked import (
    NEW_SOURCE,
    TELLING_FIELDS,
    checked_job,
    plan_asked,
    words_given,
)
from lamplighter.app.job_tools_parts import JobToolsParts, refused
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core.asking import ASKED
from lamplighter.core.event_types import REPLY_READY, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.job_state import job_state
from lamplighter.core.strange_letters import STRANGE_LETTERS, strange_letters
from lamplighter.core.watch_words import WatchWords, watch_words
from lamplighter.core.wish_to_be_told import names_only_a_source, wish_of
from lamplighter.ports import (
    RUN_STARTED,
    WEEKDAYS,
    AtTimes,
    Event,
    Failure,
    JobPut,
    JsonObject,
    Plan,
    ScheduledJob,
    ToldLine,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Watch,
    job_json,
    run_that_calls,
    to_plain,
    utc_text,
)

SET_UP_CHECK = "set_up_check"
NO_ZONE = (
    "No time zone is set, and a check tells by it. The person sets it in Settings."
)
NOT_HERE = (
    "A check lives in an ordinary chat, and this one is a job's or a coding session's."
    " The person can ask for it in a new chat."
)
ID_USED = "Another check took the id {id} just now. Try again."
HAS_ONE = (
    "This chat has a check on that already, {id}: {words} Change that one with"
    " change_check."
)
# A model that fills in a check guesses what is worth telling and doesn't notice. Asked
# beside the check whether they had said it, it answered yes 29 times of 31. So code
# turns the first try back once, unless you were asked something before it.
ASK_FIRST = (
    "Not set up yet. Most first tries guess what is worth telling, so hold it against"
    " their own words: what in them says which ones to leave out? In when the rent"
    " drops under $900 or when my order has shipped, the words do. In Tell me about my"
    " gym or Tell me when someone wants my sofa, they name only where it comes from or"
    " a kind of thing. Then only they know whether they want every one, only what they"
    " must act on, or only what is past some amount. If nothing in their words leaves"
    " anything out, ask that now with ask_you, with several, and with amounts in the"
    " answers where amounts matter. Topics that they didn't name are your guess, and no"
    " answer. If their words do leave something out, ask nothing and send this same"
    " call again."
    " Take nothing out of it that they did say."
)
ASK_NOW = (
    'Not set up yet. They wrote "{wish}", which names only what to watch, so how you'
    " would pick what is worth telling is a guess. Ask them that with ask_you, with"
    " several, and with amounts in the answers where amounts matter."
)
STARTED = (
    "Started the check {id}. {words} What it finds it tells here. The card shows all"
    " of this, so one short sentence is enough."
)
_STARTED_BEGINS = STARTED.partition("{")[0]
_PROBE_KIND = "check_saved"
_OUTPUT_CAP = 2_000
_MOST_ID_CHARS = 36
_SPEC = ToolSpec(
    SET_UP_CHECK,
    "Watch for something and tell the person in this chat when it comes: an email from"
    " someone, or a page that changes. Use it for whatever they want to hear of from"
    " now on, also only for a time such as a holiday. Words such as watch, keep an eye"
    " on, tell me when and while I'm away say so, and looking once now is not enough."
    " Use it, and not propose_job, when all they want is to be told."
    " A check needs four things: what to look at, what is worth telling, when to tell"
    " it, and what ends it. Fill in all four yourself first, from their words and good"
    " sense. Look up who people are in their email, and which page they mean with a web"
    " search, before you ask for an address. They see the whole check before it starts"
    " and can press any word to change it."
    " Ask with ask_you only if the check would be useless or would bother them often"
    " without the answer, and only they know it. That is mostly what is worth telling,"
    " when they named only a source that many things come from which they may not care"
    " about, such as my bank account, the school, a bill or answers to my ad. Then ask"
    " what should reach them, with several, before you call this. If their words say"
    " already what is worth telling, ask nothing. Ask one question at a time, the one"
    " that changes the check the most, and about one thing only. They can always type"
    " an answer of their own, so none of yours says that they will type something."
    " When more or less matters to them, the answers hold amounts, such as More than"
    " $10 higher. Never ask what they said already. Three questions at most, and most"
    " checks need none or one. You can't look into anyone else's phone or accounts: if"
    " the thing is there, ask how word of it reaches them, and never promise to watch"
    " it."
    " For a check of email, search it once first for what came last month that the"
    " check would have told, and give how many as last_month.",
    {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "minLength": 1,
                "maxLength": 60,
                "description": "A few words, such as The lease.",
            },
            **NEW_SOURCE,
            **TELLING_FIELDS,
            "last_month": {
                "type": "integer",
                "minimum": 0,
                "maximum": 1000,
                "description": "How often it would have told them last month, counted"
                " in a search of that email. Left out when you didn't search.",
            },
        },
        "required": ["name", "tells"],
        "additionalProperties": False,
    },
)


@dataclass(frozen=True, slots=True)
class _Asked:
    # The job of the check a call asks for, and how often it would have told you.
    # `turned_back` is what the model is told when it has to weigh first whether to ask
    # you something, or None.
    job: ScheduledJob
    last_month: int | None
    words: WatchWords
    turned_back: str | None


class CheckSetups:
    """The one tool that sets up a check. Satisfies ToolProvider.

    `zone` gives the zone you set, which a check's times are read in, or None.
    """

    def __init__(self, parts: JobToolsParts, zone: Callable[[], str | None]) -> None:
        """Save checks through `parts`."""
        self._parts = parts
        self._zone = zone
        # The ids whose apply has started and not ended, which `check` can't answer
        # for yet.
        self._applying: set[str] = set()

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a change that stands, and that only tells you."""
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
                only_tells=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `check:` and the check's name."""
        del name
        return f"check:{arguments.get('name')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a change, which is planned and applied."""
        del arguments, confirmed
        return refused(f"{name} is not a read.")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Give the check as it would be saved, or why it can't be."""
        asked = await self._asked(arguments)
        if not isinstance(asked, _Asked):
            return asked
        if asked.turned_back is not None:
            return refused(asked.turned_back)
        said = asked.words.text
        if asked.last_month is not None:
            said = f"{said} Last month: {asked.last_month}."
        store = str(self._parts.folder)
        return Plan(
            target=self.target(name, arguments),
            probe={"kind": _PROBE_KIND, "store": store, "id": asked.job.id},
            undo=None,
            whole={
                "job": job_json(asked.job),
                "check": None,
                "first_look": None,
                "last_month": asked.last_month,
                "watch": to_plain(asked.words),
            },
            said=said,
        )

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Save the check, or change nothing and say why."""
        del name, confirmed
        planned = str((plan.probe or {}).get("id"))
        self._applying.add(planned)
        try:
            return await self._started(arguments, planned)
        finally:
            self._applying.discard(planned)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether the probe's check is saved, or None for another probe.

        None too while its apply is in flight, as the port asks.
        """
        store = str(self._parts.folder)
        mine = probe.get("kind") == _PROBE_KIND and probe.get("store") == store
        if not mine or probe.get("id") in self._applying:
            return None
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return None
        return probe.get("id") in {job.id for job in jobs}

    async def _started(
        self, arguments: JsonObject, planned: str
    ) -> ToolResult | Failure:
        # Looked at again: the ids used and the accounts may have changed while the
        # card was open.
        asked = await self._asked(arguments)
        if not isinstance(asked, _Asked):
            return asked
        if asked.job.id != planned:
            return refused(ID_USED.format(id=planned))
        put = JobPut(asked.job, None, run_that_calls(arguments))
        saved = await self._parts.saved.put(put, utc_text(self._parts.clock.now()))
        if isinstance(saved, Failure):
            used = saved.kind == "conflict"
            return refused(ID_USED.format(id=planned)) if used else saved
        text = STARTED.format(id=planned, words=asked.words.text)
        return ToolResult(text, is_error=False, effect="done")

    async def _asked(self, arguments: JsonObject) -> _Asked | ToolResult | Failure:
        chat = str(arguments["from_chat"])
        events = await self._parts.log.read(chat, 0)
        if isinstance(events, Failure):
            return events
        if not may_live_in(events):
            return refused(NOT_HERE)
        used = await self._parts.saved.used_ids()
        if isinstance(used, Failure):
            return used
        jobs = await set_up_jobs(self._parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        strange = strange_letters(words_given(arguments), events)
        if strange is not None:
            return refused(STRANGE_LETTERS.format(letters=strange))
        job = self._job_of(arguments, chat, used)
        if isinstance(job, str):
            return refused(job)
        now = self._parts.clock.now()
        # One that this chat may not know of is not told of, so there may be two.
        others = [
            each
            for each in jobs
            if each.from_chat == chat and self._parts.may_see(each)
        ]
        same = same_source_check(job, others, now)
        if same is not None:
            return refused(
                HAS_ONE.format(id=same.id, words=self._words(same, now).text)
            )
        last_month = _counted(arguments, job.watch, events)
        return _Asked(job, last_month, self._words(job, now), _turned_back(events))

    def _job_of(
        self, arguments: JsonObject, chat: str, used: Collection[str]
    ) -> ScheduledJob | str:
        zone = self._zone()
        if zone is None:
            return NO_ZONE
        private = arguments.get("private") is True
        plan = plan_asked(arguments, None, self._parts.account_tools(private))
        if isinstance(plan, str):
            return plan
        # All but these fields is worked out from what the check watches.
        bare = ScheduledJob(
            id=new_id(plan.name, used),
            name=plan.name,
            zone=zone,
            starts=(AtTimes(("08:00",), WEEKDAYS),),
            told=(ToldLine(plan.name),),
            channel="terminal",
            private=private,
            outside=arguments.get("outside") is True,
            from_chat=chat,
        )
        return checked_job(bare, plan, self._parts.clock.now())

    def _words(self, job: ScheduledJob, now: datetime) -> WatchWords:
        connected = self._parts.account_tools(job.private)
        today = now.astimezone(ZoneInfo(job.zone)).date()
        return watch_words(job, connected, today)


def new_id(name: str, used: Collection[str]) -> str:
    """Give an id made of the check's name that no job has or had."""
    words = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    base = words if re.match(r"[a-z]", words) else f"check-{words}".strip("-")
    base = base[:_MOST_ID_CHARS].strip("-")
    if base not in used:
        return base
    number = next(n for n in range(2, len(used) + 3) if f"{base}-{n}" not in used)
    return f"{base}-{number}"


def may_live_in(events: Sequence[Event]) -> bool:
    """Say whether a check may live in the chat of these events.

    A job's chat and a helper's are about the job or the task, and a coding session's
    about its copy, so what a check found would stand among other things there.
    """
    if not events:
        return False
    began = events[0].payload
    runs = (event.payload for event in events if event.type == RUN_STARTED)
    coding = any(run.get("workspace") is not None for run in runs)
    return not (coding or began.get("job") or began.get("parent"))


def same_source_check(
    job: ScheduledJob, others: Sequence[ScheduledJob], now: datetime
) -> ScheduledJob | None:
    """Give the check of `others` that reads what `job` would, or None."""
    return next(
        (
            each
            for each in others
            if each.watch is not None
            and job.watch is not None
            and each.id != job.id
            and job_state(each, now) != "ended"
            and _share_a_source(each.watch, job.watch)
        ),
        None,
    )


def _share_a_source(one: Watch, other: Watch) -> bool:
    if one.account != other.account:
        return False
    ats = [{each.at.casefold() for each in watch.looks_at} for watch in (one, other)]
    return bool(ats[0] & ats[1]) or (one.is_wide and other.is_wide)


def _turned_back(events: Sequence[Event]) -> str | None:
    # Since the chat's last check started: what was asked for that one says nothing of
    # the next. Each text is given once, so a model that is sure gets its check.
    told: list[str] = []
    for event in reversed(events):
        if event.type == REPLY_READY and event.payload.get("run_detail") == ASKED:
            return None
        if event.type == TOOL_RESULT:
            text = str(event.payload.get("text"))
            if text.startswith(_STARTED_BEGINS):
                break
            told.append(text)
    if ASK_FIRST not in told:
        return ASK_FIRST
    wish = wish_of(events)
    now = ASK_NOW.format(wish=wish)
    return now if names_only_a_source(wish) and now not in told else None


def _counted(
    arguments: JsonObject, watch: Watch | None, events: Sequence[Event]
) -> int | None:
    # How often it would have told you, kept only when a tool of the account really
    # answered in this turn: a number the model made up looks like any other.
    count = arguments.get("last_month")
    if not isinstance(count, int) or watch is None or watch.account is None:
        return None
    run, of_it = arguments["from_run"], f"{watch.account}__"
    turn = [event for event in events if event.run_id == run]
    calls = [event for event in turn if event.type == TOOL_INTENT]
    looks = {
        each.event_id for each in calls if str(each.payload["name"]).startswith(of_it)
    }
    answered = any(
        event.type == TOOL_RESULT
        and event.cause in looks
        and event.payload.get("is_error") is False
        for event in turn
    )
    return count if answered else None
