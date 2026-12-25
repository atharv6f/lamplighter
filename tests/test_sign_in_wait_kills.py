"""A run that waits for a sign-in, with a kill at every port call on its way.

The first pass ends waiting. You sign in, and the next one ends the run. Each
kill stops one of them, and a pass that starts afresh then does the rest.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from lamplighter.adapters import ScriptedReply
from lamplighter.core import AwaitingSignIn, Turned, run_turn
from lamplighter.core.sign_in_wait import SignInState
from lamplighter.ports import Event, Failure, ModelRequest
from tests.kill_kit import Killed, Point, points
from tests.loop_kit import in_memory
from tests.mail_kit import MAIL_SPEC, Mail, listing
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.port_counter import (
    CountedInbox,
    CountedLog,
    CountedModel,
    CountedTools,
    Counter,
)
from tests.question_kit import DONE, asks, of_type, results, typed
from tests.run_history import AT, SESSION
from tests.waiting_clock import JumpingClock


def lists_until_it_can(request: ModelRequest) -> ScriptedReply:
    """List the mail until that works, then say it is done."""
    if "One made-up mail." in str(request.messages):
        return DONE
    return asks(listing(f"c{assistant_turns(request)}"))


@dataclass
class KilledChat:
    """One chat on the mail account, killed once at `kill`, or never."""

    kill: Point | None = None
    counter: Counter = field(default_factory=Counter)
    state: SignInState = "needed"

    def __post_init__(self) -> None:
        self.mail = Mail()
        clock = JumpingClock()
        loop = in_memory(ModelByRequest(lists_until_it_can), clock, self.mail)
        self.log = loop.log
        self.counter.hook = self._hook
        self.inbox = loop.inbox
        self.deps = replace(
            loop.deps,
            log=CountedLog(loop.log, self.counter),
            inbox=CountedInbox(loop.inbox, self.counter),
            models={
                name: CountedModel(model, self.counter)
                for name, model in loop.deps.models.items()
            },
            tools=CountedTools(self.mail, self.counter),
            sign_in_state=self._state,
        )

    async def _hook(self, number: int, when: str, name: str) -> None:
        del name
        if (number, when) == self.kill:
            raise Killed

    async def _state(self, server: str, since: str) -> SignInState:
        del server, since
        return self.state

    async def _rests(self) -> Turned:
        try:
            return await run_turn(SESSION, MAIL_SPEC, self.deps)
        except Killed:
            return await run_turn(SESSION, MAIL_SPEC, self.deps)

    async def _chat(self) -> tuple[Turned, Sequence[Event]]:
        accepted = await self.inbox.accept(typed("m1", "What came today?", AT))
        assert not isinstance(accepted, Failure)
        waits = await self._rests()
        self.state, self.mail.refused = "made", None
        await self._rests()
        events = await self.log.read(SESSION, 0)
        assert not isinstance(events, Failure)
        return waits, events

    def wrong(self) -> list[str]:
        """Play the chat, and say what a person would find wrong with it."""
        waits, events = asyncio.run(self._chat())
        wrong: list[str] = []
        if not isinstance(waits, AwaitingSignIn):
            wrong.append(f"it did not wait: {waits}")
        ends = [event.payload["reason"] for event in of_type(events, "run_end")]
        if ends != ["done"]:
            wrong.append(f"it did not go on: {ends}")
        wrong += [
            f"{len(of_type(events, kind))} of {kind}"
            for kind in ("sign_in_awaited", "signed_in_again")
            if len(of_type(events, kind)) != 1
        ]
        if results(events)[-1]["is_error"] is not False:
            wrong.append("its last look failed")
        return wrong


def test_a_kill_at_any_port_call_leaves_a_run_that_waits_once_and_goes_on() -> None:
    whole = KilledChat()
    assert whole.wrong() == []
    assert whole.counter.calls > 20
    wrong = [
        f"{point}: {each}"
        for point in points(whole.counter.calls)
        for each in KilledChat(point).wrong()
    ]
    assert wrong == []
