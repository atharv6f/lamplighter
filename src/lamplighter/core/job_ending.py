"""How a job's run says it went: the tool it says it with, and what it said.

A run ends the same way whether it did the job or only wrote that it
couldn't: with a whole reply. Only the model knows which it was, so a job's
run is given one more tool to say it with, and is asked for it once when it
ends without. What it says is the model's word and never a check's: it can
show that a job wasn't done, and never that one was.

It also says what only you can do now, if anything. What a run brings is
mostly news, and only a thing that would stay stuck or go wrong without you
belongs with what needs you.
"""

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, cast

from lamplighter.core.connect_app import CONNECT_APP_SPEC
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    Failure,
    JsonObject,
    NextStep,
    Plan,
    ScheduledJob,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
    from_stored,
    json_in_order,
    to_plain,
)

END_JOB = "end_job"
type JobEndingKind = Literal["done", "nothing_new", "could_not_finish"]

# These words were measured with a model on this Mac: see
# `tests/live/test_job_endings.py`. Change one only with a new measurement.
END_JOB_SPEC = ToolSpec(
    name=END_JOB,
    description=(
        "Say how this job went. Call it once, when the work is over and before your"
        " last reply. ending is done when you did all that was asked, also when what"
        " you found is bad news. It is nothing_new when you looked and there is"
        " nothing to report. It is could_not_finish when any part of it couldn't be"
        " done, such as an account, a page or a file you couldn't reach, and the"
        " headline then names what was missing."
        " user_must and otherwise are for what needs the user, and most runs leave"
        " both empty. Ask yourself: if they never saw this, what would happen? Fill"
        " them in when something would stay stuck, be lost or go wrong for them, that"
        " only they can prevent by answering, deciding, signing, paying, going there"
        " or signing in: user_must says what they have to do, and otherwise what goes"
        " wrong if they don't. It's the same when they asked to be told once a thing"
        " is there to take, and now it's there and won't wait. Leave both empty when"
        " it's done, when you or someone else will do it, when it only tells how"
        " things are, however urgent it sounds, when they could do more but nothing is"
        " lost if they don't, as with an offer or anything you'd put as \"if you"
        ' want", and when a check would be good to make but nothing says something'
        " is wrong. What you couldn't find or do yourself goes in the headline, and"
        " in user_must only when you can't go on before they sign in or decide."
        " stands, next, question and over are for a job that goes on over many"
        " runs. Leave out each that has nothing new to say, and write each to the"
        ' person, as "you".'
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "ending": {
                "type": "string",
                "enum": ["done", "nothing_new", "could_not_finish"],
            },
            "headline": {"type": "string", "description": "At most eight words."},
            "user_must": {
                "type": "string",
                "description": "What the user has to do, in a few words, or empty.",
            },
            "otherwise": {
                "type": "string",
                "description": "What goes wrong if they don't, in a few words, or"
                " empty.",
            },
            "stands": {
                "type": "string",
                "description": (
                    "Where the whole job stands now, in one or two sentences: what is"
                    " settled and what is still open. Only when that changed."
                ),
            },
            "next": {
                "type": "array",
                "description": (
                    "All that comes next in this job, soonest first. Only when that"
                    " changed. An empty list says that nothing does."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "date": {
                            "type": "string",
                            "description": "Its day, as 2027-01-04, when it has one.",
                        },
                    },
                    "required": ["text"],
                    "additionalProperties": False,
                },
            },
            "question": {
                "type": "object",
                "description": (
                    "One question that only the person can answer and that the job"
                    " can't go on without. It is shown under your reply, so don't ask"
                    " it there too, nor name it in user_must. Never ask again what is"
                    " still open, nor whether the job should go on or what it should"
                    " do next."
                ),
                "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": 300},
                    "answers": {
                        "type": "array",
                        "description": "Ready answers they can press.",
                        "items": {"type": "string", "minLength": 1, "maxLength": 80},
                        "minItems": 2,
                        "maxItems": 3,
                    },
                },
                "required": ["text", "answers"],
                "additionalProperties": False,
            },
            "over": {
                "type": "boolean",
                "description": (
                    "True only when the words that say when this job is over hold now."
                ),
            },
        },
        "required": ["ending", "headline", "user_must", "otherwise"],
        "additionalProperties": False,
    },
)
NOTED = "Noted. Now write the whole reply for the person to read."
# What a policy reads as the thing the call touches.
_TARGET = "job"
# Each is one line in a list or on a card. A model asked for a few words may
# still write a paragraph.
MOST_LINE_CHARS = 120

_ENTRY = ToolEntry(
    spec=END_JOB_SPEC,
    action_class="read",
    output_cap=len(NOTED),
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
)


@dataclass(frozen=True, slots=True)
class JobQuestion:
    """What a job's run asks you and only you know, with its ready answers."""

    text: str
    answers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class JobEnding:
    """How a job's run said it went, in the model's own words. Nothing checked it.

    `user_must` is what only you can do now and `otherwise` what goes wrong if
    you don't. Both are empty for news.
    `stands` and `next` say where the whole job stands, each None when the run
    left it as it was. `question` is what it asks you. `over` holds the words
    that say when the job is over, when the run said that they hold now.
    """

    ending: JobEndingKind
    headline: str
    user_must: str = ""
    otherwise: str = ""
    stands: str | None = None
    next: tuple[NextStep, ...] | None = None
    question: JobQuestion | None = None
    over: str | None = None


