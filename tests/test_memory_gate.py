"""The write gate: one test per step, each beside the step after it."""

import dataclasses
import hashlib
from typing import Any

from lamplighter.core.memory_gate import (
    Candidate,
    Decision,
    gate,
    item_id,
    reaches_as_far,
    retirements,
    twins,
)
from lamplighter.core.secret_shapes import secret_shape
from lamplighter.ports import MemoryItem, MemoryStatus, canonical_json, in_use
from tests.memory_kit import AT, LATER, by_command, item

FACT = "Sam is vegetarian and does not eat fish."
SAID = "I don't eat fish either, by the way"
KNOWN = "made-up-known-secret-77"


def looks_secret(text: str) -> str | None:
    if KNOWN in text:
        return "known_secret"
    return secret_shape(text)


def candidate(**fields: Any) -> Candidate:
    made = Candidate(
        text=FACT,
        type="user",
        quote="don't eat fish either",
        replaces=None,
        proposed_by="agent",
        session_id="s-7c1e",
        reply_seq=41,
        call_index=0,
        tainted=False,
        private=False,
        sees_private=False,
        your_words=((40, SAID),),
        run_count=0,
        max_per_run=10,
        at=LATER,
    )
    return dataclasses.replace(made, **fields)


def decide(made: Candidate, *stored: MemoryItem) -> Decision:
    return gate(made, stored, looks_secret)


def twin(item_id_: str, status: MemoryStatus = "active", **fields: Any) -> MemoryItem:
    extra = {"replaced_by": "m-ffffffffffff"} if status == "replaced" else {}
    return item(
        item_id_, "sam is VEGETARIAN and does not eat fish", status, **extra, **fields
    )


def test_the_id_is_the_hash_of_the_call_and_the_normal_text() -> None:
    made = candidate(text="  SAM is vegetarian and does not eat fish  ")
    body = canonical_json(
        ["memory", "s-7c1e", 41, 0, "sam is vegetarian and does not eat fish"]
    )
    assert item_id(made) == "m-" + hashlib.sha256(body.encode()).hexdigest()[:12]
    assert item_id(made) == item_id(candidate())
    assert item_id(made) != item_id(candidate(call_index=1))


def test_a_command_candidates_id_is_the_hash_of_its_time_and_text() -> None:
    made = candidate(
        proposed_by="you", session_id=None, reply_seq=None, call_index=None
    )
    body = canonical_json(
        ["memory", "command", LATER, "sam is vegetarian and does not eat fish"]
    )
    assert item_id(made) == "m-" + hashlib.sha256(body.encode()).hexdigest()[:12]


# The gate's steps, in order. Each test below passes the step before its
# own and is stopped by its own step, so a reordering fails a test.
def test_an_agent_candidate_with_no_source_is_rejected_first() -> None:
    for missing in ("session_id", "reply_seq", "call_index"):
        made = candidate(**{missing: None}, run_count=10)
        decided = decide(made)
        assert (decided.outcome, decided.reason) == ("rejected", "no_source")
        assert decided.item is None


def test_a_saved_item_answers_as_saved_before_the_run_count() -> None:
    made = candidate(run_count=10)
    cases: tuple[tuple[MemoryStatus, str], ...] = (
        ("active", "accepted"),
        ("quarantined", "quarantined"),
        ("forgotten", "rejected"),
        ("rejected", "rejected"),
        ("replaced", "rejected"),
    )
    for status, outcome in cases:
        extra = {"replaced_by": "m-ffffffffffff"} if status == "replaced" else {}
        saved = item(item_id(made), FACT, status, **extra)
        decided = decide(made, saved)
        assert (decided.outcome, decided.reason) == (outcome, "already_saved")
        assert decided.item == saved


def test_already_saved_works_out_the_retirements_still_to_do() -> None:
    old = item("m-1a1a1a1a1a1a", "Sam eats fish.")
    held = twin("m-2b2b2b2b2b2b", "quarantined", reason="inferred")
    done = twin("m-3c3c3c3c3c3c", "replaced", tainted=True)
    made = candidate(replaces=old.id)
    saved = item(item_id(made), FACT, replaces=old.id)
    decided = decide(made, old, held, done, saved)
    assert decided.reason == "already_saved"
    assert decided.replace == (old.id, held.id)
    half_done = dataclasses.replace(old, status="replaced", replaced_by=saved.id)
    assert decide(made, half_done, held, done, saved).replace == (held.id,)


