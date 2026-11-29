"""The `lamplighter memory` commands that look after the store: review, upkeep, check.

Each change is a compare-and-set on the item as it was read, so a change
the service made in between is refused and said, never overwritten.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import timedelta

from lamplighter.app.memory_parts import (
    MemoryParts,
    answer,
    by_id,
    item_line,
    shown_lines,
    write_change,
)
from lamplighter.core import (
    approved,
    confirmed,
    escaped,
    expired,
    forgotten,
    normal,
    reaches_as_far,
    refused,
    retired,
    unfinished_moves,
)
from lamplighter.ports import (
    MEMORY_STATUSES,
    Failure,
    MemoryItem,
    StoredItems,
    in_use,
    utc_text,
)

# How long a held item waits for your answer before it is refused.
HELD_DAYS = 30
# The most items one upkeep asks about, so it stays short.
MOST_UPKEEP = 20


async def review(parts: MemoryParts, items: Sequence[MemoryItem]) -> int:
    """Finish what was decided, refuse what waited too long, then ask about the rest."""
    done = await _finish(parts, items, "review")
    after_finish = await _read_again(parts)
    if after_finish is None:
        return 1
    done &= await _expire(parts, after_finish)
    now_held = await _read_again(parts)
    if now_held is None:
        return 1
    held = sorted(
        (item for item in now_held if item.status == "quarantined"),
        key=lambda item: (item.created_at, item.id),
    )
    if not held:
        parts.say("Nothing is waiting for review.")
    for item in held:
        done &= await _ask_about(parts, item, now_held)
    return 0 if done else 1


async def upkeep(parts: MemoryParts, items: Sequence[MemoryItem], days: int) -> int:
    """Ask about each item in use not confirmed for `days` days, oldest first."""
    before = utc_text(parts.clock.now() - timedelta(days=days))
    old = sorted(
        (
            item
            for item in items
            if in_use(item, items, True) and item.confirmed_at < before
        ),
        key=lambda item: (item.confirmed_at, item.id),
    )[:MOST_UPKEEP]
    if not old:
        parts.say(f"Every item in use was confirmed in the last {days} days.")
    done = True
    for item in old:
        parts.say(item_line(item))
        said = answer(parts, "Keep? yes / no / skip ")
        if said == "yes":
            done &= await write_change(
                parts, item, confirmed(item, parts.now()), "upkeep"
            )
        elif said == "no":
            after = forgotten(item, "upkeep", parts.now())
            done &= await write_change(parts, item, after, "upkeep")
    return 0 if done else 1


async def check(parts: MemoryParts, stored: StoredItems) -> int:
    """Say what is wrong in the store, then finish the moves left half done.

    Gives 1 when a file was skipped, since a hand edit must be fixed by hand.
    """
    items = stored.items
    if stored.skipped:
        parts.say(f"Skipped files: {len(stored.skipped)}, each named above.")
    for first, second in _same_fact(items):
        parts.say(f"The same fact is in use twice: {first.id} and {second.id}.")
    counts = Counter(item.status for item in items)
    parts.say("Items: " + ", ".join(f"{s} {counts[s]}" for s in MEMORY_STATUSES))
    done = await _finish(parts, items, "check")
    return 1 if stored.skipped or not done else 0


async def _finish(
    parts: MemoryParts, items: Sequence[MemoryItem], command: str
) -> bool:
    # Each was decided already, by your yes or by the gate, so none is asked.
    done = True
    for before, after in unfinished_moves(items, parts.now()):
        if await write_change(parts, before, after, command):
            parts.say(f"Finished: {before.id} is replaced by {after.replaced_by}.")
        else:
            done = False
    return done


async def _expire(parts: MemoryParts, items: Sequence[MemoryItem]) -> bool:
    before = utc_text(parts.clock.now() - timedelta(days=HELD_DAYS))
    waited = [
        item
        for item in items
        if item.status == "quarantined" and item.created_at < before
    ]
    written = [
        await write_change(parts, item, expired(item, parts.now()), "review")
        for item in waited
    ]
    parts.say(f"Refused as waiting more than {HELD_DAYS} days: {sum(written)}.")
    return all(written)


async def _ask_about(
    parts: MemoryParts, item: MemoryItem, items: Sequence[MemoryItem]
) -> bool:
    for line in await shown_lines(parts, item, items):
        parts.say(line)
    named = _to_retire(item, items)
    if named is not None:
        parts.say(f"Yes also retires {named.id}: {escaped(named.text)}")
    said = answer(parts, "Approve? yes / no / skip ")
    if said == "no":
        return await write_change(parts, item, refused(item, parts.now()), "review")
    if said != "yes":
        return True
    if not await write_change(parts, item, approved(item, parts.now()), "review"):
        return False
    # The second write of a yes. A kill before it leaves a move that the
    # next review or check finishes, and the old item is out of use already.
    if named is not None:
        after = retired(named, item.id, parts.now())
        return await write_change(parts, named, after, "review")
    return True


def _to_retire(item: MemoryItem, items: Sequence[MemoryItem]) -> MemoryItem | None:
    """Give the item a yes to `item` retires: the one it names, if still waiting.

    One already out of use is left, and so is a shared one named by a
    private item, as the gate and `check` leave it.
    """
    named = by_id(items, item.replaces or "")
    if named is None or named.status not in ("active", "quarantined"):
        return None
    return named if reaches_as_far(item.private, named.private) else None


async def _read_again(parts: MemoryParts) -> tuple[MemoryItem, ...] | None:
    stored = await parts.store.items()
    if isinstance(stored, Failure):
        parts.warn(stored.message)
        return None
    return stored.items


def _same_fact(
    items: Sequence[MemoryItem],
) -> list[tuple[MemoryItem, MemoryItem]]:
    # Two items in use of one privacy should never say the same thing.
    seen: dict[tuple[bool, str], MemoryItem] = {}
    pairs: list[tuple[MemoryItem, MemoryItem]] = []
    for item in sorted(items, key=lambda each: each.id):
        if not in_use(item, items, True):
            continue
        key = (item.private, normal(item.text))
        if key in seen:
            pairs.append((seen[key], item))
        else:
            seen[key] = item
    return pairs
