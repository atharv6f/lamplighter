"""Closes what a test's kits opened once the test ends, passed or failed.

A kit that makes an adapter holding a folder open, such as the built-in
undoer, notes its close here, so the handle does not outlive the test.
Without it, a run of every test in one process holds thousands of
handles by the end, past what `select` and a Mac's default limit allow.
"""

from collections.abc import Callable

_left: list[Callable[[], object]] = []


def close_at_end(close: Callable[[], object]) -> None:
    """Have `close` called as the running test ends."""
    _left.append(close)


def close_all() -> None:
    """Call each close noted since the last call, the newest first."""
    while _left:
        _left.pop()()
