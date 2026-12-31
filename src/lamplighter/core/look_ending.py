"""How a check's look says what it found: the tool it says it with, and what it said.

A look is a run that only reads, in a session nobody is shown. So nothing of its
reply counts: what it gives to this tool is all that comes out of it, and code
decides from there when you are told.
"""

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, time, tzinfo

from lamplighter.core.given_addresses import FETCH_THE_WEB
from lamplighter.core.job_ending import (
    MOST_LINE_CHARS,
    JobEnding,
    JobEndingKind,
    JobQuestion,
    job_ending,
)
from lamplighter.core.run_spec import LookRules, RunSpec
from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    RUN_END,
    Event,
    JsonObject,
    ToolEntry,
    ToolResult,
    ToolSpec,
    from_stored,
    saved_json,
    utc_text,
)

END_LOOK = "end_look"
# The rest of a long email or page, which a look can't leave unread.
_READ_ON = "read_output"
MOST_FINDINGS = 5
MOST_FINDING_CHARS = 400
# A day with no time on it lasts until the end of its working hours.
END_OF_A_DAY = time(17, 0)
NOTED = "Noted. Nobody reads a reply of yours, so write only: Done."

# The order of the fields is the order a model writes them in, the ones that
# decide the others first.
END_LOOK_SPEC = ToolSpec(
    name=END_LOOK,
    description=(
        "Say what this look found. Call it once, when you have looked at everything"
        " new. Nothing else you write reaches the person. ending is nothing_new when"
        " there is nothing to tell them, which is what most looks end with. It is"
        " done when you give findings. It is could_not_finish when you couldn't look"
        " at a part of it, such as a page or an account you couldn't reach. headline"
        ' says how things stand, such as "No free times yet".'
        " findings holds one entry for each thing they should be told, and is empty"
        " when there is none. In user_must say what they have to do, and in"
        " otherwise what goes wrong if they don't, only when something would stay"
        " stuck, be lost or go wrong unless they answer, decide, sign, pay or go"
        " there. When it only tells them how things are, leave both empty, however"
        ' urgent it sounds. Write to the person, as "you".'
    ),
    arguments_schema={
        "type": "object",
        "properties": {
            "ending": {
                "type": "string",
                "enum": ["done", "nothing_new", "could_not_finish"],
            },
            "headline": {"type": "string", "description": "At most eight words."},
            "findings": {
                "type": "array",
                "maxItems": MOST_FINDINGS,
                "items": {
                    "type": "object",
                    "properties": {
                        "topic": {
                            "type": "integer",
                            "description": (
                                "The number of the topic it is about, or 0 when you"
                                " were given no topics."
                            ),
                        },
                        "headline": {
                            "type": "string",
                            "description": "What happened, in at most eight words.",
                        },
                        "words": {
                            "type": "string",
                            "description": (
                                "What the person should know of it, in one or two"
                                " sentences."
                            ),
                        },
                        "user_must": {
                            "type": "string",
                            "description": (
                                "What they have to do, in a few words, or empty."
                            ),
                        },
                        "otherwise": {
                            "type": "string",
                            "description": (
                                "What goes wrong if they don't, in a few words, or"
                                " empty."
                            ),
                        },
                        "by": {
                            "type": "string",
                            "description": (
                                "When they must have acted by, in their local time, as"
                                " 2027-01-04T17:00, or 2027-01-04 for a whole day."
                                " Leave it out when nothing says so."
                            ),
                        },
                        "question": {
                            "type": "object",
                            "description": (
                                "One question that only they can answer and that this"
                                " can't go on without."
                            ),
                            "properties": {
                                "text": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 300,
                                },
                                "answers": {
                                    "type": "array",
                                    "description": "Ready answers they can press.",
                                    "items": {
                                        "type": "string",
                                        "minLength": 1,
                                        "maxLength": 80,
                                    },
                                    "minItems": 2,
                                    "maxItems": 3,
                                },
                            },
                            "required": ["text", "answers"],
                            "additionalProperties": False,
                        },
                    },
                    "required": [
                        "topic",
                        "headline",
                        "words",
                        "user_must",
                        "otherwise",
                    ],
                    "additionalProperties": False,
                },
            },
            "over": {
                "type": "boolean",
                "description": (
                    "True only when the words that say when this check is over hold"
                    " now."
                ),
            },
        },
        "required": ["ending", "headline", "findings"],
        "additionalProperties": False,
    },
)
END_LOOK_ENTRY = ToolEntry(
    spec=END_LOOK_SPEC,
    action_class="read",
    output_cap=500,
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
)


@dataclass(frozen=True, slots=True)
class LookFinding:
    """One thing a look found, in the model's words.

    `topic` is the number of its topic from 1, and 0 for a check with none. `by` is
    the local time or day you must have acted by, as the model wrote it.
    """

    topic: int
    headline: str
    words: str
    user_must: str = ""
    otherwise: str = ""
    by: str | None = None
    question: JobQuestion | None = None


@dataclass(frozen=True, slots=True)
class LookEnding:
    """What a look said at its end. Nothing checked it but its form."""

    ending: JobEndingKind
    headline: str
    findings: tuple[LookFinding, ...]
    over: bool = False


