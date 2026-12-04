"""Waits for something a running service will do, by asking again until it has."""

import time
from collections.abc import Callable

# The service ticks every 15 seconds, so a shorter wait between asks
# would only read the store more often.
_BETWEEN_S = 3.0


def until[T](what: str, seconds: float, probe: Callable[[], T | None]) -> T:
    """Ask `probe` until it gives something, and give that.

    Stops the measurement when `seconds` pass first, naming `what` it
    waited for.
    """
    deadline = time.monotonic() + seconds
    while (found := probe()) is None:
        if time.monotonic() > deadline:
            raise SystemExit(f"Waited {seconds:.0f} s for {what}, and it never came.")
        time.sleep(_BETWEEN_S)
    return found
