"""The start of a local connector server's command line, under sandbox-exec."""

import os
from collections.abc import Sequence

from lamplighter.adapters.seatbelt.executor import SANDBOX_EXEC
from lamplighter.adapters.seatbelt.profile import (
    connector_server_text,
    protected_param,
)


def server_wall(
    program: str, folder: str, state: str, protected: Sequence[str]
) -> tuple[str, ...]:
    """Give the words that go before a server's command to run it in its wall.

    `program` is the file the server runs, `folder` the server's own
    folder, and `state` the store, which it never reads. Paths are resolved
    first, since the wall matches a file by its real path.
    """
    paths = [os.path.realpath(path) for path in protected]
    return (
        SANDBOX_EXEC,
        "-p",
        connector_server_text(len(paths)),
        f"-DPROGRAM={os.path.realpath(program)}",
        f"-DSERVER={os.path.realpath(folder)}",
        f"-DSTATE={os.path.realpath(state)}",
        *(f"-D{protected_param(place)}={path}" for place, path in enumerate(paths)),
        "--",
    )
