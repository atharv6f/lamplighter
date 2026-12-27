"""The driver: carries one session on, and sends its replies, until input ends."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from lamplighter.core.approval_step import Waiting
from lamplighter.core.delivery import deliver_due
from lamplighter.core.hold_step import STILL_HELD, Holding, held_text
from lamplighter.core.model_wait import AwaitingModel
from lamplighter.core.question import stays_open_text
from lamplighter.core.right_of_way import GaveWay
from lamplighter.core.run_configs import TurnParts
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_turn import run_turn
from lamplighter.core.sign_in_wait import AwaitingSignIn
from lamplighter.core.turned import PAUSED, Paused, Turned
from lamplighter.ports import Channel, Clock, Event, Failure

# The longest one wait for an answer lasts before the clock is read again:
# a Mac that sleeps does not count its sleep on the clock a timer uses.
WAIT_STEP_S = 60.0


class Wake:
    """The driver's wake flag, and whether the input has ended."""

    def __init__(self) -> None:
        """Start with the flag down and the input open."""
        self._flag = asyncio.Event()
        self._ended = False

    def wake(self) -> None:
        """Raise the flag: something was saved for the driver to look at."""
        self._flag.set()

    def end_input(self) -> None:
        """Note that no more input will come, and raise the flag."""
        self._ended = True
        self._flag.set()

    def clear(self) -> None:
        """Take the flag down, before the driver looks at what is saved."""
        self._flag.clear()

    @property
    def raised(self) -> bool:
        """Whether the flag is up."""
        return self._flag.is_set()

    @property
    def input_ended(self) -> bool:
        """Whether the input has ended."""
        return self._ended

    async def wait(self) -> None:
        """Return once the flag is up."""
        await self._flag.wait()

    async def wait_at_most(self, seconds: float, clock: Clock) -> None:
        """Return once the flag is up, or once `seconds` have passed on `clock`."""
        flag = asyncio.ensure_future(self._flag.wait())
        timer = asyncio.ensure_future(clock.sleep(seconds))
        try:
            await asyncio.wait((flag, timer), return_when=asyncio.FIRST_COMPLETED)
        finally:
            flag.cancel()
            timer.cancel()


async def drive(
    session_id: str,
    deps: Deps,
    turn_parts: Callable[[Sequence[Event]], Awaitable[TurnParts | Failure]],
    channel: Channel,
    wake: Wake,
    show_prompt: Callable[[], None],
    show_line: Callable[[str], None],
) -> Failure | None:
    """Carry the session on and send its replies, until it is idle and input ended.

    Each trip round clears the flag, sends what is due, and calls
    `run_turn`. A run that ended sends the driver round again, so its reply
    goes out at the start of the next trip. When `run_turn` finds nothing
    to do, the prompt is shown and the driver waits for the flag. The flag
    is cleared before `run_turn` and not after, so a message saved during
    its last pass sends the driver round once more. The first trip sends
    any reply a kill left unsent before it carries on a run that was cut
    off. A `Failure` ends it.

    When the run waits for your answer, the question is shown once in this
    call, again if it was sent before a restart, and the driver waits for
    the flag or for the question to close. When input ends, the question
    stays open, and `show_line` says until when. When the run holds a call
    because you keep all work on this Mac, the hold is shown once, and the
    driver goes round at least once a minute, so it carries on once you
    switch the hold off.

    Each trip asks `turn_parts` for the spec and parts of its turn, given
    the session's log as it is then, even a trip that finds nothing to do,
    so a run that starts takes the config in use then and an open run keeps
    its own. A failure it gives ends the drive. `deps` gives the stores and
    the clock, which every config shares.
    """
    screen = _Screen(channel, show_prompt, show_line)
    while True:
        wake.clear()
        delivered = await deliver_due(session_id, deps.outbox, channel)
        if isinstance(delivered, Failure):
            return delivered
        screen.shown.update(delivered)
        turned = await _turn(session_id, deps, turn_parts)
        if isinstance(turned, Failure):
            return turned
        if isinstance(turned, PAUSED):
            waited = await _wait_out(turned, deps, wake, screen)
            if waited is not None:
                return None if waited == "input_ended" else waited
            continue
        if turned is not None or wake.raised:
            continue
        if wake.input_ended:
            return None
        show_prompt()
        await wake.wait()


async def _turn(
    session_id: str,
    deps: Deps,
    turn_parts: Callable[[Sequence[Event]], Awaitable[TurnParts | Failure]],
) -> Turned:
    events = await deps.log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    parts = await turn_parts(events)
    if isinstance(parts, Failure):
        return parts
    return await run_turn(session_id, parts.spec, parts.deps)


@dataclass
class _Screen:
    # What one call of `drive` has shown: the out ids it delivered or sent
    # again, and the questions it has shown the prompt for.
    channel: Channel
    show_prompt: Callable[[], None]
    show_line: Callable[[str], None]
    shown: set[str] = field(default_factory=set[str])
    prompted: set[str] = field(default_factory=set[str])
    holds: set[tuple[str, str]] = field(default_factory=set[tuple[str, str]])


async def _wait_out(
    turned: Paused, deps: Deps, wake: Wake, screen: _Screen
) -> Failure | Literal["input_ended"] | None:
    # Shows what the run waits for, then waits one step at most. None sends
    # the driver round again.
    match turned:
        case Waiting():
            return await _wait_for_answer(turned, deps, wake, screen)
        case Holding():
            return await _wait_while_held(turned, deps, wake, screen)
        case AwaitingModel():
            raise ValueError("only the service, which downloads models, waits for one")
        case AwaitingSignIn():
            raise ValueError("only the service, which you sign in beside, waits for it")
        case GaveWay():
            raise ValueError("only the service has other work to give way to")


async def _wait_for_answer(
    turned: Waiting, deps: Deps, wake: Wake, screen: _Screen
) -> Failure | Literal["input_ended"] | None:
    question = turned.question
    delivered = await deliver_due(question.session_id, deps.outbox, screen.channel)
    if isinstance(delivered, Failure):
        return delivered
    screen.shown.update(delivered)
    if question.out_id not in screen.shown:
        # Sent before a restart: shown again, straight to the channel, since
        # the outbox keeps one row for each message.
        again = dataclasses.replace(question, maybe_duplicate=True)
        sent = await screen.channel.send(again)
        if isinstance(sent, Failure):
            return sent
        screen.shown.add(question.out_id)
    if wake.raised:
        return None
    if wake.input_ended:
        screen.show_line(stays_open_text(turned.until))
        return "input_ended"
    if question.out_id not in screen.prompted:
        screen.show_prompt()
        screen.prompted.add(question.out_id)
    await wake.wait_at_most(_step_s(turned.until, deps.clock), deps.clock)
    return None


async def _wait_while_held(
    turned: Holding, deps: Deps, wake: Wake, screen: _Screen
) -> Literal["input_ended"] | None:
    # Shows the hold once, then waits one step at most, since the hold is
    # switched off elsewhere and read again at each pass.
    held = (turned.session_id, turned.since)
    if held not in screen.holds:
        screen.show_line(held_text(turned))
        screen.holds.add(held)
        screen.show_prompt()
    if wake.raised:
        return None
    if wake.input_ended:
        screen.show_line(STILL_HELD)
        return "input_ended"
    await wake.wait_at_most(WAIT_STEP_S, deps.clock)
    return None


def _step_s(until: str, clock: Clock) -> float:
    # A step of 0 once the question has closed: the next pass expires it.
    left = (datetime.fromisoformat(until) - clock.now()).total_seconds()
    return max(0.0, min(WAIT_STEP_S, left))
