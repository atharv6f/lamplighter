"""Each row of the answer rule on a channel with buttons, and its notices."""

import dataclasses
from typing import Literal

import pytest

from lamplighter.adapters import FakeProofs
from lamplighter.core.button_answers import (
    NOT_OPEN_NOTICE,
    ONLY_ON_MAC_NOTICE,
    TYPED_NOTICE,
    needs_code_text,
    not_taken_text,
    pressed_text,
)
from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.next_move import (
    DropPress,
    SaveAnswer,
    SetAside,
    StartRun,
    TakeMessages,
    UseUp,
    next_move,
)
from lamplighter.core.proofs_taken import ProofsNow
from lamplighter.core.upcasters import UPCASTERS
from lamplighter.ports import InboxEntry, SavedProof, Sender, approval_code
from tests.run_history import AT, SPEC, TOOLS, History, call, inbound, row
from tests.test_request_moves import (
    JUST_AFTER,
    asked,
    closed,
    move,
    view,
    waiting,
)

CODE = approval_code("ap-1")
# A made-up key, anchored and enrolled.
KEY_ID = "1" * 64
PUBLIC_KEY = "made-up-public-key"


def on_phone(native_id: str, text: str, at: str = JUST_AFTER) -> InboxEntry:
    made = dataclasses.replace(
        inbound(native_id, text), channel="telegram", sent_at=at, received_at=at
    )
    return row(7, made)


def press(
    answer: Literal["yes", "no"],
    approval_id: str = "ap-1",
    at: str = JUST_AFTER,
    channel: str = "telegram",
) -> InboxEntry:
    made = dataclasses.replace(
        inbound("p1"),
        channel=channel,
        kind="approval_answer",
        approval_id=approval_id,
        answer=answer,
        sent_at=at,
        received_at=at,
    )
    return row(8, made)


def needing_code() -> History:
    """A run whose one call to `wait` has a question only its code says yes to."""
    history = History().start()
    reply = history.step_with(call("call_a"))
    asked(history, reply.seq, code_reason="cannot_undo")
    return history


def save(
    history: History,
    found: InboxEntry,
    answer: str,
    proof: SavedProof | None = None,
) -> SaveAnswer:
    open_call = view(history).open_calls[0]
    return SaveAnswer(found, open_call, "yes" if answer == "yes" else "no", proof)


def set_aside(history: History) -> SetAside:
    made = view(history)
    request = made.open_calls[0].request
    assert request is not None
    return SetAside(made.open_calls, request)


def test_a_press_for_another_question_or_none_open_is_used_up_as_closed() -> None:
    history = waiting()
    other = press("yes", approval_id="ap-0")
    assert move(history, other) == UseUp(other, "ap-1", "closed")
    # A run with no question open: the press answers nothing.
    opened = History().start()
    found = press("yes")
    assert move(opened, found) == UseUp(found, None, "closed")


def test_a_press_with_no_run_open_starts_none() -> None:
    done = History().start()
    done.ready("Done.")
    done.end()
    found = press("no")
    later = on_phone("m2", "Hello again.")
    assert move(done, found, later) == DropPress(found, new_session=False)
    # A message before a press starts its run without the press.
    first = on_phone("m3", "Hello again.")
    assert move(done, first, found) == StartRun((first,), new_session=False)


def test_a_press_of_no_is_saved_and_of_yes_too_when_no_code_is_needed() -> None:
    history = waiting()
    no, yes = press("no"), press("yes")
    assert move(history, no) == save(history, no, "no")
    assert move(history, yes) == save(history, yes, "yes")


def test_a_yes_that_only_the_mac_gives_is_not_taken_from_the_phone() -> None:
    history = History().start()
    reply = history.step_with(call("call_a"))
    asked(history, reply.seq, code_reason="standing_change", only_on_mac=True)
    for found in (press("yes"), on_phone("m2", CODE), on_phone("m3", "yes")):
        assert move(history, found) == UseUp(found, "ap-1", "only_on_mac")
    no = press("no")
    assert move(history, no) == save(history, no, "no")


def test_a_question_whose_text_is_cut_takes_no_yes_from_the_phone() -> None:
    history = History().start()
    reply = history.step_with(call("call_a"))
    asked(history, reply.seq, code_reason=None, only_on_mac=True)
    no = press("no")
    for yes in (press("yes"), on_phone("m3", "yes")):
        assert move(history, yes) == UseUp(yes, "ap-1", "only_on_mac")
    assert move(history, no) == save(history, no, "no")


def test_a_press_of_yes_where_the_code_is_needed_is_used_up() -> None:
    history = needing_code()
    yes, no = press("yes"), press("no")
    assert move(history, yes) == UseUp(yes, "ap-1", "needs_code")
    # A no needs no code.
    assert move(history, no) == save(history, no, "no")


def test_the_code_typed_says_yes_and_no_other_digits_do() -> None:
    history = needing_code()
    code = on_phone("m2", f" {CODE}\t")
    # The yes is saved with its proof: the code.
    assert move(history, code) == save(history, code, "yes", SavedProof(kind="code"))
    # Full-width digits read as the same number to int(), and are not it.
    wide = on_phone("m3", "".join(chr(ord(d) + 0xFEE0) for d in CODE))
    assert move(history, wide) == set_aside(history)
    # Forwarded, it is outside text, which is never an answer.
    forwarded = dataclasses.replace(
        code, inbound=dataclasses.replace(code.inbound, outside=True)
    )
    assert move(history, forwarded) == set_aside(history)
    # Where no code is needed, the digits are any other message.
    plain = waiting()
    assert move(plain, code) == set_aside(plain)


