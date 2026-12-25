"""A run whose call needs a new sign-in waits for it, then makes the call again."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import AwaitingSignIn, Turned, TurnEnd, Waiting, run_turn
from lamplighter.core.harness_texts import signed_in_again
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.sign_in_wait import SignInState
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    TextPart,
    ToolCallPart,
    ToolResultPart,
    inbound_event_id,
)
from tests.loop_kit import Loop
from tests.mail_kit import (
    BOTH_SPEC,
    MAIL_SPEC,
    Mail,
    MailAndNotes,
    listing,
    mail_loop,
    notes_listing,
    sending,
)
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, results, typed
from tests.run_history import AT, SESSION, changed

BEFORE = "2026-11-26T07:00:00.000Z"
LATER = "2026-11-26T09:00:00.000Z"
YES_AT = "2026-11-26T07:36:00.000Z"


@dataclass
class Waits:
    """One chat on the mail account, with what the test says of its sign-in."""

    loop: Loop
    mail: Mail
    state: SignInState = "needed"
    looked: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    spec: RunSpec = MAIL_SPEC
    # What is said of one account where it is not `state`.
    states: dict[str, SignInState] = field(default_factory=dict[str, SignInState])

    def __post_init__(self) -> None:
        self.loop.sign_in_state = self._state

    async def _state(self, server: str, since: str) -> SignInState:
        self.looked.append((server, since))
        return self.states.get(server, self.state)

    async def say(self, message: Inbound) -> None:
        accepted = await self.loop.inbox.accept(message)
        assert not isinstance(accepted, Failure), accepted

    async def turn(self) -> Turned:
        return await run_turn(SESSION, self.spec, self.loop.deps)

    def sign_in(self) -> None:
        self.state, self.mail.refused = "made", None

    async def events(self) -> Sequence[Event]:
        return await self.loop.events(SESSION)

    @property
    def requests(self) -> int:
        assert isinstance(self.loop.model, ModelByRequest)
        return len(self.loop.model.requests)


def waits(*replies: ScriptedReply, spec: RunSpec = MAIL_SPEC) -> Waits:
    mail = Mail()
    return Waits(mail_loop(mail, *replies), mail, spec=spec)


def test_the_run_waits_before_its_next_model_call_and_saves_the_wait_once() -> None:
    chat = waits(asks(listing()))

    async def scenario() -> None:
        await chat.say(typed("m1", "What came today?", AT))
        turned = [await chat.turn() for _ in range(3)]
        events = await chat.events()
        (refused,) = of_type(events, "tool_result")
        waits_for = (("mail", refused.at),)
        assert turned == 3 * [
            AwaitingSignIn(SESSION, waits_for, None, MAIL_SPEC.portable_config_id)
        ]
        (saved,) = of_type(events, "sign_in_awaited")
        assert saved.payload == {"servers": ["mail"]}
        # Each pass asks of a sign-in made since the refusal, and of no other.
        assert set(chat.looked) == {("mail", refused.at)}

    asyncio.run(scenario())
    assert chat.requests == 1
    assert chat.mail.asked == ["mail__list"]


def test_after_the_sign_in_the_model_is_told_and_its_read_runs() -> None:
    chat = waits(asks(listing()), asks(listing("c2")))

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), AwaitingSignIn)
        chat.sign_in()
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert len(of_type(events, "signed_in_again")) == 1
    refused, read = results(events)
    assert refused["is_error"] is True
    assert "One made-up mail." in str(read["text"])
    assert isinstance(chat.loop.model, ModelByRequest)
    told = chat.loop.model.requests[1].messages[-1].parts
    assert [type(part) for part in told] == [ToolResultPart, TextPart]
    assert told[1] == TextPart(signed_in_again(("mail",)))


def test_a_send_that_was_said_yes_to_asks_again_after_the_sign_in() -> None:
    # Your yes was for the call that was refused. The one after it is new.
    chat = waits(asks(sending()), asks(sending("c2")))

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "Say hello.", AT))
        assert isinstance(await chat.turn(), Waiting)
        await chat.say(typed("m2", "yes", YES_AT))
        assert isinstance(await chat.turn(), AwaitingSignIn)
        chat.sign_in()
        assert isinstance(await chat.turn(), Waiting)
        return await chat.events()

    events = asyncio.run(scenario())
    assert len(of_type(events, "approval_asked")) == 2
    assert chat.mail.sent == []


def test_a_message_sets_the_wait_aside_and_the_model_answers_it() -> None:
    chat = waits(asks(listing()))

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), AwaitingSignIn)
        await chat.say(typed("m2", "Never mind the mail.", LATER))
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert of_type(events, "signed_in_again") == []
    ids = [event.event_id for event in of_type(events, "user_message")]
    assert ids[1] == inbound_event_id("terminal", "m2")
    assert chat.mail.asked == ["mail__list"]


def test_a_job_waits_until_its_time_to_catch_up_ends_and_then_goes_on() -> None:
    chat = waits(asks(listing()), spec=replace(MAIL_SPEC, hold_lapses_at=LATER))

    async def scenario() -> None:
        await chat.say(typed("m1", "What came today?", AT))
        waiting = await chat.turn()
        assert isinstance(waiting, AwaitingSignIn) and waiting.until == LATER
        chat.spec = replace(MAIL_SPEC, hold_lapses_at=BEFORE)
        assert isinstance(await chat.turn(), TurnEnd)

    asyncio.run(scenario())
    assert chat.requests == 2


def test_an_account_you_removed_is_not_waited_for() -> None:
    chat = waits(asks(listing()))
    chat.state = "gone"

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert of_type(events, "sign_in_awaited", "signed_in_again") == []


def test_a_rehearsal_never_waits() -> None:
    # One you asked for reads your accounts, so its call can be refused.
    rehearsal = replace(MAIL_SPEC, kind="shadow", reads_off_mac=True)
    chat = waits(asks(listing()), spec=rehearsal)

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), TurnEnd)
        return await chat.events()

    events = asyncio.run(scenario())
    assert [each["sign_in_to"] for each in results(events)] == ["mail"]
    assert of_type(events, "sign_in_awaited") == []


@pytest.mark.parametrize("calls", [(listing(), listing("c2"))], ids=["two reads"])
def test_reads_refused_together_wait_once_for_their_one_account(
    calls: tuple[ToolCallPart, ...],
) -> None:
    chat = waits(asks(*calls))

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        waiting = await chat.turn()
        assert isinstance(waiting, AwaitingSignIn)
        assert waiting.servers == ("mail",)
        return await chat.events()

    events = asyncio.run(scenario())
    assert [each["sign_in_to"] for each in results(events)] == ["mail", "mail"]
    assert len(of_type(events, "sign_in_awaited")) == 1


def test_a_run_that_needs_two_waits_on_for_the_other_after_one_sign_in() -> None:
    mail = MailAndNotes()
    chat = Waits(
        mail_loop(mail, asks(listing(), notes_listing())), mail, spec=BOTH_SPEC
    )

    async def scenario() -> Sequence[Event]:
        await chat.say(typed("m1", "What came today?", AT))
        waiting = await chat.turn()
        assert isinstance(waiting, AwaitingSignIn)
        assert waiting.servers == ("mail", "notes")
        chat.states["mail"] = "made"
        for _ in range(2):
            waiting = await chat.turn()
            assert isinstance(waiting, AwaitingSignIn)
            assert waiting.servers == ("notes",)
        return await chat.events()

    events = asyncio.run(scenario())
    saved = [each.payload["servers"] for each in of_type(events, "sign_in_awaited")]
    assert saved == [["mail", "notes"], ["notes"]]


def test_a_stop_ends_a_run_that_waits() -> None:
    chat = waits(asks(listing()))
    stop = replace(typed("m2", "stop", LATER), kind="command", command="stop")

    async def scenario() -> Turned:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), AwaitingSignIn)
        await chat.say(stop)
        return await chat.turn()

    ended = asyncio.run(scenario())
    assert isinstance(ended, TurnEnd) and ended.reason == "cancelled"
    assert chat.requests == 1


def test_a_message_you_change_ends_the_wait_and_its_run_reads_nothing_of_it() -> None:
    chat = waits(asks(listing()), DONE)

    async def scenario() -> None:
        await chat.say(typed("m1", "What came today?", AT))
        assert isinstance(await chat.turn(), AwaitingSignIn)
        await chat.say(changed("m2", "What is a made-up word?", of="m1"))
        stopped = await chat.turn()
        assert isinstance(stopped, TurnEnd) and stopped.reason == "cancelled"
        answered = await chat.turn()
        assert isinstance(answered, TurnEnd) and answered.reason == "done"
        assert isinstance(chat.loop.model, ModelByRequest)
        assert len(chat.loop.model.requests[-1].messages) == 1
        # A sign-in made later finds no run that waits for it.
        chat.sign_in()
        assert await chat.turn() is None
        assert of_type(await chat.events(), "signed_in_again") == []

    asyncio.run(scenario())
