"""A feed for a test of the link that does not watch, on the log the test uses."""

import asyncio
from collections.abc import Sequence

from lamplighter.app.link import PROOFS, Feed, FeedParts
from lamplighter.core import Wake
from lamplighter.core.link import Outside, ServiceNow
from lamplighter.ports import Event, EventLog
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
            safe=False, waiting=frozenset(), carried=frozenset(), proofs=PROOFS
        )

    parts = FeedParts(
        log=log,
        wake=Wake() if wake is None else wake,
        clock=StillClock(),
        outside=outside,
        service_now=service_now,
    )
    return Feed(parts, place)
