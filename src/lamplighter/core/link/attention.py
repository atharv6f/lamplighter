"""The attention list: everything that needs you now, joined from each kind's source.

Each capability that owns a kind of thing gives a source of its entries.
The list joins them, oldest first, so the home line, the menu bar, the
side menu and Activity read one list and always agree. An entry's id
starts with its kind, so two sources can never give the same id.
"""

import hashlib
from collections.abc import Iterable, Sequence

from lamplighter.core.link.marked_text import marked
from lamplighter.ports import Inbound, canonical_json, inbound_event_id
from lamplighter.ports import owner_records as records


def attention_of(
    lists: Iterable[Sequence[records.AttentionEntry]],
) -> tuple[records.AttentionEntry, ...]:
    """Join each source's entries into one list, oldest first.

    Two entries from the same moment keep a fixed order, by their ids, so
    the list and its mark do not change while nothing in them does.
    """
    joined = [entry for entries in lists for entry in entries]
    return tuple(sorted(joined, key=lambda entry: (entry.since, entry.id)))


def attention_mark(entries: Sequence[records.AttentionEntry]) -> str:
    """Give the mark of the list: it moves when an entry comes, goes or moves."""
    ids = [entry.id for entry in entries]
    return hashlib.sha256(canonical_json(ids).encode("utf-8")).hexdigest()


def question_entry(question: records.Question) -> records.AttentionEntry:
    """Give an open question's entry, named by the question the harness wrote."""
    return records.AttentionEntry(
        id=f"question:{question.id}",
        kind="question",
        since=question.at,
        line=question.summary,
        session=question.session,
        run=question.run,
        question=question.id,
    )


# A kept message's line names no word of it: the list is shown where the
# message itself may not be, such as the menu bar.
KEPT_LINE = "A message waits for safe mode to end."


def kept_entry(message: Inbound) -> records.AttentionEntry:
    """Give the entry of a message safe mode keeps, by the item id it will run under."""
    item = inbound_event_id(message.channel, message.native_id)
    return records.AttentionEntry(
        id=f"kept_message:{item}",
        kind="kept_message",
        since=message.received_at,
        line=marked(KEPT_LINE, "harness"),
        session=message.conversation,
    )