@dataclass(frozen=True, slots=True)
class _Given:
    # The arguments of a call of `end_job`, which the schema has checked.
    ending: JobEndingKind
    headline: str
    user_must: str = ""
    otherwise: str = ""
    stands: str | None = None
    next: tuple[NextStep, ...] | None = None
    question: JobQuestion | None = None
    over: bool = False


def is_yours_to_do(said: JobEnding) -> bool:
    """Say whether a run left you something to do.

    Both halves have to be there: a model that can't say what goes wrong
    without you has only news.
    """
    return bool(said.user_must and said.otherwise)


def job_run_spec(spec: RunSpec) -> RunSpec:
    """Give the spec of a job's run, which has two tools of its own. Pure.

    One says how it went, and one asks you for an app it needs. Its config id is
    worked out from `spec`'s and the tools, so a job's run found open after their
    words changed is ended, and not carried on under words it did not start with.
    """
    hashed = json_in_order(
        {"job": spec.config_id, "tools": [END_JOB_SPEC, CONNECT_APP_SPEC]}
    )
    config_id = hashlib.sha256(hashed.encode("utf-8")).hexdigest()
    return replace(spec, config_id=config_id, for_job=True)


def with_end_job(
    entries: Sequence[ToolEntry], ending: ToolEntry | None = None
) -> tuple[ToolEntry, ...]:
    """Give the entries with the tool that says how the job went, by name.

    `ending` is another such tool than `end_job`. Raises ValueError when another
    tool has its name, since a call could then reach either one.
    """
    added = ending or _ENTRY
    name = added.spec.name
    if any(entry.spec.name == name for entry in entries):
        raise ValueError(f"a tool is named {name}, which a job's run uses: rename it")
    return tuple(sorted((*entries, added), key=lambda entry: entry.spec.name))


def words_that_end(job: ScheduledJob) -> str | None:
    """Give the words that say when the job is over, or None when nothing ends it.

    Words that held once, and on which you kept the job going, end it no more.
    """
    words = None if job.until is None else job.until.words
    return None if words == job.kept_on else words


def job_ending(
    calls: Sequence[CallRecord], until: str | None = None
) -> JobEnding | None:
    """Give what the run said last of how its job went, or None when it never did.

    `calls` are the run's, oldest first. A call that failed, as when its
    arguments were wrong, said nothing. `until` are the words that say when
    the job is over: a job with none is never said to be over.
    """
    for call in reversed(calls):
        name, _, arguments = call.key
        if name == END_JOB and call.result is not None and not call.is_error:
            return _said_in(json.loads(arguments), until)
    return None


def saved_ending(said: JobEnding) -> JsonObject:
    """Give what a run said as its end saves it, without what it left out."""
    fields = cast(JsonObject, to_plain(said))
    return {name: value for name, value in fields.items() if value is not None}


def _said_in(arguments: JsonObject, until: str | None) -> JobEnding:
    # Each text becomes one line, since each is shown as one.
    given = from_stored(_Given, arguments)
    asked = given.question
    if asked is not None:
        answers = tuple(map(_one_line, asked.answers))
        asked = JobQuestion(_one_line(asked.text), answers)
        # The schema counts characters, so one of blanks only gets here.
        asked = asked if all((asked.text, *answers)) else None
    return JobEnding(
        ending=given.ending,
        headline=_one_line(given.headline)[:MOST_LINE_CHARS],
        user_must=_one_line(given.user_must)[:MOST_LINE_CHARS],
        otherwise=_one_line(given.otherwise)[:MOST_LINE_CHARS],
        # A model that fills in every field leaves this one blank for nothing new.
        stands=_one_line(given.stands or "") or None,
        next=None
        if given.next is None
        else tuple(replace(step, text=_one_line(step.text)) for step in given.next),
        question=asked,
        over=until if given.over else None,
    )


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _noted(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult(text=NOTED, is_error=False, effect="none")


class WithJobEnd:
    """A provider's tools, with the one that ends a job's run answered here.

    A ToolProvider. The answer only sends the model on to its reply: what the
    call said is read from the saved call when the run ends.
    """

    def __init__(
        self,
        tools: ToolProvider,
        ending: ToolEntry = _ENTRY,
        answer: Callable[[JsonObject], ToolResult] = _noted,
    ) -> None:
        """Answer `ending` with `answer`, and leave every other call to `tools`."""
        self._tools = tools
        self._ending = ending
        self._answer = answer

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries and the ending tool's, by name."""
        return with_end_job(self._tools.list_tools(), self._ending)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the job as what the ending touches, or the provider's target."""
        ends = name == self._ending.spec.name
        return _TARGET if ends else self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Send the model on to its reply, or run the provider's read."""
        if name == self._ending.spec.name:
            return self._answer(arguments)
        return await self._tools.call(name, arguments, confirmed)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the provider's change."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the provider's change."""
        return await self._tools.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)
