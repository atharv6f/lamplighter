"""Keeps the Mac awake: for the bake-off's soak, and on power while you ask for it."""

import os
import subprocess
from collections.abc import Callable


def keep_awake() -> Callable[[], None]:
    """Start `caffeinate` on this process, and give how to stop it.

    `-w` ends it when this process ends, even if the stop is never called,
    so the Mac stays awake for exactly as long as the soak runs.
    """
    return _caffeinate("-dims")


def keep_awake_on_power() -> Callable[[], None]:
    """Keep the Mac from sleeping while it is on power, and give how to stop it.

    On the battery it sleeps as ever, and its display may sleep either way.
    `-w` ends it with this process, so a service that is killed holds nothing.
    """
    return _caffeinate("-s")


def _caffeinate(what: str) -> Callable[[], None]:
    awake = subprocess.Popen(
        ["/usr/bin/caffeinate", what, "-w", str(os.getpid())],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    def stop() -> None:
        awake.terminate()
        awake.wait()

    return stop
