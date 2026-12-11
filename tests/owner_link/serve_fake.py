"""Serve the fake service's side of the owner link on a Unix socket, until stopped.

The app's two-sided tests, and the app on a Mac before the service's link
exists, talk to this through the service's own socket server, so they meet
the real wire with no service behind it.

    uv run python -m tests.owner_link.serve_fake /tmp/ll/service.sock
    uv run python -m tests.owner_link.serve_fake /tmp/ll/trial.sock --role trial

It prints one line once the socket takes connections, and stops on Ctrl-C
or SIGTERM, removing the socket file.
"""

import argparse
import asyncio
import os
import signal
import sys
from pathlib import Path
from typing import cast

from lamplighter.adapters import CountingIds, SystemClock
from lamplighter.adapters.socket_terminal import SocketTerminals, TerminalConnection
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import LINK_ROLE_VALUES, LinkRole
from tests.owner_link.fake import FakeService, FakeWorld

READY = "Serving the fake owner link at {path} as {role}."


async def _no_chats(connection: TerminalConnection) -> None:
    # Only the owner link is served here: a chat's first frame ends it.
    return None


async def serve(path: Path, role: LinkRole) -> int:
    """Serve the fake at `path` until a stop signal; give the exit code."""
    service = FakeService(FakeWorld(role=role))
    terminals = SocketTerminals(
        path, SystemClock(), CountingIds(), os.getuid(), owner_link=service.connect
    )
    opened = await terminals.open(_no_chats)
    if isinstance(opened, Failure):
        print(opened.message, file=sys.stderr)
        return 1
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(number, stop.set)
    print(READY.format(path=path, role=role), flush=True)
    await stop.wait()
    await terminals.close()
    return 0


def main(argv: list[str]) -> int:
    """Read the socket's path and the role, then serve until stopped."""
    parser = argparse.ArgumentParser(prog="serve_fake", description=__doc__)
    parser.add_argument("socket", type=Path, help="where to make the socket file")
    parser.add_argument("--role", choices=LINK_ROLE_VALUES, default="service")
    args = parser.parse_args(argv)
    return asyncio.run(serve(args.socket, cast(LinkRole, args.role)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
