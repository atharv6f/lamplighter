"""What the lane does with an answer from the app: a press, with its proof, or words."""

import dataclasses
from typing import Literal

from lamplighter.adapters import FakeProofs, made_up_signature
from lamplighter.core import NO_KEY, ProofsNow
from lamplighter.core.button_answers import NO_PROOF_NOTICE, not_taken_text
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.next_move import SaveAnswer, SetAside, UseUp, next_move
from lamplighter.core.signed_texts import always_text, question_text, read_only_text
from lamplighter.ports import InboxEntry, SavedProof, approval_code
from lamplighter.ports.json_value import JsonValue
from tests.run_history import AT, SPEC, TOOLS, History, call, inbound, row
from tests.test_button_answers import needing_code
from tests.test_request_moves import JUST_AFTER, UNTIL, asked, view, waiting

TOUCH = SavedProof(kind="presence", by="touch_id")
# A made-up key, enrolled and anchored, and the text a yes to the
# question `ap-1` is signed over: its id, its action's hash, its expiry.
KEY_ID = "1" * 64
PUBLIC_KEY = "made-up-public-key"
ENROLLED = ProofsNow(
    anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
)
QUESTION_TEXT = question_text("ap-1", "a" * 64, UNTIL)


def signed(text: str = QUESTION_TEXT, key: str = KEY_ID) -> SavedProof:
    return SavedProof(
        kind="signature",
        key=key,
        signature=made_up_signature(PUBLIC_KEY, text),
        signed_text=text,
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
    proofs: ProofsNow = NO_KEY,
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


def test_a_yes_takes_a_proof_as_your_setting_says_when_it_is_taken() -> None:
    risky, plain = needing_code(), waiting()
    found = from_mac("yes")
    never, every = ProofsNow(asked_at="never"), ProofsNow(asked_at="all")
    assert lane_move(risky, found, proofs=never) == saved(risky, found, None)
    assert lane_move(plain, found, proofs=every) == UseUp(found, "ap-1", "no_proof")
    touched = from_mac("yes", TOUCH)
    assert lane_move(plain, touched, proofs=every) == saved(plain, touched, TOUCH)


def asking(**said: JsonValue) -> History:
    history = History().start()
    asked(history, history.step_with(call("call_a")).seq, **said)
    return history


def test_what_the_question_says_of_itself_stands_over_what_the_phone_asks() -> None:
    # An email others see takes its code on the phone, and a press here.
    history = asking(code_reason="others_see", sensitive=False)
    found = from_mac("yes")
    assert lane_move(history, found) == saved(history, found, None)
    history = asking(code_reason=None, sensitive=True)
    assert lane_move(history, found) == UseUp(found, "ap-1", "no_proof")


def test_a_proof_of_a_kind_not_taken_now_is_used_up() -> None:
    # A key anchored while the press waited: presence is no longer taken.
    history = needing_code()
    touched = from_mac("yes", TOUCH)
    assert lane_move(history, touched, proofs=ENROLLED) == UseUp(
        touched, "ap-1", "no_proof"
    )
    # The last key taken out while it waited: a signature is not taken.
    signature = from_mac("yes", signed())
    assert lane_move(history, signature) == UseUp(signature, "ap-1", "no_proof")


def test_a_yes_signed_by_an_enrolled_key_over_the_question_is_saved() -> None:
    history = needing_code()
    found = from_mac("yes", signed())
    assert lane_move(history, found, proofs=ENROLLED) == saved(history, found, signed())


def test_a_signature_is_checked_again_before_the_yes_is_taken() -> None:
    # The link checked it when it saved the press. The lane checks it again,
    # so a row written some other way, or a key taken out since, never
    # stands for a yes.
    history = needing_code()
    other_question = question_text("ap-2", "a" * 64, UNTIL)
    wrong = (
        # Over another question's text.
        signed(other_question),
        # Saved as over this question's text, but signed over another.
        dataclasses.replace(signed(other_question), signed_text=QUESTION_TEXT),
        # By a key that is not enrolled.
        signed(key="2" * 64),
        # Good over this question, but saved as over another text, which a
        # later look would check it against.
        dataclasses.replace(signed(), signed_text=other_question),
    )
    for proof in wrong:
        found = from_mac("yes", proof)
        assert lane_move(history, found, proofs=ENROLLED) == UseUp(
            found, "ap-1", "no_proof"
        )
    unanchored = dataclasses.replace(ENROLLED, anchored=False)
    found = from_mac("yes", signed())
    assert lane_move(history, found, proofs=unanchored) == UseUp(
        found, "ap-1", "no_proof"
    )


def test_a_touch_for_always_is_a_yes_only_where_the_question_offered_it() -> None:
    text = always_text("ap-1", "a" * 64, UNTIL, ("sips", "*"))
    found = from_mac("yes", signed(text))
    offered = History().start()
    reply = offered.step_with(call("call_a"))
    asked(offered, reply.seq, code_reason="cannot_undo", always=["sips", "*"])
    assert lane_move(offered, found, proofs=ENROLLED) == saved(
        offered, found, signed(text)
    )
    assert lane_move(needing_code(), found, proofs=ENROLLED) == UseUp(
        found, "ap-1", "no_proof"
    )


def test_a_touch_only_to_read_is_a_yes_only_to_a_folders_question() -> None:
    text = read_only_text("ap-1", "a" * 64, UNTIL)
    found = from_mac("yes", signed(text))
    folder = History().start()
    reply = folder.step_with(call("call_a"))
    whole = {"folder": "/Users/mira/Taxes", "access": "change"}
    asked(folder, reply.seq, code_reason="standing_change", whole=whole)
    assert lane_move(folder, found, proofs=ENROLLED) == saved(
        folder, found, signed(text)
    )
    assert lane_move(needing_code(), found, proofs=ENROLLED) == UseUp(
        found, "ap-1", "no_proof"
    )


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
