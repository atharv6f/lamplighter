"""Checks that the program on a port of this Mac is the one a client means to call."""

import asyncio
from collections.abc import Callable

from lamplighter.ports import FailureKind, JsonValue

# Says, within the seconds given, whether the right program listens on
# 127.0.0.1 at a port. None is no program found there.
type HoldsPort = Callable[[int, float], bool | None]


async def wrong_holder(
    holds: HoldsPort, port: int, seconds: float
) -> tuple[FailureKind, dict[str, JsonValue]] | None:
    """Give the kind and the detail of what is wrong with the port, or None."""
    held = await asyncio.to_thread(holds, port, max(seconds, 0.0))
    if held is None:
        detail = "no program was found listening on the port, or not in time"
        return "unavailable", {"port_owner": detail}
    if not held:
        # A tunnel or a proxy on the port would answer as the server does.
        return "fatal", {"port_owner": "another program holds the port"}
    return None
