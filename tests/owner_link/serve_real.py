"""Serve the whole service on a Unix socket, over made-up stores, until stopped.

The app's tests, and the trial app's sweeps, talk to this to meet the
service's own rules instead of the fake's: the real link and workers, as
the service's own tests build them (`tests/service_kit.py`), with a
scripted model that answers each message with its count, and a made-up
Telegram.

    uv run python -m tests.owner_link.serve_real /tmp/ll-real
    uv run python -m tests.owner_link.serve_real /tmp/ll-trial --role trial

The folder must have a short path, since the socket lives in it. It prints
one line with the socket's path once the socket takes connections, and
stops on Ctrl-C or SIGTERM.
"""

import argparse
import asyncio
import dataclasses
import sys
from pathlib import Path

from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.config import Instance
from lamplighter.app.service import run_service
from tests.service_kit import Served, served, wired_to_watch
from tests.waiting_clock import WaitingClock

# The service says which it is in its hello: yours, or the trial copy.
ROLES: dict[str, Instance] = {"service": "main", "trial": "trial"}

READY = "Serving the real service at {path}."
# The service's clock is the tests' own, which moves only when told. It
# is moved on in small steps, in step with real time, so a client sees the
# service at its real pace.
_STEP_S = 0.05


async def _keep_time(clock: WaitingClock) -> None:
    while True:
        await asyncio.sleep(_STEP_S)
        await clock.advance(_STEP_S)


async def _told_when_ready(socket: Path) -> None:
    # The socket file appears once the service's link takes connections.
    while not socket.exists():
        await asyncio.sleep(_STEP_S)
    print(READY.format(path=socket), flush=True)


def built(folder: Path, role: str) -> Served:
    """Build the service on a store in `folder`, as `role`, before any loop runs.

    A client of the app watches, and the version in use's pages read a
    config the made-up models cannot be stored as, so they are left out
    here, as the service's own tests leave them out for a watching client.
    """
    # The tool folders take no link, and on a Mac /tmp is one, so the
    # folder is named by its real path.
    made = wired_to_watch(served(folder.resolve()))
    service = dataclasses.replace(made.config.service, instance=ROLES[role])
    made = dataclasses.replace(
        made, config=dataclasses.replace(made.config, service=service)
    )
    # The service's tools work in folders beside the store, which a test
    # makes for itself. Each starts empty.
    for tool_folder in (made.config.tools.work_dir, made.config.tools.scratch_dir):
        Path(tool_folder).mkdir(mode=0o700, exist_ok=True)
    return made


async def serve(made: Served) -> int:
    """Run the service until a stop signal; give its exit code."""
    socket = Path(made.config.store.dir) / SOCKET_FILE
    clock = asyncio.ensure_future(_keep_time(made.clock))
    ready = asyncio.ensure_future(_told_when_ready(socket))
    try:
        return await run_service(made.config, made.parts)
    finally:
        clock.cancel()
        ready.cancel()


def main(argv: list[str]) -> int:
    """Read the folder, then serve until stopped."""
    parser = argparse.ArgumentParser(prog="serve_real", description=__doc__)
    parser.add_argument("folder", type=Path, help="a new folder with a short path")
    parser.add_argument("--role", choices=sorted(ROLES), default="service")
    args = parser.parse_args(argv)
    # Building the service runs an event loop of its own, so it comes first.
    return asyncio.run(serve(built(args.folder, args.role)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
