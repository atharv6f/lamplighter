"""The port for memory: facts kept across sessions, and the rule of which are used."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from lamplighter.ports.failure import Failure
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.read_gate import may_know, run_asker
from lamplighter.ports.thing_change import ChangedBy, ChangeWord, ThingChange
from lamplighter.ports.thing_name import ThingName
from lamplighter.ports.value_rules import is_id, is_item_id, is_time_text

type MemoryType = Literal["feedback", "user", "project", "reference"]
type MemoryStatus = Literal[
    "active", "quarantined", "forgotten", "rejected", "replaced", "emptied"
]
type MemorySource = Literal["you", "agent"]
type MemoryVia = Literal["remember", "command"]

MEMORY_TYPES: tuple[MemoryType, ...] = ("feedback", "user", "project", "reference")
MEMORY_STATUSES: tuple[MemoryStatus, ...] = (
    "active",
    "quarantined",
    "forgotten",
    "rejected",
    "replaced",
    "emptied",
)
# A held fact waits for your yes, and it is there until you say no. One you
# forgot or refused, or a newer one replaced, is gone, though its row stays.
KEPT_STATUSES: frozenset[MemoryStatus] = frozenset({"active", "quarantined"})
# The most changes kept of one fact. A fact in daily use is confirmed again and
# again, and its list must not grow without end.
MOST_CHANGES = 50
# The fields a change of a fact names. Never its words, its quote or a reason
# you typed, since the list stays when a fact is forgotten.
_CHANGED_FIELDS = ("status", "replaced_by", "confirmed_at", "kept_here")
# The most characters of a fact, of the quote it rests on, and of a reason.
# A reason is a word, or `forgotten: ` and up to 200 characters of yours.
MOST_TEXT_CHARS = 300
MOST_QUOTE_CHARS = 500
MOST_REASON_CHARS = 220


@dataclass(frozen=True, slots=True)
class MemoryItem:
    """One fact kept across sessions, with where it came from and whether it is used.

    `tainted` and `kept_here` never change once the item is saved. The three
    source fields, `session_id`, `reply_seq` and `call_index`, are set
    exactly when `via` is `remember`. `replaced_by` is set exactly when
    `status` is `replaced`. Times are in the log's time form.

    An `emptied` item is one you forgot 30 days ago or more. Its row stays, so
    its id is never used again, but its `text` is empty and its `quote` is None.
    """

    v: int
    id: str
    type: MemoryType
    status: MemoryStatus
    text: str
    source: MemorySource
    via: MemoryVia
    tainted: bool
    kept_here: bool
    session_id: str | None
    reply_seq: int | None
    call_index: int | None
    quote: str | None
    replaces: str | None
    replaced_by: str | None
    created_at: str
    confirmed_at: str
    changed_at: str
    reason: str


@dataclass(frozen=True, slots=True)
class StoredItems:
    """Every item that could be read, sorted by id, and a line for each other file."""

    items: tuple[MemoryItem, ...]
    skipped: tuple[str, ...]


class MemoryStore(Protocol):
    """Memory items, each kept whole, changed only by a compare-and-set.

    Callers can rely on this:

    - `put` saves a new item. When an item with its id is saved already
      with the same fields, it changes nothing and returns None. With other
      fields, it is `conflict`. It never changes an item that exists.
    - `change` replaces `before` with `after`, which must have the same id
      and `tainted`, else it is `invalid_input`. So it is when `after` is
      `kept_here` and `before` isn't: a fact any model may have had is never
      kept on this Mac later, and your yes may let one kept here go out. When the saved
      item is not exactly `before`, it is `conflict` and nothing changes.
      When the saved item is already exactly `after`, it changes nothing
      and returns None.
    - An item that `item_problem` finds fault with is never saved: a `put`
      of it, or a `change` to it, is `invalid_input`.
    - `get` gives the saved item, whatever its status. An id with no item is
      `invalid_input`.
    - `items` gives every item it can read, whatever its status, sorted by
      id, and a line for each item it cannot. Two calls with no write
      between them give the same value.
    - `recall` gives at most `k` items, best first, each one `in_use` for a
      session whose kept flag is `kept_here`. An item another writer saved
      is found by the next call. The ranking is the adapter's own and is not
      promised to match another adapter's.
    - Each `put` that saves and each `change` that changes adds one line to
      the item's own list, which says `by` whom, in the same write as the
      item. One that changes nothing adds none. A `by` that `by_problem`
      finds fault with is `invalid_input`.
    - `changes` gives an item's list, oldest first: the first one and the
      newest, `MOST_CHANGES` at most. An id with no item is `invalid_input`.
      A list never holds the item's words.
    - An item put or changed is seen by every later call of every method.
    - A store that cannot be read or written is `unavailable`. Its effect
      is `unknown` when the write may have landed, and `none` otherwise.
      Nothing raises for an expected failure.
    - `recall` with `k` below 1 gives no item.
    """

    async def put(self, item: MemoryItem, by: ChangedBy) -> None | Failure:
        """Save a new item, or change nothing when the same item is saved already."""
        ...

    async def change(
        self, before: MemoryItem, after: MemoryItem, by: ChangedBy
    ) -> None | Failure:
        """Replace the saved item with `after`, only when it is still `before`."""
        ...

    async def get(self, item_id: str) -> MemoryItem | Failure:
        """Give the saved item with this id, whatever its status."""
        ...

    async def changes(self, item_id: str) -> tuple[ThingChange, ...] | Failure:
        """Give what changed of the saved item and by whom, oldest first."""
        ...

    async def items(self) -> StoredItems | Failure:
        """Give every item that can be read, and a line for each that cannot."""
        ...

    async def recall(
        self, query: str, k: int, kept_here: bool
    ) -> tuple[MemoryItem, ...] | Failure:
        """Give at most `k` items in use that match the query, best first."""
        ...


def visible(item: MemoryItem, kept_here: bool) -> bool:
    """Say whether a session whose kept flag is `kept_here` may see the item.

    A kept session sees every item. Any other sees only items that are
    not kept here.
    """
    return may_know(run_asker(kept_here), item.kept_here)


def in_use(item: MemoryItem, items: Sequence[MemoryItem], kept_here: bool) -> bool:
    """Say whether the item is used: active, visible, and replaced by no such item.

    The last part makes a correction count the moment its new item is
    saved, before the old item's file is changed. One that is kept on this Mac
    counts only for a session that may see it: any other goes on with the item.
    """
    if item.status != "active" or not visible(item, kept_here):
        return False
    return item.id not in _replaced(items, kept_here)


def in_use_items(
    items: Sequence[MemoryItem], kept_here: bool
) -> tuple[MemoryItem, ...]:
    """Give the items `in_use` says are used, in their order, in one pass.

    The same answer as asking `in_use` of each, without reading every item
    again for each one, so a store of thousands is read in time.
    """
    replaced = _replaced(items, kept_here)
    return tuple(
        item
        for item in items
        if item.status == "active"
        and visible(item, kept_here)
        and item.id not in replaced
    )


def _replaced(items: Sequence[MemoryItem], kept_here: bool) -> set[str]:
    return {
        other.replaces
        for other in items
        if other.status == "active"
        and other.replaces is not None
        and visible(other, kept_here)
    }


def fact_change(
    before: MemoryItem | None, after: MemoryItem, by: ChangedBy
) -> ThingChange:
    """Give the change that a write of an item makes, for the item's own list.

    `before` is None when the item is saved for the first time.
    """
    thing = ThingName("fact", after.id)
    if before is None:
        made: JsonObject = {"status": after.status}
        return ThingChange(thing, "made", after.created_at, by, None, made)
    changed = [
        name
        for name in _CHANGED_FIELDS
        if getattr(before, name) != getattr(after, name)
    ]
    return ThingChange(
        thing=thing,
        what=_what_changed(before.status, after.status),
        # A confirm moves no status, so it leaves `changed_at` as it was.
        at=after.confirmed_at if "status" not in changed else after.changed_at,
        by=by,
        before={name: getattr(before, name) for name in changed},
        after={name: getattr(after, name) for name in changed},
    )


def _what_changed(before: MemoryStatus, after: MemoryStatus) -> ChangeWord:
    if after == "emptied":
        return "emptied"
    if after not in KEPT_STATUSES:
        return "deleted"
    return "changed" if before in KEPT_STATUSES else "brought_back"


def with_change(
    changes: tuple[ThingChange, ...], change: ThingChange
) -> tuple[ThingChange, ...]:
    """Give the list with one more change: the first is kept, and then the newest."""
    longer = (*changes, change)
    if len(longer) <= MOST_CHANGES:
        return longer
    return (longer[0], *longer[1 - MOST_CHANGES :])


def change_problem(before: MemoryItem, after: MemoryItem) -> str | None:
    """Give the line that refuses a change, or None when the store may make it.

    A change keeps the id, and never makes an item stop being from outside
    text, nor start being so. It never makes one kept here either.
    """
    if (before.id, before.tainted) != (after.id, after.tainted):
        return "A change keeps the item's id and tainted."
    if after.kept_here and not before.kept_here:
        return "A change never makes an item kept here."
    problem = item_problem(after)
    if problem is not None:
        return f"This item cannot be saved: {problem}."
    return None


def item_problem(item: MemoryItem) -> str | None:
    """Name the first field of an item that breaks its rule, as `bad <field>`, or None.

    The fact is one line of 1 to 300 characters, or nothing once it is
    emptied. No text of the header holds a line break, so the item can be
    written as a file and read back.
    """
    for field, broken in _rules(item):
        if broken:
            return f"bad {field}"
    return None


def _rules(item: MemoryItem) -> tuple[tuple[str, bool], ...]:
    from_call = item.via == "remember"
    return (
        ("v", item.v != 1),
        ("id", not is_item_id(item.id)),
        ("type", item.type not in MEMORY_TYPES),
        ("status", item.status not in MEMORY_STATUSES),
        ("source", item.source not in ("you", "agent")),
        ("via", item.via not in ("remember", "command")),
        ("session_id", _optional_bad(item.session_id, from_call, _session_bad)),
        ("reply_seq", _optional_bad(item.reply_seq, from_call, _seq_bad)),
        ("call_index", _optional_bad(item.call_index, from_call, _index_bad)),
        ("quote", item.quote is not None and _line_bad(item.quote, MOST_QUOTE_CHARS)),
        ("replaces", item.replaces is not None and not is_item_id(item.replaces)),
        ("replaced_by", _replaced_by_bad(item)),
        ("created_at", not is_time_text(item.created_at)),
        ("confirmed_at", not is_time_text(item.confirmed_at)),
        ("changed_at", not is_time_text(item.changed_at)),
        ("reason", _line_bad(item.reason, MOST_REASON_CHARS)),
        ("text", _text_bad(item)),
    )


def _optional_bad(value: object, present: bool, bad: Callable[[object], bool]) -> bool:
    # A source field is set exactly when the item came from a call.
    if value is None:
        return present
    return not present or bad(value)


def _session_bad(value: object) -> bool:
    return not isinstance(value, str) or not is_id(value)


# The largest number a header holds, so every item saved can be read back.
MOST_NUMBER = 10**18 - 1


def _seq_bad(value: object) -> bool:
    return _index_bad(value) or value == 0


def _index_bad(value: object) -> bool:
    return (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 0 <= value <= MOST_NUMBER
    )


def _text_bad(item: MemoryItem) -> bool:
    if item.status == "emptied":
        return item.text != ""
    return _line_bad(item.text, MOST_TEXT_CHARS)


def _replaced_by_bad(item: MemoryItem) -> bool:
    if item.status != "replaced":
        return item.replaced_by is not None
    return item.replaced_by is None or not is_item_id(item.replaced_by)


def _line_bad(text: object, most: int) -> bool:
    if not isinstance(text, str) or not 1 <= len(text) <= most:
        return True
    return text.splitlines() != [text]
