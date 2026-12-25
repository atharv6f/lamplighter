"""The short look by a model at one chat: what it is asked, and how it answers. Pure.

The look is one model call with one tool, `choose_offer`, and no other: it
reads nothing and runs nothing. It is shown what the person typed, as
numbered lines, what the app itself knows, and the offers that code found a
reason for. It never sees the reply, or what a page or a mail said, since
those could ask for an offer. It picks one offer or none, and points at the
line that shows it, so the words an offer rests on are always the person's
message. A short text they pasted can't be told from their own words, and a
page's address is shown, which can hold words too.
"""

import re
import string
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from lamplighter.core.arguments_check import problems
from lamplighter.core.harness_texts import OFFER_CONDITIONS, OFFER_LOOK_SYSTEM
from lamplighter.core.offer_moment import Moment, Reason, Typed
from lamplighter.core.offer_reasons import job_in_use, same_requests, sentences
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import tool_calls
from lamplighter.ports import (
    ErrorEvent,
    Failure,
    JsonObject,
    Message,
    ModelRequest,
    TextPart,
    ToolSpec,
)

CHOOSE_OFFER = "choose_offer"
NOTHING = "nothing"
# A look that thinks for longer ends with no choice.
MAX_OUTPUT = 1_500
DEADLINE_MS = 120_000
SOURCE = "offer_look"
# The newest lines are kept, of this chat and of earlier ones each.
MOST_LINES = 20
MOST_WHY_CHARS = 300
_LETTERS = string.ascii_lowercase
# A reply that says no or not yet. The model is told only that, never the reply.
_NOT_YET = re.compile(r"\b(no|not|none|still|yet)\b|n't\b", re.I)


@dataclass(frozen=True, slots=True)
class Line:
    """One thing the person typed. `day` is None when it was in this chat, that day."""

    text: str
    day: date | None = None


@dataclass(frozen=True, slots=True)
class Look:
    """What one look shows of a chat: the offers to choose from, and the lines."""

    moment: Moment
    reasons: tuple[Reason, ...]
    lines: tuple[Line, ...]


@dataclass(frozen=True, slots=True)
class Chosen:
    """The offer the model chose, and the line it pointed at."""

    reason: Reason
    line: Line


def look_at(moment: Moment, reasons: Sequence[Reason]) -> Look:
    """Give what a look shows of the chat, for these offers. There must be one."""
    mine = [Line(s) for said in moment.said for s in sentences(said)]
    earlier = [Line(t.text, t.day) for t in _rested_on(moment, reasons)]
    return Look(
        moment,
        tuple(reasons[: len(_LETTERS)]),
        (*mine[-MOST_LINES:], *earlier[-MOST_LINES:]),
    )


def look_request(look: Look) -> ModelRequest:
    """Give the one request of a look."""
    return ModelRequest(
        system=(OFFER_LOOK_SYSTEM,),
        messages=(Message(role="user", parts=(TextPart(text=_question(look)),)),),
        tools=(_choose_offer(look),),
        max_output=MAX_OUTPUT,
        cache_hints=(),
        deadline_ms=DEADLINE_MS,
        retries=0,
    )


def read_look(look: Look, reply: Reply) -> Chosen | None | Failure:
    """Give the offer the reply chose, or None when it chose nothing.

    A failed call gives its own failure. A reply that is not one call to
    `choose_offer` that fits its schema is `invalid_input`, as is one that
    thought until its output ran out.
    """
    if isinstance(reply.end, ErrorEvent):
        return reply.end.failure
    calls = tool_calls(reply)
    if len(calls) != 1 or calls[0].name != CHOOSE_OFFER:
        return _unread(f"it stopped at {reply.end.reason} with {len(calls)} calls")
    arguments = calls[0].arguments
    if arguments is None:
        return _unread("its arguments were not valid JSON")
    found = problems(_choose_offer(look).arguments_schema, arguments)
    if found:
        return _unread("; ".join(found))
    letter, line = str(arguments["offer"]), int(str(arguments["line"]))
    if letter == NOTHING:
        return None
    return Chosen(look.reasons[_LETTERS.index(letter)], look.lines[line - 1])


def _unread(why: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"The look gave no choice: {why}.",
        source=SOURCE,
    )


def _rested_on(moment: Moment, reasons: Sequence[Reason]) -> list[Typed]:
    """Give the earlier messages these offers rest on, oldest first."""
    kinds = {reason.kind for reason in reasons}
    same = same_requests(moment) if kinds & {"repeat", "skill"} else []
    days = {typed.day for typed in same}
    return [
        typed
        for typed in moment.past
        if typed in same
        or ("skill" in kinds and typed.day in days)
        or ("watch" in kinds and any(page in moment.pages for page in typed.pages))
    ]


def _question(look: Look) -> str:
    """Write what the model reads: their lines, what the app knows, the offers."""
    told = [f"Today is {_day_name(look.moment.day)} {look.moment.day:%Y}.", ""]
    numbered = list(enumerate(look.lines, 1))
    told.append("They typed in this chat:")
    told += [f"{n}. {line.text}" for n, line in numbered if line.day is None]
    if look.moment.pasted:
        told.append("(They also pasted a text, left out here.)")
    earlier = [
        f"{n}. ({_day_name(line.day)}) {' '.join(line.text.split())}"
        for n, line in numbered
        if line.day is not None
    ]
    if earlier:
        told += ["", "They typed in earlier chats:", *earlier]
    known = _known(look)
    if known:
        told += ["", "The app knows:", *(f"- {fact}" for fact in known)]
    told += ["", "Offers:"]
    for letter, reason in zip(_LETTERS, look.reasons, strict=False):
        told.append(f"{letter}. {reason.text} ({OFFER_CONDITIONS[reason.kind]})")
    return "\n".join([*told, NOTHING])


def _day_name(day: date) -> str:
    """Write a day such as `Friday 4 December`."""
    return f"{day:%A} {day.day} {day:%B}"


def _known(look: Look) -> list[str]:
    """Say what the app itself knows, with no word of a page, a mail or the reply."""
    moment = look.moment
    found: list[str] = []
    job = job_in_use(moment)
    if job is not None:
        found.append(
            f"This chat is about a result of their job '{job.name}: {job.brief}'."
        )
    if moment.skill is not None:
        found.append(f"The answer was made with their skill '{moment.skill}'.")
    found += [
        f"Their {reason.about} isn't connected, so the app could not look there."
        for reason in look.reasons
        if reason.kind == "connect"
    ]
    watched = any(reason.kind == "watch" for reason in look.reasons)
    # Only the first sentence answers. A later one may hold any "no".
    if watched and _NOT_YET.search(next(iter(sentences(moment.reply)), "")):
        found.append("The app's answer was: no, or not yet.")
    return found


def _choose_offer(look: Look) -> ToolSpec:
    """Allow only an offer of the list or nothing, and only a line that is there."""
    schema: JsonObject = {
        "type": "object",
        "additionalProperties": False,
        "required": ["why", "offer", "line"],
        "properties": {
            "why": {
                "type": "string",
                "maxLength": MOST_WHY_CHARS,
                "description": "One short sentence on the condition.",
            },
            "offer": {
                "type": "string",
                "enum": [*_LETTERS[: len(look.reasons)], NOTHING],
            },
            "line": {
                "type": "integer",
                "minimum": 1,
                "maximum": len(look.lines),
                "description": "The number of the line that shows it best.",
            },
        },
    }
    return ToolSpec(
        name=CHOOSE_OFFER,
        description="Choose the offer that fits, or nothing.",
        arguments_schema=schema,
    )
