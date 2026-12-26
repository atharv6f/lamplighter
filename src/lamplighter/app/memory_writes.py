"""The writes of your own changes to memory, shared by the commands and the owner link.

Each change is a compare-and-set on the item as it was read, then one
line in `changes.jsonl`. A change the service made in between is refused
as a conflict, never overwritten.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lamplighter.core import (
    Candidate,
    Decision,
    confirmed,
    reaches_as_far,
    retired,
)
from lamplighter.ports import (
    Failure,
    JsonObject,
    MemoryItem,
    MemoryStatus,
    MemoryStore,
)

# `add` is one fact at a time, so no limit of a run applies to it.
_ONE_FACT = 1


@dataclass(frozen=True)
class FactWrites:
    """The store, the record of your changes, and the secret rule.

    `record` adds one line to `changes.jsonl`. Each write is told the
    `command` that made it, which its line names, such as `add` at the
    terminal or `memory.add` in the app.
    """

    store: MemoryStore
    record: Callable[[JsonObject], None | Failure]
    looks_secret: Callable[[str], str | None]


async def change_fact(
    writes: FactWrites,
    before: MemoryItem,
    after: MemoryItem,
    at: str,
    command: str,
) -> None | Failure:
    """Change one item, then record it.

    A `conflict` means the item changed since it was read: nothing is
    changed. A failed record comes back after the change was made.
    """
    changed = await writes.store.change(before, after)
    if isinstance(changed, Failure):
        return changed
    reason = "confirmed" if before.status == after.status else after.reason
    return record_line(writes, before.status, after, reason, at, command)


def record_line(
    writes: FactWrites,
    was: MemoryStatus | None,
    after: MemoryItem,
    reason: str,
    at: str,
    command: str,
) -> None | Failure:
    """Add the line for one change to `changes.jsonl`."""
    return writes.record(
        {
            "v": 1,
            "at": at,
            "id": after.id,
            "from": was,
            "to": after.status,
            "by": "you",
            "reason": reason,
            "command": command,
        }
    )


def your_fact(
    text: str, kind: str, private: bool, at: str, replaces: str | None = None
) -> Candidate:
    """Give a fact you typed as the gate's candidate: your words, seen by you alone.

    `replaces` is the fact these are the new words of, when you change one.
    """
    return Candidate(
        text=text,
        type=kind,
        quote=None,
        replaces=replaces,
        proposed_by="you",
        session_id=None,
        reply_seq=None,
        call_index=None,
        tainted=False,
        private=private,
        # You see every item, so a twin in a private chat counts too.
        sees_private=True,
        your_words=(),
        run_count=0,
        max_per_run=_ONE_FACT,
        at=at,
    )


def new_item(decision: Decision) -> MemoryItem | None:
    """Give the item to put for a decision the gate made, or None when it puts none.

    Only an accepted fact that is not saved already is put.
    """
    if decision.outcome != "accepted" or decision.reason == "already_saved":
        return None
    if decision.item is None:
        raise ValueError("an accepted decision has its item")
    return decision.item


def decided_moves(
    decision: Decision, items: Sequence[MemoryItem], at: str
) -> tuple[tuple[MemoryItem, MemoryItem], ...]:
    """Give the retirements and the confirm the gate decided, in its order."""
    by_id = {item.id: item for item in items}
    moves: list[tuple[MemoryItem, MemoryItem]] = []
    if decision.item is not None:
        by = decision.item.id
        moves += [(by_id[old], retired(by_id[old], by, at)) for old in decision.replace]
    if decision.confirm is not None:
        twin = by_id[decision.confirm]
        moves.append((twin, confirmed(twin, at)))
    return tuple(moves)


def retired_by_yes(item: MemoryItem, items: Sequence[MemoryItem]) -> MemoryItem | None:
    """Give the item a yes to a held `item` retires: the one it names, if still waiting.

    One already out of use is left, and so is a shared one named by a
    private item, as the gate and `check` leave it.
    """
    named = next((each for each in items if each.id == (item.replaces or "")), None)
    if named is None or named.status not in ("active", "quarantined"):
        return None
    return named if reaches_as_far(item.private, named.private) else None
