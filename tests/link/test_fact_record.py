"""A memory item as the owner link shows it, its page order, and the marks."""

import dataclasses
from datetime import UTC, datetime
from typing import Any

from lamplighter.core.link import (
    MOST_LOOK_AGAIN,
    after_cursor,
    cursor_of,
    fact_of,
    held_fact_entry,
    listed_in_order,
    look_again,
    memory_mark,
)
from lamplighter.ports import MemoryItem
from tests.memory_kit import item

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _at(day: int) -> str:
    return f"2026-11-{day:02d}T08:00:00.000Z"


def _numbered(n: int, **fields: Any) -> MemoryItem:
    return item(f"m-{n:012x}", f"Sam's made-up fact number {n}.", **fields)


def test_a_fact_says_who_wrote_it_and_whether_outside_text_came_first() -> None:
    yours = fact_of(item(source="you"))
    agents = fact_of(item(source="agent", tainted=True, status="quarantined"))
    assert (yours.text.source, yours.said_by, yours.read_outside) == (
        "you",
        "you",
        False,
    )
    assert (agents.text.source, agents.said_by, agents.read_outside) == (
        "model",
        "agent",
        True,
    )
    assert agents.quote is not None and agents.quote.source == "model"


def test_only_a_held_fact_has_a_time_it_is_discarded_thirty_days_on() -> None:
    held = fact_of(item(status="quarantined", created_at=_at(1)))
    assert held.discard_at == "2026-12-01T08:00:00.000Z"
    assert fact_of(item(status="active")).discard_at is None
    assert fact_of(item(status="rejected", reason="expired")).discard_at is None
    # One brought back waits its 30 days from then.
    back = item(
        status="quarantined",
        reason="brought_back",
        created_at=_at(1),
        changed_at=_at(9),
    )
    since = item(status="quarantined", created_at=_at(9))
    assert fact_of(back).discard_at == fact_of(since).discard_at


def test_a_reason_is_the_harness_unless_a_forget_gave_words() -> None:
    assert fact_of(item(status="active")).reason is None
    held = fact_of(item(status="quarantined", reason="tainted")).reason
    assert held is not None and (held.text, held.source) == ("tainted", "harness")
    gone = fact_of(item(status="forgotten", reason="forgotten: moved away")).reason
    assert gone is not None and gone.source == "model"


def test_a_fact_s_mark_moves_with_what_it_shows_and_only_then() -> None:
    first = fact_of(item())
    assert fact_of(item()).fact_rev == first.fact_rev
    confirmed = fact_of(item(confirmed_at=_at(20)))
    assert confirmed.fact_rev != first.fact_rev
    # `changed_at` is not shown, so it does not move the mark.
    assert fact_of(item(changed_at=_at(20))).fact_rev == first.fact_rev


def test_held_facts_come_first_oldest_first_then_the_rest_newest_first() -> None:
    old_held = _numbered(1, status="quarantined", created_at=_at(2))
    new_held = _numbered(2, status="quarantined", created_at=_at(9))
    old = _numbered(3, created_at=_at(1))
    new = _numbered(4, created_at=_at(8))
    gone = _numbered(5, status="forgotten", created_at=_at(5))
    ordered = listed_in_order(
        [new, old, gone, new_held, old_held], ("active", "quarantined")
    )
    assert [each.id for each in ordered] == [old_held.id, new_held.id, new.id, old.id]


def test_pages_cut_at_each_cursor_give_every_item_once_in_order() -> None:
    held = [_numbered(n, status="quarantined", created_at=_at(n)) for n in (3, 1, 2)]
    rest = [_numbered(n, created_at=_at(n)) for n in (4, 6, 5, 7)]
    ordered = listed_in_order([*rest, *held], ("active", "quarantined"))
    for cut in range(len(ordered)):
        after = after_cursor(ordered, cursor_of(ordered[cut]))
        assert after == ordered[cut + 1 :]


def test_a_page_starts_in_its_place_when_its_item_changed_since() -> None:
    held = _numbered(1, status="quarantined", created_at=_at(1))
    other = _numbered(2, created_at=_at(5))
    cursor = cursor_of(held)
    # The held item was kept meanwhile, so it now sorts with the rest.
    kept = dataclasses.replace(held, status="active")
    after = after_cursor(listed_in_order([kept, other], ("active",)), cursor)
    assert after == (other, kept)


def test_a_cursor_this_service_did_not_give_is_none() -> None:
    ordered = (item(),)
    for bad in (
        "",
        "x|2026-11-01T08:00:00.000Z|m-000000000001",
        "h|yesterday|m-000000000001",
        "o|2026-11-01T08:00:00.000Z|m-1",
        "o|2026-11-01T08:00:00.000Z|m-000000000001|more",
    ):
        assert after_cursor(ordered, bad) is None


def test_facts_in_use_unconfirmed_for_ninety_days_are_offered_oldest_first() -> None:
    stale = _numbered(1, confirmed_at="2026-08-01T00:00:00.000Z")
    staler = _numbered(2, confirmed_at="2026-07-01T00:00:00.000Z")
    fresh = _numbered(3, confirmed_at="2026-11-01T00:00:00.000Z")
    held = _numbered(4, status="quarantined", confirmed_at="2026-01-01T00:00:00.000Z")
    assert look_again([stale, fresh, held, staler], NOW) == (staler.id, stale.id)
    many = [_numbered(n, confirmed_at="2026-01-01T00:00:00.000Z") for n in range(1, 30)]
    assert len(look_again(many, NOW)) == MOST_LOOK_AGAIN


def test_the_memory_mark_moves_when_any_fact_or_unreadable_line_does() -> None:
    first, second = _numbered(1), _numbered(2)
    mark = memory_mark([first, second], ())
    assert memory_mark([second, first], ()) == mark
    assert memory_mark([first, dataclasses.replace(second, text="Other.")], ()) != mark
    assert memory_mark([first, second], ("items/m-x.md: bad header",)) != mark
    assert memory_mark([first], ()) != mark


def test_a_held_fact_s_entry_gives_the_fact_apart_from_its_own_line() -> None:
    held = item(status="quarantined", source="agent", created_at=_at(4))
    entry = held_fact_entry(held)
    assert (entry.id, entry.kind, entry.since, entry.memory) == (
        f"held_fact:{held.id}",
        "held_fact",
        _at(4),
        held.id,
    )
    assert entry.line.source == "harness" and held.text not in entry.line.text
    assert entry.said is not None
    assert (entry.said.text, entry.said.source) == (held.text, "model")