def test_with_a_key_enrolled_the_code_typed_on_the_phone_still_says_yes() -> None:
    # A key takes the place of presence and the code over the link only:
    # the phone has no key, so its own typed code is still its yes.
    history = needing_code()
    code = on_phone("m2", CODE)
    enrolled = ProofsNow(
        anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
    )
    moved = next_move(
        view(history),
        (code,),
        SPEC,
        TOOLS,
        JUST_AFTER,
        NONE_REACHED,
        frozenset(),
        proofs=enrolled,
    )
    assert enrolled.for_questions == ("signature",)
    assert moved == save(history, code, "yes", SavedProof(kind="code"))


def test_a_typed_yes_or_no_on_a_buttons_channel_is_used_up() -> None:
    history = waiting()
    for text in ("yes", " No ", "YES"):
        typed = on_phone("m2", text)
        assert move(history, typed) == UseUp(typed, "ap-1", "typed")
    typed = on_phone("m2", "yes")
    assert move(needing_code(), typed) == UseUp(typed, "ap-1", "needs_code")


def test_at_the_terminal_a_typed_yes_answers_as_before() -> None:
    history = waiting()
    typed = row(7, dataclasses.replace(inbound("m2", "yes"), received_at=JUST_AFTER))
    assert move(history, typed) == save(history, typed, "yes")


def test_any_other_message_on_a_buttons_channel_sets_the_question_aside() -> None:
    history = waiting()
    other = on_phone("m2", "Actually, wait.")
    assert move(history, other) == set_aside(history)
    # A forwarded yes is outside text, not a slip of the thumb to tell off.
    typed = on_phone("m3", "yes")
    forwarded = dataclasses.replace(
        typed, inbound=dataclasses.replace(typed.inbound, outside=True)
    )
    assert move(history, forwarded) == set_aside(history)


def test_a_question_with_a_code_reason_this_code_does_not_know_is_a_bug() -> None:
    history = History().start()
    reply = history.step_with(call("call_a"))
    asked(history, reply.seq, code_reason="made-up")
    request = view(history).open_calls[0].request
    assert request is not None
    with pytest.raises(ValueError, match="no code reason made-up"):
        _ = request.code_reason


def test_a_press_from_a_channel_without_buttons_changes_nothing() -> None:
    history = waiting()
    odd = press("yes", channel="terminal")
    assert move(history, odd) == UseUp(odd, "ap-1", "closed")


def test_a_press_or_a_code_out_of_its_time_or_unverified_is_used_up() -> None:
    history = needing_code()
    before = "2026-11-26T07:30:00.000Z"
    early = press("no", at=before)
    assert move(history, early) == UseUp(early, "ap-1", "closed")
    early_code = on_phone("m2", CODE, at=before)
    assert move(history, early_code) == UseUp(early_code, "ap-1", "closed")
    stranger = press("no")
    stranger = dataclasses.replace(
        stranger,
        inbound=dataclasses.replace(
            stranger.inbound, sender=Sender(id="someone", verified=False)
        ),
    )
    assert move(history, stranger) == UseUp(stranger, "ap-1", "closed")


def test_waiting_messages_are_taken_without_a_press_behind_them() -> None:
    reopened = History().start()
    message, pressed = on_phone("m2", "And this."), press("yes")
    found = move(reopened, message, pressed)
    assert found == TakeMessages((message,))


def test_a_closed_question_s_press_is_told_how_it_closed() -> None:
    nothing = "This press changed nothing."
    for kind, fields, words in (
        ("approval_answered", {"answer": "yes"}, "already answered yes"),
        ("approval_answered", {"answer": "no"}, "already answered no"),
        ("approval_expired", {}, "already closed with no answer"),
        ("approval_superseded", {"by": "message"}, "already set aside by your message"),
        ("approval_superseded", {"by": "run_end"}, "already closed when its run ended"),
    ):
        history = waiting()
        closed(history, kind, **fields)
        text = pressed_text("ap-1", history.events)
        assert text == f"That question was {words}. {nothing}"
    assert pressed_text("ap-9", waiting().events) == NOT_OPEN_NOTICE
    assert pressed_text(None, waiting().events) == NOT_OPEN_NOTICE


def test_the_notice_of_each_reason() -> None:
    events = waiting().events
    assert not_taken_text("typed", None, "ap-1", events) == TYPED_NOTICE
    assert not_taken_text("needs_code", None, "ap-1", events) == (
        f"This one needs the code. Type {CODE} to run it once."
    )
    assert not_taken_text("only_on_mac", None, "ap-1", events) == ONLY_ON_MAC_NOTICE
    assert not_taken_text("closed", "ap-9", "ap-1", events) == NOT_OPEN_NOTICE


def test_the_code_s_test_vector_and_its_notice() -> None:
    assert approval_code("0123456789abcdef") == "1126"
    assert needs_code_text("0123456789abcdef") == (
        "This one needs the code. Type 1126 to run it once."
    )


def test_a_question_saved_before_buttons_takes_a_press() -> None:
    upcast = UPCASTERS[("approval_asked", 1)]
    assert upcast({"approval_id": "ap-1"}, AT) == {
        "approval_id": "ap-1",
        "code_reason": None,
    }
