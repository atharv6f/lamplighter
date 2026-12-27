"""A memory item as the owner link shows it, the order of its pages, and its marks.

The link shows you every item, private ones too, as a command at your
terminal does: you are the owner of every fact.
"""

import dataclasses
import hashlib
import re
from collections.abc import Sequence
from datetime import datetime, timedelta

from lamplighter.core.link.marked_text import marked
from lamplighter.core.memory_moves import HELD_DAYS, LOOK_AGAIN_DAYS
from lamplighter.ports import (
    MemoryItem,
    MemoryStatus,
    canonical_json,
    in_use_items,
    is_item_id,
    is_time_text,
    owner_wire,
    utc_text,
)
from lamplighter.ports import owner_records as records

# What `memory.list` gives when it is not told which statuses.
SHOWN_FIRST: tuple[MemoryStatus, ...] = ("active", "quarantined")
# The most facts offered for another look at once, so the offer stays short.
MOST_LOOK_AGAIN = 20
# The reasons the harness gives in its own words: the gate's, and the
# moves'. Any other reason is a forget's, which holds the words given with
# it, and those may be the model's.
_HARNESS_REASONS = frozenset(
    {
        "command",
        "your_words",
        "inferred",
        "tainted",
        "approved",
        "brought_back",
        "rejected",
        "expired",
        "replaced",
    }
)
# The reason a fact you forget in the app is saved with, after `forgotten: `.
FORGOTTEN_IN_APP = "by you, in the app"
# A forget's reason in the harness's own words: the app's, the terminal's
# with no words given, upkeep's, and a whole session's.
_HARNESS_FORGETS = re.compile(
    r"forgotten: (by you, in the app|no reason given|upkeep|session \S+ forgotten)"
)
# The two groups of a page: held facts come first.
_HELD = "h"
_OTHER = "o"


def fact_of(item: MemoryItem) -> records.Fact:
    """Give the item as the link shows it, with the mark of what it shows."""
    shown = records.Fact(
        id=item.id,
        memory_type=item.type,
        status=item.status,
        text=marked(item.text, "you" if item.source == "you" else "model"),
        said_by=item.source,
        read_outside=item.tainted,
        private=item.private,
        session=item.session_id,
        # The model wrote the quote, which the gate found in your words.
        quote=None if item.quote is None else marked(item.quote, "model"),
        replaces=item.replaces,
        replaced_by=item.replaced_by,
        created_at=item.created_at,
        confirmed_at=item.confirmed_at,
        discard_at=_discard_at(item),
        reason=_reason(item),
        fact_rev="",
    )
    wire = owner_wire.to_wire(shown)
    del wire["fact_rev"]
    rev = hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()
    return dataclasses.replace(shown, fact_rev=rev)


def memory_mark(items: Sequence[MemoryItem], skipped: Sequence[str]) -> str:
    """Give the mark of the `memory` collection: each fact's own mark, by id.

    The lines of the files that could not be read count too, since
    `memory.list` shows them.
    """
    kept = [
        [fact.id, fact.fact_rev]
        for fact in sorted(map(fact_of, items), key=lambda fact: fact.id)
    ]
    return hashlib.sha256(
        canonical_json({"facts": kept, "unreadable": list(skipped)}).encode("utf-8")
    ).hexdigest()


def listed_in_order(
    items: Sequence[MemoryItem], statuses: Sequence[MemoryStatus]
) -> tuple[MemoryItem, ...]:
    """Give the items of these statuses as `memory.list` pages them.

    Held items come first, the oldest first, since it is nearest to being
    discarded. Every other item follows, the newest first. Ties go by id,
    so the order is the same at every read while nothing changes.
    """
    chosen = [item for item in items if item.status in statuses]
    held = sorted(
        (item for item in chosen if item.status == "quarantined"),
        key=lambda item: (item.created_at, item.id),
    )
    others = sorted(
        (item for item in chosen if item.status != "quarantined"),
        key=lambda item: (item.created_at, item.id),
        reverse=True,
    )
    return (*held, *others)


def cursor_of(item: MemoryItem) -> str:
    """Give the cursor of the page that starts after this item."""
    group = _HELD if item.status == "quarantined" else _OTHER
    return f"{group}|{item.created_at}|{item.id}"


def after_cursor(
    ordered: Sequence[MemoryItem], cursor: str
) -> tuple[MemoryItem, ...] | None:
    """Give the items after the cursor in this order, or None for a bad cursor.

    The cursor names a place, not an item, so a page still starts in the
    right place when the item it was made from has changed since.
    """
    parts = cursor.split("|")
    if len(parts) != 3:
        return None
    group, created_at, item_id = parts
    if group not in (_HELD, _OTHER) or not is_time_text(created_at):
        return None
    if not is_item_id(item_id):
        return None
    place = (created_at, item_id)
    return tuple(item for item in ordered if _comes_after(item, group, place))


def look_again(items: Sequence[MemoryItem], now: datetime) -> tuple[str, ...]:
    """Give the ids of the items in use not confirmed for 90 days, the oldest first."""
    before = utc_text(now - timedelta(days=LOOK_AGAIN_DAYS))
    old = sorted(
        (item for item in in_use_items(items, True) if item.confirmed_at < before),
        key=lambda item: (item.confirmed_at, item.id),
    )
    return tuple(item.id for item in old[:MOST_LOOK_AGAIN])


def held_fact_entry(item: MemoryItem) -> records.AttentionEntry:
    """Give a held item's entry on the attention list, named in the harness's words.

    The line does not quote the fact: the model wrote it, and the line is
    the harness's. The fact is in `said`, with the mark of who wrote it.
    """
    return records.AttentionEntry(
        id=f"held_fact:{item.id}",
        kind="held_fact",
        since=item.created_at,
        line=marked("A fact waits for your yes before it is used.", "harness"),
        said=fact_of(item).text,
        session=item.session_id,
        memory=item.id,
    )


def _comes_after(item: MemoryItem, group: str, place: tuple[str, str]) -> bool:
    key = (item.created_at, item.id)
    if item.status == "quarantined":
        # Held items come first, oldest first.
        return group == _HELD and key > place
    # Every other item comes after every held one, newest first.
    return group == _HELD or key < place


def _discard_at(item: MemoryItem) -> str | None:
    if item.status != "quarantined":
        return None
    # From when it was held, which for one brought back is not when it was made.
    held = datetime.fromisoformat(item.changed_at)
    return utc_text(held + timedelta(days=HELD_DAYS))


def _reason(item: MemoryItem) -> records.MarkedText | None:
    # An item in use has no reason to show: it is used.
    if item.status == "active":
        return None
    harness = item.reason in _HARNESS_REASONS
    source = (
        "harness" if harness or _HARNESS_FORGETS.fullmatch(item.reason) else "model"
    )
    return marked(item.reason, source)
