"""The promises of the inbox port, checked on every inbox."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from typing import Any

import pytest

from lamplighter.adapters import NotifyingInbox
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.adapters.redacting import RedactingInbox, Redaction
from lamplighter.ports import (
    JOBS_CHANNEL,
    MOST_MESSAGE_FILES,
    MOST_MESSAGE_IMAGES,
    MOST_MESSAGE_LINKS,
    Accepted,
    ChangedCall,
    CommentedText,
    Failure,
    FollowUp,
    HowToAnswer,
    Inbound,
    Inbox,
    InboxEntry,
    NewerTurns,
    SavedProof,
    Secret,
    SentLink,
    WorkspaceAsk,
    WorkspaceRequest,
)
from tests.contract.stores import MAX_RECORD_BYTES, Stores
from tests.store_samples import PHOTO, REPORT, inbound, with_photo


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def accepted(result: Accepted | Failure) -> Accepted:
    assert isinstance(result, Accepted), result
    return result


def failure_of(result: object) -> Failure:
    assert isinstance(result, Failure), f"expected a failure, got {result!r}"
    return result


def pending(inbox: Inbox) -> tuple[InboxEntry, ...]:
    entries = run(inbox.pending())
    assert not isinstance(entries, Failure), entries
    return entries


@pytest.fixture(params=["plain", "notifying"])
def inbox(stores: Stores, request: pytest.FixtureRequest) -> Inbox:
    # The inbox the owner link's signal hub hears keeps every promise of
    # the inbox it wraps.
    plain = stores.inbox()
    return plain if request.param == "plain" else NotifyingInbox(plain, lambda: None)


def test_an_accepted_message_is_pending_with_every_field(inbox: Inbox) -> None:
    first = accepted(run(inbox.accept(with_photo())))
    assert first.is_new
    assert first.inbox_id >= 1
    kept = InboxEntry(inbox_id=first.inbox_id, inbound=with_photo())
    assert pending(inbox) == (kept,)


def test_the_answers_you_marked_are_pending_in_their_order(inbox: Inbox) -> None:
    marked = dataclasses.replace(inbound(), answers="s/1/0/asked", picked=("b", "a"))
    accepted(run(inbox.accept(marked)))
    assert [entry.inbound for entry in pending(inbox)] == [marked]


def test_a_second_accept_of_one_message_writes_nothing_and_keeps_the_first(
    inbox: Inbox,
) -> None:
    first = accepted(run(inbox.accept(inbound())))
    later_copy = dataclasses.replace(inbound(), text="an edited copy")
    second = accepted(run(inbox.accept(later_copy)))
    assert second == Accepted(inbox_id=first.inbox_id, is_new=False)
    assert [e.inbound.text for e in pending(inbox)] == [inbound().text]


def test_one_native_id_on_two_channels_is_two_messages(inbox: Inbox) -> None:
    run(inbox.accept(inbound("8812", channel="telegram")))
    assert accepted(run(inbox.accept(inbound("8812", channel="terminal")))).is_new


def test_pending_gives_messages_in_the_order_they_arrived(inbox: Inbox) -> None:
    for native_id in ("3", "1", "2"):
        run(inbox.accept(inbound(native_id)))
    assert [e.inbound.native_id for e in pending(inbox)] == ["3", "1", "2"]


def test_a_routed_message_is_no_longer_pending(inbox: Inbox) -> None:
    first = accepted(run(inbox.accept(inbound("1"))))
    run(inbox.accept(inbound("2")))
    assert run(inbox.mark_routed(first.inbox_id, "sess-a", 4)) is None
    assert [e.inbound.native_id for e in pending(inbox)] == ["2"]


def test_routing_again_to_the_same_place_changes_nothing(inbox: Inbox) -> None:
    first = accepted(run(inbox.accept(inbound())))
    run(inbox.mark_routed(first.inbox_id, "sess-a", 4))
    assert run(inbox.mark_routed(first.inbox_id, "sess-a", 4)) is None


@pytest.mark.parametrize(("session_id", "seq"), [("sess-b", 4), ("sess-a", 5)])
def test_routing_again_to_another_place_is_a_conflict(
    inbox: Inbox, session_id: str, seq: int
) -> None:
    first = accepted(run(inbox.accept(inbound())))
    run(inbox.mark_routed(first.inbox_id, "sess-a", 4))
    failure = failure_of(run(inbox.mark_routed(first.inbox_id, session_id, seq)))
    assert (failure.kind, failure.effect) == ("conflict", "none")


@pytest.mark.parametrize("inbox_id", [0, -1, 99])
def test_an_inbox_id_never_given_out_is_refused(inbox: Inbox, inbox_id: int) -> None:
    run(inbox.accept(inbound()))
    failure = failure_of(run(inbox.mark_routed(inbox_id, "sess-a", 1)))
    assert failure.kind == "invalid_input"


def test_a_routing_that_breaks_a_rule_is_refused(inbox: Inbox) -> None:
    first = accepted(run(inbox.accept(inbound())))
    for session_id, seq in (("-sess", 1), ("sess-a", 0)):
        failure = failure_of(run(inbox.mark_routed(first.inbox_id, session_id, seq)))
        assert failure.kind == "invalid_input"
    assert len(pending(inbox)) == 1


def test_a_message_over_the_size_limit_is_too_large(inbox: Inbox) -> None:
    big = dataclasses.replace(inbound(), text="x" * MAX_RECORD_BYTES)
    failure = failure_of(run(inbox.accept(big)))
    assert (failure.kind, failure.effect) == ("too_large", "none")
    assert pending(inbox) == ()


LINKED = SentLink("chat", "sess-b", "Beans", "Made up.", outside=False, at=7)
BROKEN = {
    "a channel with a capital": dataclasses.replace(inbound(), channel="Telegram"),
    "a channel that is too long": dataclasses.replace(inbound(), channel="t" * 33),
    "an empty native id": dataclasses.replace(inbound(), native_id=""),
    "a native id that is too long": dataclasses.replace(inbound(), native_id="1" * 257),
    "an empty conversation": dataclasses.replace(inbound(), conversation=""),
    "a time with no milliseconds": dataclasses.replace(
        inbound(), sent_at="2026-11-26T07:35:10Z"
    ),
    "a command with no name": dataclasses.replace(inbound(), kind="command"),
    "a message with a command name": dataclasses.replace(inbound(), command="stop"),
    "an answer with no question": dataclasses.replace(
        inbound(), kind="approval_answer", answer="yes"
    ),
    "a message with an answer": dataclasses.replace(inbound(), answer="no"),
    "an image with no hash": dataclasses.replace(
        inbound(),
        images=(
            dataclasses.replace(
                PHOTO, handle=dataclasses.replace(PHOTO.handle, sha256="photo")
            ),
        ),
    ),
    "an image with no width": dataclasses.replace(
        inbound(), images=(dataclasses.replace(PHOTO, width=0),)
    ),
    "one image too many": dataclasses.replace(
        inbound(), images=(PHOTO,) * (MOST_MESSAGE_IMAGES + 1)
    ),
    "a page too many beside the images": dataclasses.replace(
        inbound(), images=(PHOTO,) * MOST_MESSAGE_IMAGES, files=(REPORT,)
    ),
    "one file too many": dataclasses.replace(
        inbound(), files=(dataclasses.replace(REPORT, pictured=0),)
        * (MOST_MESSAGE_FILES + 1),
    ),
    "a file with no hash": dataclasses.replace(
        inbound(),
        files=(
            dataclasses.replace(
                REPORT,
                file=dataclasses.replace(
                    REPORT.file,
                    text=dataclasses.replace(REPORT.file.text, sha256="tea"),
                ),
            ),
        ),
    ),
    "a file with no name": dataclasses.replace(
        inbound(),
        files=(
            dataclasses.replace(
                REPORT, file=dataclasses.replace(REPORT.file, name="")
            ),
        ),
    ),
    "a command with a file": dataclasses.replace(
        inbound(), kind="command", command="stop", files=(REPORT,)
    ),
    "a command with an image": dataclasses.replace(
        inbound(), kind="command", command="stop", images=(PHOTO,)
    ),
    "marked answers to no question": dataclasses.replace(inbound(), picked=("a",)),
    "text that is no JSON": dataclasses.replace(inbound(), text="\ud800"),
    "v zero": dataclasses.replace(inbound(), v=0),
    "an empty reply_to": dataclasses.replace(inbound(), reply_to=""),
    "a reply_to that is too long": dataclasses.replace(inbound(), reply_to="1" * 257),
    "an unexpected yes": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        unexpected=True,
    ),
    "a proof with a no": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="no",
        proof=SavedProof(kind="presence", by="touch_id"),
    ),
    "a presence proof with no prompt": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="presence"),
    ),
    "a presence proof with a key": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="presence", by="touch_id", key="key-1"),
    ),
    "a signature proof with no signed text": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="signature", key="key-1", signature="c2ln"),
    ),
    "a command that names a skill": dataclasses.replace(
        inbound(), kind="command", text="", command="stop", skill="notes"
    ),
    "an empty skill": dataclasses.replace(inbound(), skill=""),
    "a presence proof by something else": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="presence", by="face_id"),
    ),
    "a signature proof that names a prompt": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(
            kind="signature", by="touch_id", key="key-1", signature="c2ln",
            signed_text="yes to ask-3",
        ),
    ),
    "a yes with a proof that names a skill": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="presence", by="touch_id"), skill="notes",
    ),
    "a signature proof with an empty key": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(
            kind="signature", key="", signature="c2ln", signed_text="yes to ask-3"
        ),
    ),
    "a code proof that names a prompt": dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=SavedProof(kind="code", by="touch_id"),
    ),
    "a command kept on this Mac": dataclasses.replace(
        inbound(), kind="command", text="", command="stop", on_this_mac=True
    ),
    "one link too many": dataclasses.replace(
        inbound(), links=(LINKED,) * (MOST_MESSAGE_LINKS + 1)
    ),
    "a command with a link": dataclasses.replace(
        inbound(), kind="command", text="", command="stop", links=(LINKED,)
    ),
    "a command with newer turns of a chat": dataclasses.replace(
        inbound(), kind="command", text="", command="stop",
        newer=(NewerTurns("sess-b", count=1, first=3, at=9),),
    ),
    "a command that says how it is answered": dataclasses.replace(
        inbound(), kind="command", text="", command="stop", how=HowToAnswer()
    ),
    "a follow-up that comes from a chat": dataclasses.replace(
        inbound(), follow_up=FollowUp((7,))
    ),
    "a follow-up about nothing": dataclasses.replace(
        inbound(), channel=JOBS_CHANNEL, follow_up=FollowUp(())
    ),
    "a follow-up about an event with no place": dataclasses.replace(
        inbound(), channel=JOBS_CHANNEL, follow_up=FollowUp((7, 0))
    ),
}  # fmt: skip


def test_a_follow_up_of_a_job_comes_back_as_it_was_put(inbox: Inbox) -> None:
    row = dataclasses.replace(
        inbound(), channel=JOBS_CHANNEL, follow_up=FollowUp((7, 9))
    )
    accepted(run(inbox.accept(row)))
    assert [each.inbound for each in pending(inbox)] == [row]


@pytest.mark.parametrize("broken", BROKEN.values(), ids=BROKEN.keys())
def test_a_message_that_breaks_a_rule_is_refused(inbox: Inbox, broken: Inbound) -> None:
    failure = failure_of(run(inbox.accept(broken)))
    assert (failure.kind, failure.effect) == ("invalid_input", "none")
    assert pending(inbox) == ()


def test_a_command_and_an_approval_answer_are_accepted(inbox: Inbox) -> None:
    command = dataclasses.replace(inbound("1"), kind="command", text="", command="stop")
    answer = dataclasses.replace(
        inbound("2"), kind="approval_answer", approval_id="ask-3", answer="yes"
    )
    run(inbox.accept(command))
    run(inbox.accept(answer))
    assert [e.inbound for e in pending(inbox)] == [command, answer]


def test_a_forwarded_kept_reply_keeps_its_three_marks(inbox: Inbox) -> None:
    marked = dataclasses.replace(
        inbound(), outside=True, reply_to="m:1:7", kept_here=True
    )
    first = accepted(run(inbox.accept(marked)))
    assert pending(inbox) == (InboxEntry(inbox_id=first.inbox_id, inbound=marked),)


def test_a_coding_sessions_first_row_keeps_the_copy_it_asks_for(
    inbox: Inbox,
) -> None:
    request = WorkspaceRequest(
        repo="shop",
        base="main",
        head=None,
        mode="code",
        pull=None,
        kept_here=True,
        head_is_own=True,
        job="nightly-shop",
    )
    asking = dataclasses.replace(
        inbound(), workspace=WorkspaceAsk("w" + "1" * 16, request)
    )
    first = accepted(run(inbox.accept(asking)))
    assert pending(inbox) == (InboxEntry(inbox_id=first.inbox_id, inbound=asking),)


def test_a_message_not_routed_yet_is_in_its_conversation(inbox: Inbox) -> None:
    run(inbox.accept(inbound("8812")))
    assert run(inbox.session_of("telegram", "8812")) == "chat-1"


def test_a_routed_message_is_in_the_session_it_was_routed_to(inbox: Inbox) -> None:
    first = accepted(run(inbox.accept(inbound("8812"))))
    run(inbox.mark_routed(first.inbox_id, "sess-b", 2))
    assert run(inbox.session_of("telegram", "8812")) == "sess-b"


def test_what_is_shown_with_a_message_is_scrubbed_of_secrets() -> None:
    value = "made-up-inbox-secret-2b8d60f1c7a94e35"
    hits: list[str] = []
    redaction = Redaction(
        (Secret("anthropic", value),), lambda store, _name: hits.append(store)
    )
    scrubbing = RedactingInbox(InMemoryInbox(MAX_RECORD_BYTES), redaction)
    shown = CommentedText(1, f"The key is {value}.", False)
    told = dataclasses.replace(inbound("shown"), commented=shown)
    accepted(run(scrubbing.accept(told)))
    (entry,) = pending(scrubbing)
    assert entry.inbound.commented is not None
    assert value not in entry.inbound.commented.shown
    assert hits == ["inbox"]


def test_a_message_keeps_how_it_is_answered(inbox: Inbox) -> None:
    how = HowToAnswer(thinking="deep", answers="short", model="made-up")
    accepted(run(inbox.accept(dataclasses.replace(inbound("deep"), how=how))))
    (entry,) = pending(inbox)
    assert entry.inbound.how == how


def test_a_yes_whose_changes_hold_a_secret_is_not_saved() -> None:
    value = "made-up-inbox-secret-2b8d60f1c7a94e35"
    redaction = Redaction((Secret("anthropic", value),), lambda _store, _name: None)
    scrubbing = RedactingInbox(InMemoryInbox(MAX_RECORD_BYTES), redaction)
    yes = dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        changes=(ChangedCall(0, {"to": ["mira@example.com"], "body": value}),),
    )  # fmt: skip
    refused = run(scrubbing.accept(yes))
    assert isinstance(refused, Failure) and value not in repr(refused)
    assert pending(scrubbing) == ()


def test_a_message_never_saved_has_no_session(inbox: Inbox) -> None:
    run(inbox.accept(inbound("8812", channel="telegram")))
    assert run(inbox.session_of("telegram", "8813")) is None
    assert run(inbox.session_of("terminal", "8812")) is None


ANSWERS = {
    "a yes with a presence proof": SavedProof(kind="presence", by="touch_id"),
    "a yes with a code proof": SavedProof(kind="code"),
    "a yes with a signature proof": SavedProof(
        kind="signature", key="key-1", signature="c2lnbmVk", signed_text="Yes to q1."
    ),
}


@pytest.mark.parametrize("proof", ANSWERS.values(), ids=ANSWERS.keys())
def test_a_yes_keeps_its_proof(inbox: Inbox, proof: SavedProof) -> None:
    answer = dataclasses.replace(
        inbound(), kind="approval_answer", approval_id="ask-3", answer="yes",
        proof=proof,
    )  # fmt: skip
    run(inbox.accept(answer))
    assert [e.inbound for e in pending(inbox)] == [answer]


def test_an_unexpected_no_a_skill_and_this_mac_are_kept(inbox: Inbox) -> None:
    no = dataclasses.replace(
        inbound("1"), kind="approval_answer", approval_id="ask-3", answer="no",
        unexpected=True,
    )  # fmt: skip
    message = dataclasses.replace(inbound("2"), skill="notes", on_this_mac=True)
    run(inbox.accept(no))
    run(inbox.accept(message))
    assert [e.inbound for e in pending(inbox)] == [no, message]


def test_a_message_is_pending_as_not_taken_back(inbox: Inbox) -> None:
    run(inbox.accept(inbound()))
    assert [e.taken_back for e in pending(inbox)] == [False]


def test_what_is_pending_is_said_before_any_other_work_goes_on(inbox: Inbox) -> None:
    asking = inbox.pending()
    with pytest.raises(StopIteration) as answered:
        asking.send(None)
    assert answered.value.value == ()
