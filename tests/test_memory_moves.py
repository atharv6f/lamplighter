"""The moves of an item from one status to another, and the moves left half done."""

from lamplighter.core import unfinished_moves
from lamplighter.ports import MemoryItem
from tests.memory_kit import LATER, by_command, item

OLD = item("m-0000000000aa", "Sam's dentist is Dr Lee.")
NEW = item("m-0000000000bb", "Sam's dentist is Dr Ahn.", replaces=OLD.id)


def moved(*items: MemoryItem) -> list[tuple[str, str | None]]:
    return [
        (after.id, after.replaced_by) for _, after in unfinished_moves(items, LATER)
    ]


def test_an_item_an_active_item_replaces_is_retired_by_it() -> None:
    assert moved(OLD, NEW) == [(OLD.id, NEW.id)]
    (before, after) = unfinished_moves((OLD, NEW), LATER)[0]
    assert before == OLD
    assert (after.status, after.reason, after.changed_at) == (
        "replaced",
        "replaced",
        LATER,
    )


def test_a_held_item_does_not_retire_the_one_it_names() -> None:
    held = item(NEW.id, NEW.text, "quarantined", source="agent", replaces=OLD.id)
    assert moved(OLD, held) == []


def test_an_item_retired_already_or_forgotten_is_not_moved_again() -> None:
    done = item(OLD.id, OLD.text, "replaced", replaced_by=NEW.id, reason="replaced")
    gone = item(OLD.id, OLD.text, "forgotten", reason="forgotten: x")
    assert moved(done, NEW) == [] and moved(gone, NEW) == []


def test_a_held_or_tainted_twin_of_an_item_in_use_is_retired_by_it() -> None:
    clean = by_command("m-0000000000cc", "Sam plays the cello.")
    held = item("m-0000000000dd", "sam plays the cello", "quarantined", source="agent")
    tainted = item("m-0000000000ee", "Sam plays the cello.", tainted=True)
    assert moved(clean, held, tainted) == [(held.id, clean.id), (tainted.id, clean.id)]


def test_a_twin_that_is_tainted_or_out_of_use_retires_nothing() -> None:
    tainted = item("m-0000000000ee", "Sam plays the cello.", tainted=True)
    held = item("m-0000000000dd", "Sam plays the cello.", "quarantined")
    assert moved(tainted, held) == []
    named = by_command("m-0000000000cc", "Sam plays the cello.")
    newer = by_command("m-0000000000ff", "Sam plays the viola.", replaces=named.id)
    # The newer item retires the cello; the held twin waits for its review.
    assert moved(named, newer, held) == [(named.id, newer.id)]


def test_a_kept_twin_counts_since_a_command_sees_every_item() -> None:
    kept_here = by_command("m-0000000000cc", "Sam plays the cello.", kept_here=True)
    held = item("m-0000000000dd", "Sam plays the cello.", "quarantined", kept_here=True)
    assert moved(kept_here, held) == [(held.id, kept_here.id)]


def test_a_kept_item_never_retires_a_shared_one() -> None:
    # Ordinary sessions would lose the fact.
    kept_here = by_command("m-0000000000cc", "Sam plays the cello.", kept_here=True)
    held = item("m-0000000000dd", "Sam plays the cello.", "quarantined")
    assert moved(kept_here, held) == []
    correction = by_command(NEW.id, NEW.text, kept_here=True, replaces=OLD.id)
    assert moved(OLD, correction) == []
    # A shared item reaches every kept session, so it retires a kept one.
    shared = by_command("m-0000000000ee", "Sam plays the cello.")
    mine = item("m-0000000000ff", "Sam plays the cello.", "quarantined", kept_here=True)
    assert moved(shared, mine) == [(mine.id, shared.id)]


def test_an_item_both_named_and_a_twin_is_moved_once_by_its_name() -> None:
    # The held item is named by the correction, and the same as another fact.
    held = item(OLD.id, "Sam plays the cello.", "quarantined")
    twin = by_command("m-0000000000cc", "Sam plays the cello.")
    assert moved(held, NEW, twin) == [(OLD.id, NEW.id)]
