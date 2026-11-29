"""The promises of the memory store port, checked on every memory store."""

import dataclasses

import pytest

from lamplighter.adapters.in_memory import InMemoryMemoryStore
from lamplighter.ports import MEMORY_STATUSES, MemoryItem, MemoryStore, in_use
from tests.contract.stores import Stores
from tests.memory_kit import (
    LATER,
    by_command,
    failed,
    found,
    got,
    item,
    run,
    stored,
)

FISH = item("m-3f2a9c1e5b7d", "Sam is vegetarian and does not eat fish.")
SISTER = item("m-91f0e5c2b8a4", "Sam's sister is called Maya and lives in Lisbon.")
TAXES = by_command("m-0c41aa9e27d3", "Sam keeps tax papers in the folder taxes.")


@pytest.fixture
def memory(stores: Stores) -> MemoryStore:
    return stores.memory()


def put_all(memory: MemoryStore, *items: MemoryItem) -> None:
    for each in items:
        assert run(memory.put(each)) is None


def test_put_saves_an_item_that_get_gives_back(memory: MemoryStore) -> None:
    assert run(memory.put(FISH)) is None
    assert got(run(memory.get(FISH.id))) == FISH


def test_a_second_put_of_the_same_item_changes_nothing(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    assert run(memory.put(FISH)) is None
    assert stored(run(memory.items())).items == (FISH,)


def test_a_put_under_a_saved_id_with_other_fields_is_a_conflict(
    memory: MemoryStore,
) -> None:
    put_all(memory, FISH)
    other = dataclasses.replace(FISH, text="Sam eats fish on Fridays.")
    assert failed(run(memory.put(other))).kind == "conflict"
    assert got(run(memory.get(FISH.id))) == FISH


def test_a_put_differing_only_in_status_is_a_conflict(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    held = dataclasses.replace(FISH, status="quarantined")
    assert failed(run(memory.put(held))).kind == "conflict"
    assert got(run(memory.get(FISH.id))) == FISH


def test_change_replaces_the_item_when_it_is_still_before(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    after = dataclasses.replace(FISH, status="forgotten", changed_at=LATER)
    assert run(memory.change(FISH, after)) is None
    assert got(run(memory.get(FISH.id))) == after


def test_change_from_a_stale_before_is_a_conflict_and_changes_nothing(
    memory: MemoryStore,
) -> None:
    put_all(memory, FISH)
    first = dataclasses.replace(FISH, status="forgotten", changed_at=LATER)
    assert run(memory.change(FISH, first)) is None
    second = dataclasses.replace(FISH, confirmed_at=LATER)
    assert failed(run(memory.change(FISH, second))).kind == "conflict"
    assert got(run(memory.get(FISH.id))) == first


def test_change_to_what_is_saved_already_changes_nothing(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    after = dataclasses.replace(FISH, confirmed_at=LATER)
    assert run(memory.change(FISH, after)) is None
    assert run(memory.change(FISH, after)) is None
    assert got(run(memory.get(FISH.id))) == after


def test_change_between_two_ids_is_invalid_input(memory: MemoryStore) -> None:
    put_all(memory, FISH, SISTER)
    after = dataclasses.replace(SISTER, status="forgotten")
    assert failed(run(memory.change(FISH, after))).kind == "invalid_input"
    assert got(run(memory.get(FISH.id))) == FISH
    assert got(run(memory.get(SISTER.id))) == SISTER


def test_change_of_an_item_never_put_is_a_conflict(memory: MemoryStore) -> None:
    after = dataclasses.replace(FISH, status="forgotten")
    assert failed(run(memory.change(FISH, after))).kind == "conflict"
    assert failed(run(memory.get(FISH.id))).kind == "invalid_input"


def test_get_of_an_id_with_no_item_is_invalid_input(memory: MemoryStore) -> None:
    assert failed(run(memory.get("m-000000000000"))).kind == "invalid_input"


def test_get_gives_an_item_whatever_its_status(memory: MemoryStore) -> None:
    for place, status in enumerate(MEMORY_STATUSES):
        extra = {"replaced_by": FISH.id} if status == "replaced" else {}
        each = item(f"m-00000000000{place}", f"Fact number {place}.", status, **extra)
        put_all(memory, each)
        assert got(run(memory.get(each.id))) == each


def test_items_gives_every_item_sorted_by_id(memory: MemoryStore) -> None:
    held = dataclasses.replace(SISTER, status="quarantined", reason="inferred")
    put_all(memory, FISH, held, TAXES)
    listed = stored(run(memory.items()))
    assert listed.items == (TAXES, FISH, held)
    assert listed.skipped == ()


def test_two_reads_of_items_with_no_write_between_are_equal(
    memory: MemoryStore,
) -> None:
    put_all(memory, SISTER, FISH)
    assert run(memory.items()) == run(memory.items())


def test_an_empty_store_has_no_items(memory: MemoryStore) -> None:
    assert stored(run(memory.items())).items == ()
    assert found(run(memory.recall("fish", 5, False))) == ()


def test_an_accepted_item_is_found_by_a_matching_recall_at_once(
    memory: MemoryStore,
) -> None:
    put_all(memory, FISH, SISTER)
    assert found(run(memory.recall("does Sam eat fish", 5, False)))[0] == FISH.id
    assert SISTER.id in found(run(memory.recall("sister Maya", 5, False)))


def test_recall_gives_at_most_k(memory: MemoryStore) -> None:
    facts = [
        item(f"m-a0000000000{n}", f"Sam owns bicycle number {n}.") for n in range(6)
    ]
    put_all(memory, *facts)
    assert len(found(run(memory.recall("bicycle", 4, False)))) == 4
    assert len(found(run(memory.recall("bicycle", 20, False)))) == 6


def test_recall_of_fewer_than_one_gives_nothing(memory: MemoryStore) -> None:
    # Two matches, so a slice from the end would still give one.
    put_all(memory, FISH, item("m-0000000000f2", "Sam cooks fish for guests."))
    assert found(run(memory.recall("fish", 0, False))) == ()
    assert found(run(memory.recall("fish", -1, False))) == ()


@pytest.mark.parametrize("field", ["tainted", "private"])
def test_a_change_never_turns_tainted_or_private_on_or_off(
    memory: MemoryStore, field: str
) -> None:
    put_all(memory, FISH)
    flipped = dataclasses.replace(FISH, **{field: not getattr(FISH, field)})
    assert failed(run(memory.change(FISH, flipped))).kind == "invalid_input"
    assert got(run(memory.get(FISH.id))) == FISH


def test_recall_with_no_matching_word_gives_nothing(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    assert found(run(memory.recall("helicopter", 5, False))) == ()
    assert found(run(memory.recall("", 5, False))) == ()
    assert found(run(memory.recall("?!", 5, False))) == ()


@pytest.mark.parametrize("status", ["quarantined", "forgotten", "rejected", "replaced"])
def test_an_item_out_of_use_is_never_recalled(memory: MemoryStore, status: str) -> None:
    extra = {"replaced_by": SISTER.id} if status == "replaced" else {}
    out = dataclasses.replace(FISH, status=status, **extra)
    put_all(memory, out)
    assert found(run(memory.recall("fish vegetarian", 5, True))) == ()


def test_an_item_named_in_an_active_items_replaces_is_never_recalled(
    memory: MemoryStore,
) -> None:
    old = item("m-1a1a1a1a1a1a", "Sam's dentist is Dr Lee.")
    new = item("m-2b2b2b2b2b2b", "Sam's dentist is Dr Ahn.", replaces=old.id)
    put_all(memory, old, new)
    assert found(run(memory.recall("dentist", 5, False))) == (new.id,)


def test_an_item_named_by_a_held_correction_is_still_recalled(
    memory: MemoryStore,
) -> None:
    old = item("m-1a1a1a1a1a1a", "Sam's dentist is Dr Lee.")
    held = item(
        "m-2b2b2b2b2b2b",
        "Sam's dentist is Dr Ahn.",
        "quarantined",
        replaces=old.id,
        reason="tainted",
        tainted=True,
    )
    put_all(memory, old, held)
    assert found(run(memory.recall("dentist", 5, False))) == (old.id,)


def test_a_private_item_is_recalled_only_in_a_private_session(
    memory: MemoryStore,
) -> None:
    letter = item(
        "m-5e5e5e5e5e5e", "Sam's doctor moved the scan to Monday.", private=True
    )
    put_all(memory, letter, FISH)
    assert found(run(memory.recall("doctor scan Monday", 5, False))) == ()
    assert found(run(memory.recall("doctor scan Monday", 5, True))) == (letter.id,)


def test_a_change_out_of_use_is_seen_by_the_next_recall(memory: MemoryStore) -> None:
    put_all(memory, FISH)
    gone = dataclasses.replace(FISH, status="forgotten", reason="forgotten: wrong")
    assert run(memory.change(FISH, gone)) is None
    assert found(run(memory.recall("fish", 5, False))) == ()
    assert stored(run(memory.items())).items == (gone,)


def test_the_items_of_one_store_loaded_into_another_answer_get_the_same(
    memory: MemoryStore,
) -> None:
    # The migration test: everything an item is, its header included, comes
    # out of `items`, so another store can be filled from it.
    held = dataclasses.replace(SISTER, status="quarantined", reason="inferred")
    put_all(memory, FISH, held, TAXES)
    copy = InMemoryMemoryStore()
    for each in stored(run(memory.items())).items:
        assert run(copy.put(each)) is None
    for each in (FISH, held, TAXES):
        assert run(copy.get(each.id)) == run(memory.get(each.id))
    assert run(copy.items()) == run(memory.items())


def test_in_use_is_active_visible_and_replaced_by_no_active_item() -> None:
    old = item("m-1a1a1a1a1a1a", "Sam's dentist is Dr Lee.")
    new = item("m-2b2b2b2b2b2b", "Sam's dentist is Dr Ahn.", replaces=old.id)
    held = dataclasses.replace(new, status="quarantined")
    secret_letter = item("m-5e5e5e5e5e5e", "Sam's doctor moved the scan.", private=True)
    assert in_use(old, (old,), False)
    assert not in_use(old, (old, new), False)
    assert in_use(old, (old, held), False)
    assert in_use(new, (old, new), False)
    assert not in_use(held, (old, held), False)
    assert not in_use(secret_letter, (secret_letter,), False)
    assert in_use(secret_letter, (secret_letter,), True)


@pytest.mark.parametrize(
    "broken",
    [
        dataclasses.replace(FISH, text="Sam is vegetarian.\nSam eats fish."),
        dataclasses.replace(FISH, text=""),
        dataclasses.replace(FISH, id="m-short"),
        dataclasses.replace(FISH, created_at="yesterday"),
        dataclasses.replace(FISH, status="replaced"),
        dataclasses.replace(FISH, session_id=None),
        # A number too large for the file's header to hold.
        dataclasses.replace(FISH, reply_seq=10**18),
        dataclasses.replace(FISH, call_index=10**18),
    ],
)
def test_an_item_that_breaks_the_item_rules_is_never_saved(
    memory: MemoryStore, broken: MemoryItem
) -> None:
    assert failed(run(memory.put(broken))).kind == "invalid_input"
    assert stored(run(memory.items())).items == ()
    put_all(memory, FISH)
    if broken.id == FISH.id:
        assert failed(run(memory.change(FISH, broken))).kind == "invalid_input"
    assert got(run(memory.get(FISH.id))) == FISH
