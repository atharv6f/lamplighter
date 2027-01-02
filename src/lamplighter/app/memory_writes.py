"""What your own change to memory writes, shared by the commands and the owner link."""

from collections.abc import Sequence

from lamplighter.core import (
    Candidate,
    Decision,
    confirmed,
    reaches_as_far,
    retired,
)
from lamplighter.ports import MemoryItem

# `add` is one fact at a time, so no limit of a run applies to it.
_ONE_FACT = 1


def your_fact(
    text: str, kind: str, at: str, changed: MemoryItem | None = None
) -> Candidate:
    """Give a fact you typed as the gate's candidate: your words, seen by you alone.

    `changed` is the fact these are the new words of, when you change one. One
    that is kept on this Mac stays so in its new words.
    """
    return Candidate(
        text=text,
        type=kind,
        quote=None,
        replaces=None if changed is None else changed.id,
        proposed_by="you",
        session_id=None,
        reply_seq=None,
        call_index=None,
        tainted=False,
        kept_here=changed is not None and changed.kept_here,
        # You see every item, so a twin that is kept on this Mac counts too.
        sees_kept=True,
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
    kept item, as the gate and `check` leave it.
    """
    named = next((each for each in items if each.id == (item.replaces or "")), None)
    if named is None or named.status not in ("active", "quarantined"):
        return None
    return named if reaches_as_far(item.kept_here, named.kept_here) else None
