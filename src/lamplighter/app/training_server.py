"""Serves one base, with an adapter or alone, on a port for a piece of work.

The survey times each base alone on the training port, and the test
serves each fit there the same way. Only commands that hold the screen's
lock use that port, so it is theirs. A bench run serves each side's
screen on that side's own port.
"""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.screen_server import (
    STOP_SECONDS,
    Listener,
    ServerLine,
    ServerParts,
    start_server,
    stop_server,
)
from lamplighter.core import TRAINING_PORT, screen_prompt
from lamplighter.ports import Clock, Failure, Screen

# Windows scored at once, as the pass mark's time a window is measured.
AT_ONCE = 4
# The window the first score is asked for, once the server is started.
_FIRST_WINDOW = "A made-up line, to see that the server answers."


@dataclass(frozen=True, slots=True)
class Served:
    """A screen to serve: its base, its adapter or None, and the id of " yes"."""

    weights_sha256: str
    adapter_sha256: str | None
    yes_token_id: int


# Gives a screen that sends to one port alone, at a concurrency, while it is
# entered.
type ScreenOn = Callable[[Served, int, int], AbstractAsyncContextManager[Screen]]


@dataclass(frozen=True, slots=True)
class ServerStart:
    """How a screen server is started for a piece of work, and scored on.

    `script` is the start script, `server_dir` the folder of the server's
    program, and `log` the file the server's output is added to.
    """

    script: Path
    server_dir: str
    log: Path
    listener: Listener
    screen_on: ScreenOn


async def on_training_port[T](
    served: Served,
    server: ServerStart,
    clock: Clock,
    work: Callable[[Screen], Awaitable[T]],
) -> T | Failure:
    """Do the work with a screen on a server started for it, stopped however it ends.

    A server that cannot start is a Failure, and the work is not done.
    """
    return await on_port(TRAINING_PORT, AT_ONCE, served, server, clock, work)


async def on_port[T](
    port: int,
    concurrency: int,
    served: Served,
    server: ServerStart,
    clock: Clock,
    work: Callable[[Screen], Awaitable[T]],
) -> T | Failure:
    """Do the work as `on_training_port` does, on any port and concurrency."""
    async with server.screen_on(served, port, concurrency) as screen:
        line = ServerLine(
            port, served.weights_sha256, served.adapter_sha256, concurrency
        )
        child = await start_server(line, _server_parts(server, screen, clock))
        if isinstance(child, Failure):
            return child
        try:
            return await work(screen)
        finally:
            stop_server(child, STOP_SECONDS)


def _server_parts(server: ServerStart, screen: Screen, clock: Clock) -> ServerParts:
    one = (screen_prompt(_FIRST_WINDOW),)

    async def first_score(seconds: float) -> Failure | None:
        answers = await screen.score(one, int(seconds * 1000))
        if isinstance(answers, Failure):
            return answers
        return answers[0] if isinstance(answers[0], Failure) else None

    return ServerParts(
        script=server.script,
        server_dir=server.server_dir,
        log=server.log,
        listener=server.listener,
        first_score=first_score,
        clock=clock,
    )
