"""A step of the wall clock neither delays the service's timers nor fires them early."""

import asyncio
from pathlib import Path

from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.heartbeat_watch import PING_EVERY_S
from lamplighter.app.service import run_service
from lamplighter.app.ticker import TICK_S
from tests.service_kit import Served, ended, served, stop_politely, until
from tests.test_heartbeat_ping import URL
from tests.test_service_watches import Program, Web, watched

HOUR_S = 3600.0


def test_the_ping_and_the_ticks_keep_to_monotonic_when_the_wall_steps(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: len(web.asked) == 1, "ping at its first tick")
        # An hour back: the next ping still comes five minutes on.
        await made.clock.step_wall(-HOUR_S)
        await made.clock.advance(PING_EVERY_S)
        await until(lambda: len(web.asked) == 2, "ping five minutes on")
        alive_back = last_alive(made.folder)
        # An hour forward: no ping comes before its five minutes.
        await made.clock.step_wall(HOUR_S)
        await made.clock.advance(PING_EVERY_S - TICK_S)
        pinged_early = len(web.asked)
        await made.clock.advance(TICK_S)
        await until(lambda: len(web.asked) == 3, "ping ten minutes on")
        alive_after = last_alive(made.folder)
        stop_politely()
        code = await ended(running)
        assert pinged_early == 2
        # The ticks went on all the while: each wrote the wall time it read.
        assert alive_back is not None and alive_after is not None
        assert (alive_after - alive_back).total_seconds() > HOUR_S
        return code

    web = Web()
    made = watched(served(short_tmp), web, Program())
    assert asyncio.run(scene(made)) == 0
    assert web.asked == [URL, URL, URL]