def test_a_run_at_its_most_proposals_is_refused_before_the_text_is_read() -> None:
    decided = decide(candidate(run_count=10, text=" "))
    assert (decided.outcome, decided.reason) == ("rejected", "too_many")
    assert decide(candidate(run_count=9)).outcome == "accepted"


def test_an_empty_or_long_text_is_refused_before_its_characters() -> None:
    assert decide(candidate(text="   ")).reason == "empty"
    assert decide(candidate(text="a\u200b" * 151)).reason == "too_long"
    assert decide(candidate(text=" " + "a" * 300 + " ")).outcome == "accepted"
    assert decide(candidate(text="a" * 301)).reason == "too_long"


def test_a_hidden_character_in_the_text_or_quote_is_refused_before_the_type() -> None:
    decided = decide(candidate(text="Sam is\u200bvegetarian.", type="hobby"))
    assert (decided.reason, decided.detail) == ("hidden_character", "U+200B")
    decided = decide(candidate(quote="don't eat\u202efish", type="hobby"))
    assert (decided.reason, decided.detail) == ("hidden_character", "U+202E")
    assert decide(candidate(text="Sam is\tvegetarian.")).detail == "U+0009"


def test_white_space_in_the_quote_is_folded_before_the_character_rule() -> None:
    decided = decide(candidate(quote="don't eat\nfish   either"))
    assert (decided.outcome, decided.reason) == ("accepted", "your_words")
    assert decided.item is not None
    assert decided.item.quote == "don't eat fish either"
    narrow = decide(candidate(quote="don't\u202feat fish"))
    assert (narrow.outcome, narrow.reason) == ("accepted", "your_words")


def test_a_type_not_of_the_four_is_refused_before_the_secret_rules() -> None:
    decided = decide(candidate(type="hobby", text=f"Sam's pin is {KNOWN}"))
    assert decided.reason == "bad_type"


def test_a_text_or_quote_that_looks_secret_is_refused_before_replaces() -> None:
    decided = decide(
        candidate(text=f"Sam's code is {KNOWN}", replaces="m-000000000000")
    )
    assert (decided.reason, decided.detail) == ("looks_secret", "known_secret")
    decided = decide(candidate(quote="the wifi password is hunter22"))
    assert (decided.reason, decided.detail) == ("looks_secret", "keyword_value")


def test_replaces_must_name_an_item_in_use() -> None:
    gone = item("m-1a1a1a1a1a1a", "Sam eats fish.", "forgotten")
    same = twin("m-2b2b2b2b2b2b")
    decided = decide(candidate(replaces=gone.id), gone, same)
    assert decided.reason == "bad_replaces"
    assert decide(candidate(replaces="m-999999999999")).reason == "bad_replaces"
    hidden = dataclasses.replace(
        item("m-1a1a1a1a1a1a", "Sam eats fish.", private=True), session_id="other"
    )
    assert decide(candidate(replaces=hidden.id), hidden).reason == "bad_replaces"
    # A chat you sent out may mend what it saved itself while it was kept here.
    own = dataclasses.replace(hidden, session_id=candidate().session_id)
    assert decide(candidate(replaces=own.id), own).replace == (own.id,)


def test_a_correction_kept_here_leaves_the_shared_item_to_the_others() -> None:
    shared = item("m-1a1a1a1a1a1a", "Sam eats fish.")
    mine = item("m-2b2b2b2b2b2b", "Sam eats fish on Fridays.", private=True)
    in_private = candidate(private=True, sees_private=True, replaces=shared.id)
    decided = decide(in_private, shared, mine)
    assert (decided.outcome, decided.replace) == ("accepted", ())
    corrected = decided.item
    assert corrected is not None and corrected.replaces == shared.id
    assert in_use(shared, (shared, corrected), private=False)
    assert not in_use(shared, (shared, corrected), private=True)
    # A shared correction of a private item loses no session the fact.
    seen_all = candidate(sees_private=True, replaces=mine.id)
    decided = decide(seen_all, shared, mine)
    assert (decided.outcome, decided.replace) == ("accepted", (mine.id,))


def test_words_said_again_past_a_correction_kept_here_are_there_once() -> None:
    shared = item("m-1a1a1a1a1a1a", FACT)
    correction = item(
        "m-2b2b2b2b2b2b", "Sam eats fish now.", private=True, replaces=shared.id
    )
    decided = decide(candidate(sees_private=True), shared, correction)
    # The other sessions would be told it twice with both in use.
    assert (decided.outcome, decided.replace) == ("accepted", (shared.id,))


def test_an_untainted_twin_in_use_makes_a_duplicate_and_is_confirmed() -> None:
    same = twin("m-2b2b2b2b2b2b")
    decided = decide(candidate(), same)
    assert (decided.outcome, decided.reason) == ("rejected", "duplicate")
    assert decided.item == same
    assert decided.confirm == same.id


