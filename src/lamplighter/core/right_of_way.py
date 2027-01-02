"""Lets a chat go first, and holds all other work while you have it paused."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.interruptible import StopSignal
from lamplighter.ports import Failure

type Until = Literal["the_chat_is_done", "you_resume", "your_answer_is_taken"]


@dataclass(frozen=True, slots=True)
class GaveWay:
    """The run ended its turn between two steps, with everything of it saved.

    `session_id` is the run's own, which is a sub-run's when it was the
    sub-run that had to wait. `until` says what it waits for: a chat's turn to
    be over, your Resume, or the turn of the chat whose question you answered.
    """

    session_id: str
    until: Until


class RightOfWay:
    """What work besides the chats must hold now: calls of a model here, or all of it.

    The server that runs them takes one request at a time, so a job's answer
    would hold a chat's up for as long as it takes. Callers can rely on this:

    - A chat's turn has the models from its first call of one until
      `give_back`, which its worker calls when the turn is over. `freed` is
      called then, so the work that waited can go on at once.
    - While `paused()` is True you have all other work paused. The caller
      calls `look_at_pause` each time that changes.
    - While either holds, `called` cuts short a call of a model on this Mac
      that other work has going, as a stop would.
    """

    __slots__ = ("_called", "_freed", "_taken", "called", "paused")

    def __init__(self, freed: Callable[[], None], paused: Callable[[], bool]) -> None:
        """Start with the models free."""
        self._freed = freed
        self.paused = paused
        self._taken = False
        self._called = asyncio.Event()
        self.called = StopSignal(known=self._called.is_set, wait=self._called.wait)
        self._look()

    def take(self) -> None:
        """Note that a chat's turn uses the models now."""
        self._taken = True
        self._look()

    def give_back(self) -> None:
        """Note that the chat's turn is over, so other work may go on."""
        if self._taken:
            self._taken = False
            self._look()
            self._freed()

    def look_at_pause(self) -> None:
        """Take up that you paused all other work, or let it go on."""
        self._look()
        self._freed()

    def _look(self) -> None:
        if self._taken or self.paused():
            self._called.set()
        else:
            self._called.clear()

    def is_taken(self) -> bool:
        """Say whether a chat's turn has the models."""
        return self._taken


@dataclass(frozen=True, slots=True)
class GoesFirst:
    """What a chat's run is given: its first call of a model here takes them all.

    `answered` says you have answered another chat's question since this turn
    began, whose call then waits only for this run's step to end.
    """

    way: RightOfWay
    answered: Callable[[], Awaitable[bool | Failure]]


@dataclass(frozen=True, slots=True)
class GivesWay:
    """What a coding or background run is given: it waits for a chat, or for you."""

    way: RightOfWay


# A run with no one to share the models with is given neither.
type Way = GoesFirst | GivesWay | None


def may_call_here(way: Way) -> bool:
    """Say whether a run may call a model on this Mac now.

    A run that goes first takes them all here, before its own call goes out.
    """
    if isinstance(way, GoesFirst):
        way.way.take()
    return not isinstance(way, GivesWay) or not way.way.is_taken()


async def another_was_answered(way: Way) -> bool | Failure:
    """Say whether a chat's run must let another chat, which you answered, go on."""
    return isinstance(way, GoesFirst) and await way.answered()


def is_paused(way: Way) -> bool:
    """Say whether you have the run's work paused, which a chat's never is."""
    return isinstance(way, GivesWay) and way.way.paused()


def call_signal(stop: StopSignal, way: Way, here: bool) -> StopSignal:
    """Give what cuts a model call short: a stop, a chat that needs it, or a pause.

    Only a call of a model on this Mac, `here`, is in a chat's way. One of a
    hosted model is let finish when you pause, since it is paid for.
    """
    if not here or not isinstance(way, GivesWay):
        return stop
    called = way.way.called

    async def either() -> None:
        waits = [asyncio.ensure_future(each.wait()) for each in (stop, called)]
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for wait in waits:
                wait.cancel()

    return StopSignal(known=lambda: stop.known() or called.known(), wait=either)
