"""The worker parks a run that waits for a sign-in, and has it look for one."""

import asyncio

from lamplighter.core.event_types import SIGN_IN_AWAITED, TOOL_RESULT
from lamplighter.core.sign_in_wait import SignInState
from tests.mail_kit import MAIL_SPEC, Mail, listing, mail_loop
from tests.question_kit import asks, of_type
from tests.test_service_worker import AT_1, AT_2, Service, chat


class Signing:
    """A service with one chat that waits, and what the test says of its sign-in."""

    def __init__(self) -> None:
        self.mail = Mail()
        self.state: SignInState = "needed"
        self.looks = 0
        loop = mail_loop(self.mail, asks(listing()), asks(listing("c2")))
        loop.sign_in_state = self._state
        self.made = Service(loop, spec=MAIL_SPEC)

    async def _state(self, server: str, since: str) -> SignInState:
        del server, since
        self.looks += 1
        return self.state

    async def until_it_waits(self) -> None:
        await self.made.say(chat("n1", "sess-a", "telegram", AT_1))
        await self.made.work_until(lambda: bool(self.made.ready.parked))

    def sign_in(self) -> None:
        self.state, self.mail.refused = "made", None

    def is_done(self) -> bool:
        return bool(self.made.phone.sent)


def test_a_waiting_run_is_parked_and_looks_once_a_minute() -> None:
    signing = Signing()

    async def scenario() -> int:
        await signing.until_it_waits()
        before = signing.looks
        await signing.made.work_until(lambda: False, most_s=200)
        return signing.looks - before

    # A look on each full minute, not on each of the worker's own.
    assert asyncio.run(scenario()) in (2, 3)
    assert "sess-a" in signing.made.ready.parked
    assert signing.made.questions.of("sess-a") is None


def test_a_sign_in_made_where_nothing_tells_the_service_is_found() -> None:
    signing = Signing()

    async def scenario() -> None:
        await signing.until_it_waits()
        signing.sign_in()
        await signing.made.work_until(signing.is_done, most_s=90)

    asyncio.run(scenario())
    assert signing.is_done()
    assert signing.mail.asked == ["mail__list", "mail__list"]


def test_a_sign_in_the_service_is_told_of_wakes_the_run_at_once() -> None:
    signing = Signing()

    async def scenario() -> None:
        await signing.until_it_waits()
        signing.sign_in()
        signing.made.worker.look_at_sign_ins()
        await signing.made.work_until(signing.is_done, most_s=5)

    asyncio.run(scenario())
    assert signing.is_done()


def test_a_message_to_a_waiting_chat_wakes_it() -> None:
    signing = Signing()

    async def scenario() -> None:
        await signing.until_it_waits()
        signing.mail.refused = None
        await signing.made.say(chat("n2", "sess-a", "telegram", AT_2))
        await signing.made.work_until(signing.is_done, most_s=30)

    asyncio.run(scenario())
    events = asyncio.run(signing.made.loop.events("sess-a"))
    assert len(of_type(events, SIGN_IN_AWAITED)) == 1
    assert len(of_type(events, TOOL_RESULT)) == 2
