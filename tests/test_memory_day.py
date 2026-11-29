"""The memory section of the day's report, from made-up events and a made-up store."""

import dataclasses

from lamplighter.core import MemoryDay
from lamplighter.ports import Event, Failure, StoredItems
from tests.memory_kit import item
from tests.run_history import AT, History

DAY = AT[:10]
OLD = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
NEW = item("m-0000000000bb", "Sam's dentist is Dr Ahn.", replaces=OLD.id)
HELD = item("m-0000000000cc", "Sam plays the cello.", "quarantined", source="agent")
EMPTY = StoredItems((), ())


def day_of(*made: tuple[str, dict[str, object]]) -> list[Event]:
    history = History().start()
    return [history.add(kind, payload) for kind, payload in made]


def counted(events: list[Event], stored: StoredItems | Failure = EMPTY) -> list[str]:
    memory = MemoryDay(DAY)
    for event in events:
        memory.count(event)
    return memory.lines(stored)


def candidate(outcome: str, reason: str) -> tuple[str, dict[str, object]]:
    return ("memory_candidate", {"outcome": outcome, "reason": reason})


def forgot(item_id: str, changed: bool) -> tuple[str, dict[str, object]]:
    memory = {"item_id": item_id, "forgot": True, "changed": changed}
    return (
        "tool_result",
        {"call_id": "c", "text": "t", "is_error": False, "memory": memory},
    )


def test_a_day_with_nothing_to_count_says_none() -> None:
    assert counted([]) == ["Memory: none"]


def test_each_line_counts_its_own_thing_and_names_no_text() -> None:
    events = day_of(
        candidate("accepted", "your_words"),
        candidate("quarantined", "inferred"),
        candidate("quarantined", "tainted"),
        candidate("rejected", "duplicate"),
        candidate("rejected", "looks_secret"),
        forgot("m-0000000000dd", True),
        forgot("m-0000000000dd", True),
        forgot("m-0000000000ee", False),
        ("memory_snapshot", {"text": "", "failed": "unavailable"}),
        ("memory_snapshot", {"text": ""}),
    )
    stored = StoredItems((OLD, NEW, HELD), ("items/m-0000000000zz.md: bad v",))
    assert counted(events, stored) == [
        "Memory:",
        "  Proposed: 5 (saved 1, held for review 2, refused 2)",
        "  Refused by reason: duplicate 1, looks_secret 1",
        "  Forgotten by the agent: 1",
        "  Waiting for review: 1 (lamplighter memory review)",
        "  Changes to finish: 1 (lamplighter memory check)",
        "  Sessions with no memory index: 1",
        "  Files skipped: 1 (lamplighter memory check)",
    ]


def test_events_of_another_day_are_not_counted() -> None:
    (event,) = day_of(candidate("accepted", "your_words"))
    other = dataclasses.replace(event, at="2026-11-25T23:59:59.999Z")
    assert counted([other]) == ["Memory: none"]


def test_a_store_that_cannot_be_read_is_said() -> None:
    down = Failure("unavailable", "none", "Made up.", "test")
    assert counted([], down) == [
        "Memory:",
        "  The memory store could not be read (unavailable)",
    ]
