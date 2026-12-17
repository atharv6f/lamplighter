"""What the lane does with an answer from the app: a press, with its proof, or words."""

import dataclasses
from typing import Literal

from lamplighter.core.button_answers import NO_PROOF_NOTICE, not_taken_text
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.next_move import SaveAnswer, SetAside, UseUp, next_move
from lamplighter.ports import InboxEntry, SavedProof, approval_code
from lamplighter.ports.owner_records import ProofKind
from tests.run_history import AT, SPEC, TOOLS, History, inbound, row
from tests.test_button_answers import needing_code
from tests.test_request_moves import JUST_AFTER, UNTIL, view, waiting

TOUCH = SavedProof(kind="presence", by="touch_id")
SIGNED = SavedProof(
    kind="signature", key="key-1", signature="c2lnbg==", signed_text="made-up"
)


def from_mac(
    answer: Literal["yes", "no"],
    proof: SavedProof | None = None,
    approval_id: str = "ap-1",
    at: str = JUST_AFTER,
    unexpected: bool = False,
) -> InboxEntry:
    made = dataclasses.replace(
        inbound("press-1"),
        channel="mac",
        kind="approval_answer",
        approval_id=approval_id,
        answer=answer,
        proof=proof,
        unexpected=unexpected,
        sent_at=at,
        received_at=at,
    )
    return row(9, made)


def typed_on_mac(text: str) -> InboxEntry:
    made = dataclasses.replace(
        inbound("typed-1", text), channel="mac", sent_at=JUST_AFTER
    )
    return row(9, dataclasses.replace(made, received_at=JUST_AFTER))


def lane_move(
    history: History,
    found: InboxEntry,
    proofs: tuple[ProofKind, ...] = ("presence", "code"),
) -> object:
    return next_move(
        view(history),
        (found,),
        SPEC,
        TOOLS,
        AT,
        NONE_REACHED,
        frozenset(),
        proofs=proofs,
    )


def saved(history: History, found: InboxEntry, proof: SavedProof | None) -> SaveAnswer:
    answer = found.inbound.answer
    assert answer is not None
    return SaveAnswer(found, view(history).open_calls[0], answer, proof)


def test_a_press_of_yes_or_no_to_a_question_a_press_answers_is_saved() -> None:
    history = waiting()
    for answer in ("yes", "no"):
        found = from_mac(answer)
        assert lane_move(history, found) == saved(history, found, None)


def test_a_yes_to_a_strong_question_is_saved_with_its_proof() -> None:
    history = needing_code()
    found = from_mac("yes", TOUCH)
    assert lane_move(history, found) == saved(history, found, TOUCH)


def test_a_yes_to_a_strong_question_with_no_proof_is_used_up() -> None:
    history = needing_code()
    found = from_mac("yes")
    assert lane_move(history, found) == UseUp(found, "ap-1", "no_proof")


def test_a_proof_of_a_kind_not_taken_now_is_used_up() -> None:
    # A key enrolled while the press waited: presence is no longer taken.
    history = needing_code()
    touched = from_mac("yes", TOUCH)
    assert lane_move(history, touched, proofs=("signature",)) == UseUp(
        touched, "ap-1", "no_proof"
    )
    signed = from_mac("yes", SIGNED)
    assert lane_move(history, signed) == UseUp(signed, "ap-1", "no_proof")


def test_a_no_to_a_strong_question_needs_no_proof() -> None:
    history = needing_code()
    found = from_mac("no", unexpected=True)
    assert lane_move(history, found) == saved(history, found, None)


def test_a_press_for_another_question_or_out_of_time_is_used_up_as_closed() -> None:
    history = waiting()
    other = from_mac("yes", approval_id="ap-2")
    assert lane_move(history, other) == UseUp(other, "ap-1", "closed")
    late = from_mac("yes", at=UNTIL)
    assert lane_move(history, late) == UseUp(late, "ap-1", "closed")


def test_words_from_the_app_never_answer_and_set_the_question_aside() -> None:
    # Neither a typed yes nor the question's code answers on the app.
    history = needing_code()
    request = view(history).open_calls[0].request
    assert request is not None
    for text in ("yes", approval_code("ap-1")):
        assert lane_move(history, typed_on_mac(text)) == SetAside(
            view(history).open_calls, request
        )


def test_the_notice_of_a_yes_without_its_proof() -> None:
    assert not_taken_text("no_proof", "ap-1", "ap-1", ()) == NO_PROOF_NOTICE
