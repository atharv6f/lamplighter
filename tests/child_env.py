"""The environment a made-up child program was started with, from what it saw.

macOS's CoreFoundation sets `__CF_USER_TEXT_ENCODING` in every process
that loads it, when the process did not get one. Python on a Mac loads
it as it starts, so a stand-in written in Python sees one more variable
than the code under test gave it.
"""

from collections.abc import Mapping

ADDED_ON_A_MAC = "__CF_USER_TEXT_ENCODING"


def given_env(seen: Mapping[str, str]) -> dict[str, str]:
    """Give the variables the child saw, less the one macOS adds on its own."""
    return {name: value for name, value in seen.items() if name != ADDED_ON_A_MAC}
