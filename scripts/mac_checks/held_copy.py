"""Holds one of the queue's copies of the code, so two runs never share it."""

import fcntl
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def held_copy(copies: Sequence[Path]) -> Generator[Path | None]:
    """Hold the first free copy, or give nothing when each is held.

    The lock belongs to the open file, so macOS lets go of it when the one
    that holds it ends, however it ends.
    """
    for copy in copies:
        with Path(f"{copy}.lock").open("w") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            yield copy
            return
    yield None