def look_run_spec(spec: RunSpec, look: LookRules) -> RunSpec:
    """Give the spec of a look, from the spec of its job's run. Pure.

    It has no memory, no helpers and none of the tools that ask you or write
    anything, since a look only reads. Its config id is worked out again, as a
    job's is.
    """
    hashed = saved_json({"look": spec.config_id, "tool": END_LOOK_SPEC})
    return replace(
        spec,
        config_id=hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        look=look,
        memory=None,
        sub_runs=(),
        artifact_types=(),
        asks_you=False,
        # Nobody reads its reply, so there is nothing in it to put right.
        max_repairs=0,
    )


def look_tools(
    entries: Sequence[ToolEntry], spec: RunSpec, look: LookRules
) -> tuple[ToolEntry, ...]:
    """Give the tools of a look, by name: reads of its accounts, or of its pages.

    One that reads an account has no web, so nothing in a stranger's email can
    make it send what it read to a page.
    """
    granted = {tool for each in spec.connector_sets for tool in each.tools}
    allowed = ({FETCH_THE_WEB} if look.pages else granted) | {_READ_ON}
    reads = [
        entry
        for entry in entries
        if entry.spec.name in allowed and entry.action_class == "read"
    ]
    return tuple(sorted((*reads, END_LOOK_ENTRY), key=lambda entry: entry.spec.name))


def answer_look(topics: int) -> Callable[[JsonObject], ToolResult]:
    """Give what answers a call of `end_look`: noted, or what is wrong with it."""

    def answer(arguments: JsonObject) -> ToolResult:
        wrong = _wrong(_given(arguments), topics)
        if wrong is None:
            return ToolResult(text=NOTED, is_error=False, effect="none")
        return ToolResult(text=wrong, is_error=True, effect="none", refused=True)

    return answer


def look_ending(calls: Sequence[CallRecord]) -> LookEnding | None:
    """Give what a look said last, or None when it never did.

    `calls` are the run's, oldest first. A call that was turned down said nothing.
    """
    for call in reversed(calls):
        name, _, arguments = call.key
        if name == END_LOOK and call.result is not None and not call.is_error:
            return _one_lined(_given(json.loads(arguments)))
    return None


def how_it_went(
    calls: Sequence[CallRecord], spec: RunSpec, until: str | None = None
) -> JobEnding | None:
    """Give how a job's run said it went, by the tool it had to say it with.

    A look's ending holds nothing for you to do: what it found is told by itself.
    """
    if spec.look is None:
        return job_ending(calls, until)
    said = look_ending(calls)
    if said is None:
        return None
    return JobEnding(
        ending=said.ending,
        headline=said.headline[:MOST_LINE_CHARS],
        over=until if said.over else None,
    )


def look_said(events: Sequence[Event]) -> LookEnding | None:
    """Give what a look said it found, from its session, or None when it never did."""
    ends = [event.payload for event in events if event.type == RUN_END]
    said = ends[-1].get("look_ending") if ends else None
    return None if said is None else from_stored(LookEnding, said)


def why_failed(said: LookEnding | None) -> str | None:
    """Give why a look that ended has failed all the same, or None for a good one."""
    if said is None:
        return "look:unsaid"
    return "look:could_not_finish" if said.ending == "could_not_finish" else None


def acted_by(text: str, zone: tzinfo) -> str:
    """Give the instant a finding's `by` names, read in the zone the look was told."""
    if "T" in text or " " in text:
        local = datetime.fromisoformat(text)
    else:
        local = datetime.combine(datetime.fromisoformat(text).date(), END_OF_A_DAY)
    # One that names an offset of its own means what it says.
    return utc_text(local if local.tzinfo is not None else local.replace(tzinfo=zone))


def _given(arguments: JsonObject) -> LookEnding:
    return from_stored(LookEnding, arguments)


def _wrong(said: LookEnding, topics: int) -> str | None:
    if said.ending == "nothing_new" and said.findings:
        return "ending is nothing_new and there are findings: give done, or none."
    if said.ending == "done" and not said.findings:
        return "ending is done and there are no findings: give nothing_new, or one."
    for found in said.findings:
        if topics and not 1 <= found.topic <= topics:
            return f"topic must be the number of a topic, from 1 to {topics}."
        if not found.headline.strip() or not found.words.strip():
            return "Each finding needs a headline and words."
        if found.by is not None and not _is_day_or_moment(found.by):
            return "by must be a local time as 2027-01-04T17:00, or a day."
    return None


def _is_day_or_moment(text: str) -> bool:
    # A year such as 9999, for a thing with no end, has no instant in every zone.
    try:
        return 2000 <= datetime.fromisoformat(text).year < 3000
    except ValueError:
        return False


def _one_lined(said: LookEnding) -> LookEnding:
    return replace(
        said,
        headline=_line(said.headline, MOST_LINE_CHARS),
        findings=tuple(_tidy(found) for found in said.findings[:MOST_FINDINGS]),
    )


def _tidy(found: LookFinding) -> LookFinding:
    must = _line(found.user_must, MOST_LINE_CHARS)
    otherwise = _line(found.otherwise, MOST_LINE_CHARS)
    # A model that can't say what goes wrong without you has only news.
    needs_you = bool(must and otherwise)
    return replace(
        found,
        headline=_line(found.headline, MOST_LINE_CHARS),
        words=_line(found.words, MOST_FINDING_CHARS),
        user_must=must if needs_you else "",
        otherwise=otherwise if needs_you else "",
    )


def _line(text: str, most: int) -> str:
    return " ".join(text.split())[:most]
