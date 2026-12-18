"""Starts the server of a model being compared, beside the model in use, and stops it.

The server is started by `scripts/local_model.sh`, which checks the
weights against the entry's hash and binds 127.0.0.1 only. It runs in
the service's own process group, not a group of its own: launchd ends
every process of the service's group when the service ends, so a kill of
the service ends the server too. The script hands its process to the
server, so the child's id is the server's, and a signal to the child
reaches the server.
"""

import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import Clock, Failure, HealthCheck

# Starts the server of the entry named, on the weights in the folder given,
# and gives how to stop it once its health check answers.
type StartServer = Callable[
    [str, Path, HealthCheck], Awaitable[Callable[[], Awaitable[None]] | Failure]
]

# Loading tens of GB of weights from the disk takes about a minute, so this
# leaves room without hiding a server that will never answer.
READY_SECONDS = 600.0
STOP_SECONDS = 10.0
_PAUSE_SECONDS = 2.0
_STOP_PAUSE_SECONDS = 0.1
_SOURCE = "tried server"


@dataclass(frozen=True, slots=True)
class TriedServer:
    """How to start one entry's server: the script, the settings it reads, its logs.

    `settings` is the settings file the script reads the entry from, and
    `logs` the folder where each server's output is added to a file named
    after its entry.
    """

    script: Path
    settings: Path
    logs: Path


async def start_tried(
    server: TriedServer,
    name: str,
    weights: Path,
    health: HealthCheck,
    clock: Clock,
) -> Callable[[], Awaitable[None]] | Failure:
    """Start the entry's server, and give how to stop it once its health check answers.

    Something that answers on the entry's port already is refused, not
    measured: only a server this start made is known to run the entry's
    weights. A server that stops, or does not answer within ten minutes,
    is stopped and the start refused, with the log named.
    """
    if await health.health() is None:
        return _refused(
            f"Something already answers at the address of {name}, so its weights"
            " cannot be known. Stop it, and ask again."
        )
    log_file = server.logs / f"{name}.log"
    server.logs.mkdir(mode=0o700, parents=True, exist_ok=True)
    with log_file.open("ab") as log:
        child = subprocess.Popen(
            ["/bin/sh", str(server.script), str(server.settings), name, str(weights)],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    try:
        answered = await _answered(child, log_file, name, health, clock)
    except BaseException:
        # A cancel of the comparison leaves no server behind.
        await stop_tried(child, clock)
        raise
    if answered is not None:
        await stop_tried(child, clock)
        return answered

    async def stop() -> None:
        await stop_tried(child, clock)

    return stop


async def stop_tried(child: subprocess.Popen[bytes], clock: Clock) -> None:
    """Stop the server: SIGTERM, then SIGKILL when it is still up 10 seconds later."""
    # `terminate` and `kill` send nothing to a child already reaped, so a
    # process id used again since is never signalled.
    child.terminate()
    if await _ended(child, clock, STOP_SECONDS):
        return
    child.kill()
    await _ended(child, clock, STOP_SECONDS)


async def _answered(
    child: subprocess.Popen[bytes],
    log: Path,
    name: str,
    health: HealthCheck,
    clock: Clock,
) -> Failure | None:
    deadline = clock.monotonic() + READY_SECONDS
    while clock.monotonic() < deadline:
        code = child.poll()
        if code is not None:
            return _refused(
                f"The server of {name} stopped with code {code}. Its output is in"
                f" {log}."
            )
        if await health.health() is None:
            return None
        await clock.sleep(_PAUSE_SECONDS)
    return _refused(
        f"The server of {name} did not answer within {READY_SECONDS / 60:.0f}"
        f" minutes. Its output is in {log}."
    )


async def _ended(child: subprocess.Popen[bytes], clock: Clock, seconds: float) -> bool:
    # Looked at without blocking, so the service's other work goes on.
    deadline = clock.monotonic() + seconds
    while child.poll() is None:
        if clock.monotonic() >= deadline:
            return False
        await clock.sleep(_STOP_PAUSE_SECONDS)
    return True


def _refused(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)
