"""A yes given hours after its question: the model looks before anything runs."""

import asyncio
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import TurnEnd, Waiting, run_turn
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION
from lamplighter.core.harness_texts import late_yes
from lamplighter.core.late_yes import LATE_AFTER, LateYes, looked_at_first
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    Action,
    ActionClass,
    Event,
    Failure,
    JsonObject,
    ModelEvent,
    ModelRequest,
    NewEvent,
    ToolCallPart,
    side_log_id,
    utc_text,
)
from tests.fake_clock import START
from tests.loop_kit import Loop
from tests.mail_kit import (
    BOTH_SPEC,
    MAIL_SPEC,
    NOTES_READ,
    SEND,
    Mail,
    MailAndNotes,
    listing,
    mail_loop,
    notes_listing,
    sending,
)
from tests.model_by_request import Choose, ModelByRequest
from tests.question_kit import DONE, asks, of_type, results, typed
from tests.run_history import AT, SESSION
from tests.waiting_clock import JumpingClock

HOUR = 60 * 60
NOT_AFTER_ALL = "No, don't send it after all."
LATE_S = LATE_AFTER.total_seconds()
# A question that waits for days, as a chat's does.
SPEC: RunSpec = replace(MAIL_SPEC, approval_ms=72 * HOUR * 1000)


@dataclass
class Morning:
    """A chat that asked to send a mail, and a yes that may come hours later."""

    loop: Loop
    mail: Mail
    spec: RunSpec = SPEC
    said: list[str] = field(default_factory=list[str])

    async def say(self, text: str) -> None:
        self.said.append(text)
        at = utc_text(self.loop.clock.now()) if len(self.said) > 1 else AT
        accepted = await self.loop.inbox.accept(typed(f"m{len(self.said)}", text, at))
        assert not isinstance(accepted, Failure), accepted

    async def asked(self) -> None:
        """Send the message, and let the run ask before its first call."""
        await self.say("Say hello.")
        assert isinstance(await self.turn(), Waiting)

    async def yes_after(self, seconds: float) -> None:
        clock = self.loop.clock
        assert isinstance(clock, JumpingClock)
        clock.seconds += seconds
        await self.say("yes")

    async def read_only(self) -> None:
        """Save a change of the session's mode in its side log, as the app would."""
        payload: JsonObject = {
            "session": SESSION,
            "to": "read_only",
            "was": None,
            "by": "you",
            "client": "made-up client",
        }
        at = utc_text(self.loop.clock.now())
        change = NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)
        saved = await self.loop.log.append(side_log_id(SESSION), [change], 0)
        assert not isinstance(saved, Failure)

    async def turn(self) -> object:
        return await run_turn(SESSION, self.spec, self.loop.deps)

    async def events(self) -> Sequence[Event]:
        return await self.loop.events(SESSION)


class WritesMeanwhile(ModelByRequest):
    """A model during whose reply to one request you write that you don't want it."""

    def __init__(self, choose: Choose, chat: Morning, request_number: int) -> None:
        super().__init__(choose)
        self._chat = chat
        self._request_number = request_number

    async def stream(self, request: ModelRequest) -> AsyncGenerator[ModelEvent]:
        if len(self.requests) + 1 == self._request_number:
            await self._chat.say(NOT_AFTER_ALL)
        async for event in super().stream(request):
            yield event


def morning(*replies: ScriptedReply) -> Morning:
    mail = Mail(refused=None)
    return Morning(mail_loop(mail, *replies), mail)


def another(call_id: str) -> ToolCallPart:
    return ToolCallPart(id=call_id, name=SEND, arguments={"q": "Hello again."})


def test_a_send_runs_on_a_yes_that_is_not_late() -> None:
    chat = morning(asks(sending()))

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S - 60)
        assert isinstance(await chat.turn(), TurnEnd)

    asyncio.run(scenario())
    assert chat.mail.sent == ["Hello."]


def test_a_late_yes_sends_nothing_until_the_model_makes_the_same_call_again() -> None:
    chat = morning(asks(sending()), asks(listing("c2")), asks(sending("c3")))

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert chat.mail.asked == ["mail__list", "mail__send"]
    assert chat.mail.sent == ["Hello."]
    (question,) = of_type(events, "approval_asked")
    first, _, sent = results(events)
    assert first["harness"] == "late_yes"
    assert first["text"] == late_yes(SEND, 6)
    assert sent["is_error"] is False
    # The call that ran is saved with the yes it ran on.
    intents = [e.payload for e in of_type(events, "tool_intent")]
    assert intents[-1]["approval_id"] == question.payload["approval_id"]


@pytest.mark.parametrize(
    "replies",
    [
        (asks(sending()), asks(sending("c2"))),
        # The model had not seen what the look gave when it wrote the call.
        (asks(sending()), asks(listing("look"), sending("c2"))),
        # The second was written before you were asked about the first.
        (asks(sending(), sending("c2")),),
    ],
    ids=["no look", "a look beside it", "a twin of the first call"],
)
def test_a_call_made_with_no_look_before_it_asks_anew(
    replies: tuple[ScriptedReply, ...],
) -> None:
    chat = morning(*replies)

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == []


def test_a_look_at_another_account_is_no_look() -> None:
    mail = MailAndNotes(refused=None)
    looks = asks(notes_listing())
    loop = mail_loop(mail, asks(sending()), looks, asks(sending("c3")))
    waits_days = replace(BOTH_SPEC, approval_ms=SPEC.approval_ms)
    chat = Morning(loop, mail, waits_days)

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert mail.asked == [NOTES_READ] and mail.sent == []


