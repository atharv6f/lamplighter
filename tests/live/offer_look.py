"""The short look by the model at one chat: what it reads, what it may answer.

A first version of the idea, for measuring it. The app does not use it.
"""

import re
import string
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import JsonObject
from tests.live.offer_reasons import (
    NOT_YET,
    Chat,
    Past,
    Reason,
    coming_dates,
    same_requests,
    shown,
    was_refused,
)

ASK = """\
An assistant app has just answered a person. It can put one small offer under the \
answer, which the person did not ask for. You decide which offer fits, or that none \
does.

You see what the person typed, as numbered lines, what the app knows, and the offers. \
Look at the offers one by one: is the condition in brackets true, going by the lines \
and by what the app knows? Choose the offer whose condition is clearly true. If none \
is, choose nothing, because an offer they don't need annoys them.

why: one short sentence on the condition.
line: the number of the line that shows it best."""

# What has to be true for each kind, shown only beside an offer of that kind.
WHEN = {
    "repeat": "they will need the same answer, brought up to date, again and again. "
    "Not a piece of work that ends one day, such as a fix, a text, a delivery or an "
    "illness, and not a new subject each time",
    "later": "they wait for something that isn't out, open or decided yet, and the day "
    "is when it will be. Not if they or someone else will look themselves",
    "watch": "they keep asking whether one thing on the page has changed. Not if they "
    "look up something else each time",
    "remember": "a line tells a lasting fact about the person, such as their home, "
    "work, health or a habit. Not today's mood, place or plan, not somebody else's "
    "wish, and not a story",
    "replace_fact": "what they typed makes this saved fact untrue",
    "skill": "they explained the same way of working in an earlier chat too",
    "change_job": "they want the job's results to be different, for example in time, "
    "form or content. Not a question about this result",
    "check": "they say that its result was wrong",
    "change_skill": "they say how it should always be done, not just this time",
    "connect": "they asked for something of their own in that account. Not a question "
    "about the product",
    "stronger": "the work failed",
    "undo": "the work failed after files were changed",
    "next": "they asked what is new or needs them, and one thing does",
}


@dataclass(frozen=True)
class Line:
    """One numbered line of theirs. `day` is None for this chat."""

    text: str
    day: str | None


def day_name(past: Past) -> str:
    """Write the day of an earlier message, such as `Friday 4 December`."""
    return f"{past.day:%A} {shown(past.day)}"


def lines_of(chat: Chat, reasons: Sequence[Reason]) -> list[Line]:
    """Give the lines the model may point at: this chat's sentences, then earlier ones.

    It points at a line, so the words are always theirs, letter for letter.
    """
    mine = [s for text in chat.said for s in re.split(r"(?<=[.?!])\s+", text) if s]
    return [
        *(Line(text, None) for text in mine),
        *(Line(p.text, day_name(p)) for p in earlier(chat, reasons)),
    ]


def earlier(chat: Chat, reasons: Sequence[Reason]) -> list[Past]:
    """Give the earlier messages that an offer rests on."""
    kinds = {reason.kind for reason in reasons}
    chosen = [p for p in chat.past if p.used in chat.used] if "watch" in kinds else []
    if kinds & {"repeat", "skill"}:
        days = {p.day for p in same_requests(chat)}
        mine = same_requests(chat) if "skill" not in kinds else chat.past
        chosen += [p for p in mine if p.day in days and p not in chosen]
    return chosen


def known(chat: Chat, reasons: Sequence[Reason]) -> list[str]:
    """Say what the app itself knows.

    Of a page, a mail or the answer it holds at most a bare date and a sender's name.
    """
    kinds = {reason.kind for reason in reasons}
    found: list[str] = []
    if chat.state == "failed_twice":
        found.append("The work failed its check twice.")
    if chat.state == "failed_after_files":
        found.append(f"{chat.files} files changed, then the check failed.")
    found += [
        f"This chat is about a result of their job '{job}'."
        for job in chat.jobs
        if chat.job and job.startswith(chat.job)
    ]
    if chat.skill:
        found.append(f"The answer was made with their skill '{chat.skill}'.")
    found += [
        f"Their {reason.key} isn't connected, so the app could not look there."
        for reason in reasons
        if reason.kind == "connect"
    ]
    if kinds & {"later", "watch"} and NOT_YET.search(chat.reply):
        days = [shown(day) for day in coming_dates(chat.reply, chat.day)]
        named = f" It named {days[0]} as the day." if days else ""
        found.append(f"The app's answer was: no, or not yet.{named}")
    if chat.waits:
        found.append(f"One thing waits for them. The next step: {chat.waits}.")
    return found


def question(
    chat: Chat, reasons: Sequence[Reason], lines: Sequence[Line], facts: Sequence[str]
) -> str:
    """Write what the model reads: their lines, what the app knows, the offers."""
    told = [f"Today is {chat.day:%A} {shown(chat.day)} {chat.day:%Y}.", ""]
    numbered = list(enumerate(lines, 1))
    told += ["They typed in this chat:"]
    told += [f"{number}. {line.text}" for number, line in numbered if not line.day]
    if chat.pasted:
        told.append("(They also pasted a text, left out here.)")
    if any(line.day for line in lines):
        told += ["", "They typed in earlier chats:"]
        told += [f"{n}. ({line.day}) {line.text}" for n, line in numbered if line.day]
    if facts:
        told += ["", "The app knows:", *(f"- {fact}" for fact in facts)]
    told += ["", "Offers:"]
    for letter, reason in zip(string.ascii_lowercase, reasons, strict=False):
        told.append(f"{letter}. {reason.text} ({WHEN[reason.kind]})")
    return "\n".join([*told, "nothing"])


def schema(reasons: Sequence[Reason], lines: Sequence[Line]) -> JsonObject:
    """Allow only the offers of the list or nothing, and only a line that is there."""
    letters = list(string.ascii_lowercase[: len(reasons)])
    return {
        "type": "object",
        "properties": {
            "why": {"type": "string", "maxLength": 300},
            "offer": {"type": "string", "enum": [*letters, "nothing"]},
            "line": {"type": "integer", "enum": [*range(1, len(lines) + 1)]},
        },
        "required": ["why", "offer", "line"],
        "additionalProperties": False,
    }


def settled_by_code(reasons: Sequence[Reason]) -> Reason | None:
    """Give an offer that rests on the app's own record alone, so needs no look."""
    return next((r for r in reasons if r.kind in ("stronger", "undo")), None)


def offer_of(
    chat: Chat, reasons: Sequence[Reason], lines: Sequence[Line], answer: JsonObject
) -> tuple[Reason | None, str]:
    """Check the model's pick with code. Gives the offer, or why there is none."""
    letter = str(answer.get("offer", "nothing"))
    if letter == "nothing":
        return None, "the model chose nothing"
    picked = reasons[string.ascii_lowercase.index(letter)]
    words = lines[int(str(answer["line"])) - 1].text
    if was_refused(chat, picked.kind, words):
        return None, "refused before"
    return picked, words


def is_right(chat: Chat, offer: Reason, theirs: str) -> bool:
    """Say whether an offer is the one the chat deserves, about the right thing."""
    if offer.kind not in chat.want:
        return False
    seen = f"{offer.text} {theirs}".lower()
    # Only a fact and a changed fact can be the right kind about the wrong thing. For
    # every other kind there is one thing in the chat that the offer can be about.
    named = {"remember", "replace_fact"}
    return offer.kind not in named or any(a.lower() in seen for a in chat.about)