def test_a_confirm_never_moves_a_twin_time_back() -> None:
    # A call of an older reply, run late, must not undo a newer confirm.
    newer = "2026-12-01T00:00:00.000Z"
    same = twin("m-2b2b2b2b2b2b", confirmed_at=newer, changed_at=newer)
    decided = decide(candidate(), same)
    assert (decided.reason, decided.item, decided.confirm) == ("duplicate", same, None)


def test_a_duplicate_that_would_be_held_is_not_confirmed() -> None:
    same = twin("m-2b2b2b2b2b2b")
    refused = twin("m-3c3c3c3c3c3c", "rejected", reason="rejected")
    decided = decide(candidate(quote=None), same, refused)
    assert (decided.reason, decided.confirm) == ("duplicate", None)
    assert decided.item == same


def test_a_held_twin_makes_a_duplicate_of_a_candidate_that_would_be_held() -> None:
    held = twin("m-2b2b2b2b2b2b", "quarantined", reason="inferred")
    decided = decide(candidate(tainted=True), held)
    assert (decided.reason, decided.item) == ("duplicate", held)
    tainted_in_use = twin("m-3c3c3c3c3c3c", tainted=True)
    decided = decide(candidate(quote=None), tainted_in_use)
    assert (decided.reason, decided.item, decided.confirm) == (
        "duplicate",
        tainted_in_use,
        None,
    )


def test_a_twin_the_session_cannot_see_is_no_twin() -> None:
    private_twin = twin("m-2b2b2b2b2b2b", private=True)
    decided = decide(candidate(), private_twin)
    assert decided.outcome == "accepted"
    assert decided.replace == ()


def test_a_twin_of_the_other_privacy_is_no_twin() -> None:
    # Your add of a fact a private item holds still gives every session
    # the fact.
    mine = twin("m-2b2b2b2b2b2b", private=True)
    made = candidate(
        proposed_by="you",
        session_id=None,
        reply_seq=None,
        call_index=None,
        quote=None,
        sees_private=True,
        at=AT,
    )
    decided = decide(made, mine)
    assert (decided.outcome, decided.reason) == ("accepted", "command")
    assert decided.item is not None and not decided.item.private
    assert decided.replace == ()


def test_a_shared_twin_in_use_makes_a_private_candidate_a_duplicate() -> None:
    shared = twin("m-2b2b2b2b2b2b")
    decided = decide(candidate(private=True, sees_private=True), shared)
    assert (decided.reason, decided.item) == ("duplicate", shared)


def test_a_shared_item_retires_a_private_held_twin() -> None:
    mine = twin("m-bbbbbbbbbbbb", "quarantined", reason="inferred", private=True)
    decided = decide(candidate(sees_private=True), mine)
    assert (decided.outcome, decided.replace) == ("accepted", (mine.id,))


def test_a_private_session_leaves_a_shared_tainted_twin_alone() -> None:
    # Retiring it would leave ordinary sessions without the fact.
    shared = twin("m-0a0a0a0a0a0a", tainted=True, source="agent", reason="approved")
    held = twin("m-bbbbbbbbbbbb", "quarantined", reason="inferred")
    decided = decide(candidate(private=True, sees_private=True), shared, held)
    assert (decided.outcome, decided.reason) == ("accepted", "your_words")
    assert decided.replace == ()


def test_a_held_candidate_whose_twin_you_refused_is_refused_before_your_command() -> (
    None
):
    refused = twin("m-3c3c3c3c3c3c", "rejected", reason="rejected")
    assert decide(candidate(quote=None), refused).reason == "refused_before"
    assert decide(candidate(tainted=True), refused).reason == "refused_before"
    # A fact you state yourself is accepted, whatever you refused before.
    assert decide(candidate(), refused).reason == "your_words"


def test_your_command_is_accepted_before_taint_is_read() -> None:
    made = candidate(
        proposed_by="you",
        session_id=None,
        reply_seq=None,
        call_index=None,
        quote=None,
        tainted=True,
        sees_private=True,
        at=AT,
    )
    decided = decide(made)
    assert (decided.outcome, decided.reason) == ("accepted", "command")
    assert decided.item == by_command(
        item_id(made), FACT, tainted=True, created_at=AT, confirmed_at=AT, changed_at=AT
    )


def test_a_tainted_call_is_held_even_with_a_true_quote() -> None:
    decided = decide(candidate(tainted=True))
    assert (decided.outcome, decided.reason) == ("quarantined", "tainted")
    assert decided.item is not None
    assert (decided.item.source, decided.item.tainted) == ("agent", True)


