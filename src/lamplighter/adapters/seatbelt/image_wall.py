"""The start of the image program's command line, under sandbox-exec."""

import os
import sys
from collections.abc import Sequence

from lamplighter.adapters.seatbelt.executor import SANDBOX_EXEC
from lamplighter.adapters.seatbelt.profile import image_program_text, protected_param


def image_wall(program: str, state: str, protected: Sequence[str]) -> tuple[str, ...]:
    """Give the words that go before the image program's command to wall it in.

    `program` is the program's file, which this Python runs, and `state` the
    store, which it never reads. Paths are resolved first, since the wall
    matches a file by its real path.
    """
    paths = [os.path.realpath(path) for path in protected]
    return (
        SANDBOX_EXEC,
        "-p",
        image_program_text(len(paths)),
        # The folder with the installed packages, and the Python it was made
        # from. They are one folder when no virtual environment is used.
        f"-DPACKAGES={os.path.realpath(sys.prefix)}",
        f"-DPYTHON={os.path.realpath(sys.base_prefix)}",
        f"-DPROGRAM={os.path.realpath(program)}",
        f"-DSTATE={os.path.realpath(state)}",
        *(f"-D{protected_param(place)}={path}" for place, path in enumerate(paths)),
        "--",
    )
