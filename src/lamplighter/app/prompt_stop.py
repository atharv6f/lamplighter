"""A prompt that a Ctrl-C stops at once, even inside an event loop."""

import signal
from collections.abc import Callable


def stops_at_ctrl_c[**P, R](read: Callable[P, R]) -> Callable[P, R]:
    """Give `read` with a Ctrl-C raising `KeyboardInterrupt` while it waits.

    Inside `asyncio.run`, a Ctrl-C only marks the command to be cancelled
    at its next await. A prompt goes on waiting, and the answer typed after
    the Ctrl-C would still be acted on, as a yes that writes an approval.
    """

    def reading(*args: P.args, **kwargs: P.kwargs) -> R:
        previous = signal.signal(signal.SIGINT, signal.default_int_handler)
        try:
            return read(*args, **kwargs)
        finally:
            signal.signal(signal.SIGINT, previous)

    return reading
