"""The short look by the model at one chat: what it reads, what it may answer.

A first version of the idea, for measuring it. The app does not use it.
"""

import string
from collections.abc import Sequence

from lamplighter.core.your_words import quote_found
from lamplighter.ports import JsonObject
from tests.live.offer_reasons import (
    NOT_YET,
    Chat,
    Reason,
    same_requests,
    was_refused,
)

ASK = """\
An assistant app has just answered a person. It can put one small offer under the \
answer, which the person did not ask for. The app found a possible reason for each \
offer in the list. You check it against what the person typed.

Look at the offers one by one: is the condition in brackets true? Choose the offer \
whose condition is clearly true. If none is, choose nothing, because an offer they \
don't need annoys them.

why: one sentence on the condition that is true, or on why none is.
their_words: what the person typed that shows it, copied exactly from the lines in \
quotation marks. Never words of an offer."""

# What has to be true for each kind, shown only beside an offer of that kind.
WHEN = {
    "repeat": "they will need the same answer, brought up to date, again and again. "
    "Not steps of one piece of work, and not a new subject each time",
    "later": "they wait for something that isn't out or decided yet, and it will be "
    "known on that day. Not if they or someone else will look themselves",
    "watch": "they keep asking whether one thing on the page has changed. Not if they "
    "look up something else each time",
    "remember": "they told a fact about themselves, their home, work or family that "
    "will still be true in a year. Not today's mood, place or plan, and not a story",
    "replace_fact": "what they typed makes this saved fact untrue",
    "skill": "they explained the same way of working in an earlier chat too",
    "change_job": "they want its next results to be different, for example in time, "
    "form or content. Not a question about this result",
    "check": "they say that its result was wrong",
    "change_skill": "they say how it should always be done, not just this time",
    "connect": "they ask for their own things in that account. Not a question about "
    "the product",
    "stronger": "the work failed",
    "undo": "the work failed after files were changed",
    "next": "someone waits for them",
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
    return "\n".join([*lines, "nothing (no condition is clearly true)"])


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
    if NOT_YET.search(chat.reply):
        lines.append("The answer was that it isn't so, or not yet.")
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
            "why": {"type": "string", "maxLength": 400},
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
    # An earlier chat's words are theirs as well, and a skill rests on them.
    typed = [*chat.said, *(p.text for p in chat.past)]
    if not quote_found(quote, [(0, text) for text in typed], 1):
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
