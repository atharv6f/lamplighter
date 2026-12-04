"""Serves a bench side's screen on that side's port while its run set runs."""

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

from lamplighter.app.server_check import check_server
from lamplighter.app.single_instance import lock_store
from lamplighter.app.training_server import Served, ServerStart, on_port
from lamplighter.core import ScreenSettings
from lamplighter.ports import Clock, Failure


async def serve_side(
    home: Path,
    server: ServerStart,
    clock: Clock,
    port: int,
    screen: ScreenSettings,
    run: Callable[[], Awaitable[int]],
) -> int | Failure:
    """Run the run set while the screen is served on `port`, and stop it after.

    Gives the run's exit code. A port another bench run is serving on, or
    a server that cannot start, is a Failure, and the run set is not run.
    """
    # A start stops any screen server on its port, so without this a second
    # bench run would stop the first one's server, and the first one's
    # trials would go unscreened.
    # The screen's folder is private, and is made so here when a bench run
    # is the first to use it.
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    held = lock_store(home / "bench" / str(port))
    if held is None:
        return Failure(
            "unavailable",
            "none",
            f"Another bench run serves a screen on port {port}.",
            "bench screen",
        )
    try:
        served = Served(
            screen.weights_sha256, screen.adapter_sha256, screen.yes_token_id
        )
        return await on_port(
            port, screen.concurrency, served, server, clock, lambda _: run()
        )
    finally:
        os.close(held)


def screen_fault(home: Path, port: int, screen: ScreenSettings) -> str | None:
    """Give why the screen could not be served to a side's trials, or None.

    The start script runs every server from the `env` folder of `home`,
    and a trial finds its server only when it runs from the screen's
    `server_dir`, so the two must be one folder. The rest is what the
    start script checks: the base and adapter whole, the adapter the
    base's own, and not stale.
    """
    env = home / "env"
    if Path(os.path.expanduser(screen.server_dir)) != env:
        return (
            f"The screen's server_dir is {screen.server_dir}, but its servers run"
            f" from {env}, so no trial would find one."
        )
    fault = check_server(
        home,
        str(port),
        screen.weights_sha256,
        screen.adapter_sha256,
        str(screen.concurrency),
    )
    return None if fault is None else fault.message