def test_a_quote_found_in_your_words_is_accepted_as_yours() -> None:
    decided = decide(candidate())
    assert (decided.outcome, decided.reason) == ("accepted", "your_words")
    assert decided.item == item(
        item_id(candidate()),
        FACT,
        quote="don't eat fish either",
        created_at=LATER,
        confirmed_at=LATER,
        changed_at=LATER,
    )


def test_a_quote_from_after_the_reply_is_not_found() -> None:
    decided = decide(candidate(your_words=((42, SAID),)))
    assert (decided.outcome, decided.reason) == ("quarantined", "inferred")


def test_a_fact_in_your_own_words_needs_no_other_quote() -> None:
    said = ((40, "Remember that  the made-up bin is GREEN, please."),)
    bin_fact = "The made-up bin is green."
    for quote in (None, " "):
        decided = decide(candidate(text=bin_fact, quote=quote, your_words=said))
        assert (decided.outcome, decided.reason) == ("accepted", "your_words")
        assert decided.item is not None
        assert decided.item.quote == bin_fact
    # Not when only part of it is yours, nor when you said it only later, nor
    # once the chat has read text from outside.
    more = candidate(text=f"{bin_fact} It is full.", quote=None, your_words=said)
    later = candidate(text=bin_fact, quote=None, your_words=((42, said[0][1]),))
    tainted = candidate(text=bin_fact, quote=None, your_words=said, tainted=True)
    for made in (more, later, tainted):
        assert decide(made).outcome == "quarantined"
    assert decide(more).reason == decide(later).reason == "inferred"


def test_a_candidate_with_no_quote_found_is_held_as_inferred() -> None:
    for quote in (None, "something you never said"):
        decided = decide(candidate(quote=quote))
        assert (decided.outcome, decided.reason) == ("quarantined", "inferred")
        assert decided.item is not None
        assert decided.item.source == "agent"


def test_a_private_candidate_makes_a_private_item() -> None:
    decided = decide(candidate(private=True, sees_private=True))
    assert decided.item is not None and decided.item.private


def test_an_accepted_item_retires_the_named_then_held_then_tainted_twins() -> None:
    old = item("m-1a1a1a1a1a1a", "Sam eats fish on Fridays.")
    held_b = twin("m-bbbbbbbbbbbb", "quarantined", reason="inferred")
    held_a = twin("m-aaaaaaaaaaaa", "quarantined", reason="tainted", tainted=True)
    approved = twin("m-0a0a0a0a0a0a", tainted=True, source="agent", reason="approved")
    decided = decide(candidate(replaces=old.id), old, held_b, held_a, approved)
    assert decided.outcome == "accepted"
    assert decided.replace == (old.id, held_a.id, held_b.id, approved.id)


def test_your_words_after_an_approved_tainted_twin_replace_it() -> None:
    approved = twin("m-0a0a0a0a0a0a", tainted=True, source="agent", reason="approved")
    decided = decide(candidate(), approved)
    assert (decided.outcome, decided.reason) == ("accepted", "your_words")
    assert decided.replace == (approved.id,)


def test_a_held_candidate_retires_nothing_yet() -> None:
    old = item("m-1a1a1a1a1a1a", "Sam eats fish on Fridays.")
    decided = decide(candidate(quote=None, replaces=old.id), old)
    assert decided.outcome == "quarantined"
    assert decided.replace == ()
    assert decided.item is not None and decided.item.replaces == old.id


def test_twins_are_visible_items_with_the_same_normal_text_but_its_own() -> None:
    own = item("m-000000000001", FACT)
    same = twin("m-000000000002", "forgotten")
    hidden = twin("m-000000000003", private=True)
    other = item("m-000000000004", "Sam eats fish.")
    found = twins(FACT, (own, same, hidden, other), False, own.id)
    assert found == (same,)
    assert twins(FACT, (own, same, hidden, other), True, own.id) == (same, hidden)


def test_only_a_private_item_falls_short_of_a_shared_one() -> None:
    assert reaches_as_far(False, False) and reaches_as_far(False, True)
    assert reaches_as_far(True, True)
    assert not reaches_as_far(True, False)


def test_retirements_of_a_tainted_or_held_item_are_none() -> None:
    held = twin("m-000000000002", "quarantined")
    tainted = item("m-000000000001", FACT, tainted=True)
    assert retirements(tainted, (tainted, held), False) == ()
    assert retirements(held, (held, tainted), False) == ()
