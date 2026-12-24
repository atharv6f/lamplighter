"""The short look by the model at one chat: what it reads, what it may answer.

A first version of the idea, for measuring it. The app does not use it.
"""

import string
from collections.abc import Sequence

from lamplighter.core.your_words import quote_found
from lamplighter.ports import JsonObject
from tests.live.offer_reasons import Chat, Reason, same_requests, was_refused

ASK = """\
An assistant app has just answered a person. You decide whether one small offer \
goes under the answer. They did not ask for an offer. An offer they don't need \
annoys them more than a missing one, so when in doubt choose nothing.

You see what the person typed and a list of offers. Choose an offer only if their \
own words show that they need it. Then copy those words exactly from this chat."""

# What has to be true for each kind, shown only beside an offer of that kind.
WHEN = {
    "repeat": "only if they will need the same answer, brought up to date, again and "
    "again. Not for steps of one piece of work, and not for a new subject each time",
    "later": "only if they wait for something that isn't out or decided yet, and will "
    "be known on that day. Not if the date itself was the answer",
    "watch": "only if they wait for the page to change. Not if they read it to learn",
    "remember": "only for a fact about them, their home, work or family that will "
    "still be true in a year. Not for today's mood, place or plan, and not for a story",
    "replace_fact": "only if what they said makes this saved fact untrue",
    "skill": "only if they explained the same way of working before",
    "change_job": "only if they want its next results to be different",
    "check": "only if they say that its result was wrong",
    "change_skill": "only if they want it done differently every time, not just now",
    "connect": "only if the answer needs their own things in that account",
    "stronger": "only if the work failed",
    "undo": "only if the work failed after files were changed",
    "next": "only if someone waits for them",
}


def question(chat: Chat, reasons: Sequence[Reason], earlier: Sequence[str]) -> str:
    """Write what the model reads: their messages, then what may be offered."""
    lines = [f"Today is {chat.day:%A} {chat.day.day} {chat.day:%B %Y}.", ""]
    if earlier:
        lines += ["They typed in earlier chats:", *earlier, ""]
    lines += ["They typed in this chat:", *(f'- "{text}"' for text in chat.said)]
    if chat.pasted:
        lines.append("- (a text they pasted, left out here)")
    lines += [*record(chat), "", "Offers:"]
    for letter, reason in zip(string.ascii_lowercase, reasons, strict=False):
        lines.append(f"{letter}. {reason.text} ({WHEN[reason.kind]})")
    return "\n".join([*lines, "nothing (right for most answers)"])


def record(chat: Chat) -> list[str]:
    """Say what the app itself knows about the answer it gave."""
    known = {
        "failed_twice": "The work failed its check twice.",
        "failed_after_files": f"{chat.files} files changed, then the check failed.",
    }
    lines = [known[chat.state]] if chat.state else []
    if chat.job:
        lines.append(f"The chat is about a result of the job '{chat.job}'.")
    if chat.skill:
        lines.append(f"The answer used the skill '{chat.skill}'.")
    if chat.waits:
        lines.append(f"Something in the answer waits for them: {chat.waits}.")
    return ["", *lines] if lines else []


def earlier_lines(chat: Chat, reasons: Sequence[Reason]) -> list[str]:
    """Give the earlier messages that an offer rests on."""
    kinds = {reason.kind for reason in reasons}
    chosen = [p for p in chat.past if p.used in chat.used] if "watch" in kinds else []
    if kinds & {"repeat", "skill"}:
        days = {p.day for p in same_requests(chat)}
        mine = same_requests(chat) if "skill" not in kinds else chat.past
        chosen += [p for p in mine if p.day in days and p not in chosen]
    return [f'- {p.day:%A} {p.day.day} {p.day:%B}: "{p.text}"' for p in chosen]


def schema(reasons: Sequence[Reason]) -> JsonObject:
    """Allow only the offers of the list, or nothing."""
    letters = list(string.ascii_lowercase[: len(reasons)])
    return {
        "type": "object",
        "properties": {
            "why": {"type": "string", "maxLength": 160},
            "offer": {"type": "string", "enum": [*letters, "nothing"]},
            "their_words": {"type": "string", "maxLength": 200},
        },
        "required": ["why", "offer", "their_words"],
        "additionalProperties": False,
    }


def offer_of(
    chat: Chat, reasons: Sequence[Reason], answer: JsonObject
) -> tuple[Reason | None, str]:
    """Check the model's pick with code. Gives the offer, or why there is none."""
    letter = str(answer.get("offer", "nothing"))
    if letter == "nothing":
        return None, "the model chose nothing"
    picked = reasons[string.ascii_lowercase.index(letter)]
    quote = str(answer.get("their_words", ""))
    if not quote_found(quote, [(0, text) for text in chat.said], 1):
        return None, "the words aren't theirs"
    if was_refused(chat, picked.kind, quote):
        return None, "refused before"
    return picked, quote


def is_right(chat: Chat, offer: Reason, quote: str) -> bool:
    """Say whether an offer is the one the chat deserves, about the right thing."""
    if offer.kind not in chat.want:
        return False
    seen = f"{offer.text} {quote}".lower()
    # Where code named the only thing there is, the kind alone settles it.
    named = {"remember", "replace_fact", "change_job", "change_skill", "check"}
    return offer.kind not in named or any(a.lower() in seen for a in chat.about)
