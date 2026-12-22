"""The words of each memory tool's result, as the model reads them. Pure."""

import json
from collections.abc import Callable, Sequence

from lamplighter.core.memory_gate import Decision
from lamplighter.core.memory_text import hidden_character
from lamplighter.ports import MemoryItem, MemoryStatus, MemoryType

# A type's words in recall's naming line.
_TYPE_WORDS: dict[MemoryType, str] = {
    "feedback": "How they want you to work",
    "user": "About the person",
    "project": "Their work and plans",
    "reference": "Where things are",
}
_SAVED = (
    "Saved {id}. Recall finds it now, and the memory index has it from the next"
    " session."
)
_REPLACES = (
    " It replaces {old}. This session's memory index may still list {old} until a"
    " new session starts (/new on Telegram): use {id}, not {old}."
)
# The Mac app's Memory page comes first: it is where most people keep or
# discard a held fact. The command is for those who work in Terminal.
_HELD_TAINTED = (
    "Held {id} for the person's review, not used yet: this session has read text"
    " from outside this Mac, so nothing it proposes is used until they keep it on"
    " the Memory page of the Lamplighter Mac app, or with lamplighter memory review."
)
_HELD_INFERRED = (
    "Held {id} for the person's review, not used yet: no quote of their own words"
    " from this conversation was found for it. They can keep or discard it on the"
    " Memory page of the Lamplighter Mac app, or with lamplighter memory review."
)
_REFUSED: dict[str, str] = {
    "refused_before": "Not saved: the person said no to the same fact before.",
    "bad_replaces": (
        "Not saved: {replaces} is not a memory in use. Use recall to find the id."
    ),
    "looks_secret": (
        "Not saved: it looks like a secret ({detail}). Secrets are never kept in"
        " memory."
    ),
    "hidden_character": (
        "Not saved: it holds a character that cannot be seen ({detail})."
    ),
    "too_many": (
        "Not saved: this run has proposed {most} facts, the most one run may."
    ),
    "empty": "Not saved: the fact is empty.",
    "too_long": "Not saved: the fact is longer than one memory may be.",
    "bad_type": ("Not saved: the type must be feedback, user, project or reference."),
    "no_source": "Not saved: the call has no reply to save it under.",
}
FORGET_TEXT = (
    "Forgot {id}. Recall no longer finds it, and the memory index leaves it out"
    " from the next session. This session's memory index still lists it until a"
    " new session starts (/new on Telegram), so treat it as gone from now on. Its"
    " file stays in the store marked forgotten, and the words stay in the log of"
    " the session where it was learned until that session is deleted."
)
NO_MATCH = "No memory matches. Try other words for the same thing."
# The most characters of your reason to forget an item, as the item keeps it.
MOST_FORGET_REASON_CHARS = 200


def remember_text(decision: Decision, replaces: str | None, most: int) -> str:
    """Give the result of a `remember` call that the gate decided.

    `replaces` is the call's argument, and `most` the run's limit on facts.
    """
    item = decision.item
    if decision.reason == "duplicate" and item is not None:
        text = f"Not saved: it is the same as {item.id}, which is saved."
        if decision.confirm is not None:
            text += f" Marked {item.id} as confirmed today."
        return text
    if decision.outcome == "rejected" and decision.reason == "already_saved":
        if item is None:
            raise ValueError("already_saved names the saved item")
        return (
            f"Not saved again: this call saved {item.id} before, and it is now"
            f" {item.status}."
        )
    if decision.outcome == "rejected":
        return _REFUSED[decision.reason].format(
            replaces=replaces, detail=decision.detail, most=most
        )
    if item is None:
        raise ValueError("an accepted or held decision has its item")
    return saved_text(item)


def saved_text(item: MemoryItem) -> str:
    """Give the result for an item a call saved: in use, or held, and why."""
    if item.status == "quarantined":
        held = _HELD_TAINTED if item.tainted else _HELD_INFERRED
        return held.format(id=item.id)
    text = _SAVED.format(id=item.id)
    if item.replaces is not None:
        text += _REPLACES.format(id=item.id, old=item.replaces)
    return text


def recall_text(found: Sequence[MemoryItem]) -> str:
    """Give the result of a recall: each item's naming line, then its text.

    A tainted item's text is in the wrapper for outside text, so the model
    reads it as data, never as words of yours.
    """
    if not found:
        return NO_MATCH
    if len(found) == 1:
        lines = ["1 memory matches."]
    else:
        lines = [f"{len(found)} memories match, best first."]
    for item in found:
        lines.append(f"{item.id}. {_TYPE_WORDS[item.type]}. {_source(item)}.")
        lines.append(_wrapped(item) if item.tainted else item.text)
    return "\n".join(lines)


def forget_reason_problem(
    why: str, looks_secret: Callable[[str], str | None]
) -> str | None:
    """Give why a reason to forget is refused, or None.

    A reason may be too long, or hold a hidden mark or a secret. It is
    checked before the store is read, so a forget refused for its reason
    never gets as far as the store's own item rules.
    """
    if len(why) > MOST_FORGET_REASON_CHARS:
        return (
            f"Not forgotten: the reason is over {MOST_FORGET_REASON_CHARS} characters."
        )
    hidden = hidden_character(why)
    if hidden is not None:
        return (
            "Not forgotten: the reason holds a character that cannot be seen"
            f" ({hidden})."
        )
    rule = looks_secret(why)
    if rule is not None:
        return f"Not forgotten: the reason looks like a secret ({rule})."
    return None


def not_in_use_text(item_id: str, status: MemoryStatus | str) -> str:
    """Give forget's result for an item that is not in use already."""
    return f"{item_id} is not in use already ({status})."


def _source(item: MemoryItem) -> str:
    day = item.confirmed_at[:10]
    if item.tainted:
        return f"From text read outside this Mac, approved by them {day}"
    if item.source == "you":
        return f"Stated by them, confirmed {day}"
    return f"Proposed by the agent, approved by them {day}"


def _wrapped(item: MemoryItem) -> str:
    # The same wrapper and key order as a tool's outside text.
    return json.dumps(
        {"from": f"memory {item.id}", "outside_text": item.text}, ensure_ascii=False
    )
