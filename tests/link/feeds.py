"""A feed for a test of the link that does not watch, on the log the test uses."""

import asyncio
from collections.abc import Sequence

from lamplighter.app.link import Feed, FeedParts
from lamplighter.core import PROOFS_WITHOUT_A_KEY, Wake
from lamplighter.core.link import Outside, ServiceNow
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    USER_MESSAGE,
    Event,
    EventLog,
    NewEvent,
    inbound_event_id,
)
from tests.fake_clock import FakeClock


class StillClock(FakeClock):
    """A clock whose sleeps never end, so a feed on it moves only when told."""

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        await asyncio.get_running_loop().create_future()


def quiet_feed(log: EventLog, place: int = 0, wake: Wake | None = None) -> Feed:
    """Give a feed on `log` from `place`, with every session idle and on its own.

    Its clock never moves, so a test that runs the link's tasks is not
    held up by the feed's look at the log each second: only `wake` moves it.
    """

    async def outside(session_id: str, own: Sequence[Event]) -> Outside:
        return Outside()

    async def service_now() -> ServiceNow:
        return ServiceNow(
            safe=False,
            waiting=frozenset(),
            carried=frozenset(),
            proofs=PROOFS_WITHOUT_A_KEY,
        )

    parts = FeedParts(
        log=log,
        wake=Wake() if wake is None else wake,
        clock=StillClock(),
        outside=outside,
        service_now=service_now,
        folded=lambda: None,
    )
    return Feed(parts, place)


async def save_made(log: EventLog, *events: Event) -> None:
    """Save made-up events as a writer would, each at its own seq.

    The log gives each its `pos`, in the order saved. Only a user message
    and an approval answer carry their own id, made from the session and
    seq, as from the inbound row each came from.
    """
    for event in events:
        own_id = (
            inbound_event_id("telegram", f"{event.session_id}-{event.seq}")
            if event.type in (USER_MESSAGE, APPROVAL_ANSWERED)
            else None
        )
        new = NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            step=event.step,
            event_id=own_id,
            duration_ms=event.duration_ms,
        )
        saved = await log.append(event.session_id, [new], event.seq - 1)
        assert saved == event.seq, saved