def test_a_look_that_failed_is_no_look() -> None:
    chat = morning(asks(sending()), asks(listing("look")), asks(sending("c2")))

    async def scenario() -> None:
        await chat.asked()
        chat.mail.refused = Failure("unavailable", "none", "Not now.", "test")
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == []


@pytest.mark.parametrize("request_number", [2, 3], ids=["it looks", "it calls again"])
def test_a_message_that_comes_after_a_late_yes_takes_it_back(
    request_number: int,
) -> None:
    replies = iter((asks(sending()), asks(listing("look")), asks(sending("c2")), DONE))
    chat = morning()

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        await chat.turn()
        return await chat.events()

    chat.loop.model = WritesMeanwhile(lambda _: next(replies), chat, request_number)
    events = asyncio.run(scenario())
    assert chat.mail.sent == []
    assert of_type(events, "user_message")[-1].payload["text"] == NOT_AFTER_ALL


def test_a_look_grows_old_as_the_yes_did() -> None:
    now = START
    late = LateYes(SEND, ((8, utc_text(now)),))
    assert late.holds_for(9, now + LATE_AFTER - timedelta(seconds=1))
    assert not late.holds_for(9, now + LATE_AFTER)
    assert not late.holds_for(8, now)


def test_another_call_after_a_late_yes_asks_anew() -> None:
    chat = morning(asks(sending()), asks(listing("look")), asks(another("c2")))

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)
        return await chat.events()

    events = asyncio.run(scenario())
    assert chat.mail.sent == []
    assert len(of_type(events, "approval_asked")) == 2


def test_a_late_yes_lets_the_call_run_once() -> None:
    chat = morning(
        asks(sending()), asks(listing("look")), asks(sending("c2")), asks(sending("c3"))
    )

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)
        return await chat.events()

    events = asyncio.run(scenario())
    assert chat.mail.sent == ["Hello."]
    assert len(of_type(events, "approval_asked")) == 2


@pytest.mark.parametrize(
    ("second", "sent"), [("no", []), ("yes", ["Hello."])], ids=["no", "yes"]
)
def test_an_answer_to_the_same_question_put_again_ends_the_late_yes(
    second: str, sent: list[str]
) -> None:
    # It calls again with no look, so you are asked anew. A later call that
    # does look must not run on the yes to the first question.
    chat = morning(
        asks(sending()),
        asks(sending("c2")),
        asks(listing("look")),
        asks(sending("c3")),
    )

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)
        await chat.say(second)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == sent


def test_two_of_the_same_call_in_one_reply_run_once_on_a_late_yes() -> None:
    chat = morning(
        asks(sending()), asks(listing("look")), asks(sending("c2"), sending("c3"))
    )

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == ["Hello."]


def test_a_late_yes_ends_with_its_run() -> None:
    # You said yes in a run that then chose not to send. A later message
    # starts a new run, and its send is a new question.
    chat = morning(asks(sending()), asks(listing("look")), DONE, asks(sending("c2")))

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), TurnEnd)
        await chat.say("Say hello after all.")
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == []


def test_a_mode_made_read_only_since_a_late_yes_refuses_the_call() -> None:
    chat = morning(asks(sending()), asks(listing("look")), asks(sending("c2")))

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        await chat.read_only()
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert chat.mail.sent == []
    assert results(events)[-1]["harness"] == "denied"


def test_a_rehearsal_never_acts_on_a_late_yes() -> None:
    # A run started again from one of its steps, as a rehearsal, holds the
    # events before that step, and a late yes may be among them.
    chat = morning(asks(sending()), asks(listing("look")), asks(sending("c2")))

    async def scenario() -> Sequence[Event]:
        await chat.asked()
        await chat.yes_after(LATE_S)
        chat.spec = replace(SPEC, kind="shadow", reads_off_mac=True)
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert chat.mail.sent == []
    assert results(events)[-1]["harness"] == "shadow_skipped"


def test_a_call_refused_after_the_look_uses_the_yes_up() -> None:
    # The account was gone when the call was made again. Once it is back,
    # the send is a new question.
    chat = morning(
        asks(sending()), asks(listing("look")), asks(sending("c2")), asks(sending("c3"))
    )
    chat.mail.no_plans = [Failure("unavailable", "none", "Not now.", "test")]

    async def scenario() -> None:
        await chat.asked()
        await chat.yes_after(LATE_S)
        assert isinstance(await chat.turn(), Waiting)

    asyncio.run(scenario())
    assert chat.mail.sent == []


@pytest.mark.parametrize(
    ("action_class", "seen_by_others", "first"),
    [
        ("external_message", True, True),
        ("irreversible", False, True),
        ("write", True, True),
        # Your own files are compared with what the question showed when the
        # call is planned, and put back if you want them back.
        ("write", False, False),
    ],
)
def test_only_a_change_others_see_or_that_stays_is_looked_at_first(
    action_class: ActionClass, seen_by_others: bool, first: bool
) -> None:
    asked = START
    action = Action(
        session_id=SESSION,
        reply_seq=1,
        call_index=0,
        attempt=0,
        tool="send",
        args={},
        action_class=action_class,
        target="made-up",
        effect_key="k" * 64,
        action_hash="h" * 64,
        outward=True,
        seen_by_others=seen_by_others,
    )
    late = asked + LATE_AFTER
    assert looked_at_first(action, utc_text(asked), late) is first
    assert not looked_at_first(action, utc_text(asked), late - timedelta(seconds=1))
