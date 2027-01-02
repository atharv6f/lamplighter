"""The moves of a saved memory item from one status to another, as new items. Pure.

Every move sets `changed_at` and `reason`. A move to `replaced` also sets
`replaced_by`. The time is passed in: for a call it is the reply's, so a
rerun after a kill writes the same values and its compare-and-set finds
the item already moved.
"""

import dataclasses
from collections.abc import Sequence

from lamplighter.core.memory_gate import reaches_as_far, twins
from lamplighter.ports import MemoryItem, MemoryStatus, ThingChange, in_use

# How long a held item waits for your answer before it is refused.
HELD_DAYS = 30
# How long an item in use goes unconfirmed before you are asked to look at it again.
LOOK_AGAIN_DAYS = 90

_BROUGHT_BACK = "brought_back"


def retired(item: MemoryItem, by: str, at: str) -> MemoryItem:
    """Give `item` moved to `replaced`, by the item `by`."""
    return dataclasses.replace(
        item, status="replaced", replaced_by=by, changed_at=at, reason="replaced"
    )


def confirmed(item: MemoryItem, at: str) -> MemoryItem:
    """Give `item` marked as confirmed at `at`. Its status does not change."""
    return dataclasses.replace(item, confirmed_at=at)


def for_every_chat(item: MemoryItem, at: str) -> MemoryItem:
    """Give a private `item` as one that any model may be told, by your yes."""
    return dataclasses.replace(item, kept_here=False, changed_at=at)


def forgotten(item: MemoryItem, why: str, at: str) -> MemoryItem:
    """Give `item` moved to `forgotten`, with the reason given for it."""
    return dataclasses.replace(
        item, status="forgotten", changed_at=at, reason=f"forgotten: {why}"
    )


def status_before(changes: Sequence[ThingChange]) -> MemoryStatus:
    """Give the status a forgotten item had, by its own `changes`.

    When they don't say, it is `quarantined`: the item was perhaps never
    allowed, and a held one is used only after your yes.
    """
    for change in reversed(changes):
        # A confirm moves no status, so it isn't the change to read.
        if (change.after or {}).get("status") == "forgotten":
            was_active = (change.before or {}).get("status") == "active"
            return "active" if was_active else "quarantined"
    return "quarantined"


def brought_back(item: MemoryItem, status: MemoryStatus, at: str) -> MemoryItem:
    """Give a forgotten `item` back in the `status` it had before."""
    return dataclasses.replace(item, status=status, changed_at=at, reason=_BROUGHT_BACK)


def held_since(item: MemoryItem) -> str:
    """Give when a held `item` began to wait for your answer.

    One you brought back waits from then, so it never runs out while it was
    deleted.
    """
    return item.changed_at if item.reason == _BROUGHT_BACK else item.created_at


def emptied(item: MemoryItem, at: str) -> MemoryItem:
    """Give a forgotten `item` with none of its words left, nor yours on why."""
    return dataclasses.replace(
        item, status="emptied", text="", quote=None, changed_at=at, reason="emptied"
    )


def approved(item: MemoryItem, at: str) -> MemoryItem:
    """Give a held `item` moved to `active` by your yes, confirmed at `at`."""
    return dataclasses.replace(
        item, status="active", confirmed_at=at, changed_at=at, reason="approved"
    )


def refused(item: MemoryItem, at: str) -> MemoryItem:
    """Give a held `item` moved to `rejected` by your no."""
    return dataclasses.replace(
        item, status="rejected", changed_at=at, reason="rejected"
    )


def expired(item: MemoryItem, at: str) -> MemoryItem:
    """Give a held `item` moved to `rejected` because it waited too long."""
    return dataclasses.replace(item, status="rejected", changed_at=at, reason="expired")


def unfinished_moves(
    items: Sequence[MemoryItem], at: str
) -> tuple[tuple[MemoryItem, MemoryItem], ...]:
    """Give each retirement that was decided but not written, as (before, after).

    An item still active or held that an active item's `replaces` names is
    retired by that item. A held item, or a tainted active one, with an
    untainted twin in use is retired by the twin. A kill between the writes
    of a correction, or of a fact that retires its twin, leaves such a move,
    and so can a hand edit. Kept items are seen too, as a command sees
    every item, but a kept item never retires a shared one, as in the
    gate. Each item is named once, in id order.
    """
    ordered = sorted(items, key=lambda each: each.id)
    moves: dict[str, tuple[MemoryItem, MemoryItem]] = {}
    for before, by in (*_named_moves(ordered), *_twin_moves(ordered)):
        moves.setdefault(before.id, (before, retired(before, by, at)))
    return tuple(moves[item_id] for item_id in sorted(moves))


def _named_moves(items: Sequence[MemoryItem]) -> list[tuple[MemoryItem, str]]:
    by_id = {item.id: item for item in items}
    found: list[tuple[MemoryItem, str]] = []
    for item in items:
        named = by_id.get(item.replaces or "")
        if named is None or named.status not in ("active", "quarantined"):
            continue
        if item.status == "active" and reaches_as_far(item.kept_here, named.kept_here):
            found.append((named, item.id))
    return found


def _twin_moves(items: Sequence[MemoryItem]) -> list[tuple[MemoryItem, str]]:
    found: list[tuple[MemoryItem, str]] = []
    for item in items:
        if item.status == "quarantined" or (item.status == "active" and item.tainted):
            clean = [
                twin
                for twin in twins(item.text, items, True, item.id)
                if not twin.tainted
                and in_use(twin, items, True)
                and reaches_as_far(twin.kept_here, item.kept_here)
            ]
            if clean:
                found.append((item, clean[0].id))
    return found


def twin_in_use(item: MemoryItem, items: Sequence[MemoryItem]) -> MemoryItem | None:
    """Give an item in use that can stand in for `item`, since it says the same.

    A kept one can't stand in for a shared one, nor one from outside text
    for one that isn't.
    """
    return next(
        (
            twin
            for twin in twins(item.text, items, True, item.id)
            if in_use(twin, items, True)
            and reaches_as_far(twin.kept_here, item.kept_here)
            and (item.tainted or not twin.tainted)
        ),
        None,
    )
