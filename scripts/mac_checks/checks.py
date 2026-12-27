"""What each check in the queue runs, as GitHub's job of the same work does."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

# Where a check runs. Each place has a line of its own, so the long screen tests
# in the virtual machine hold up no build on the Mac itself.
Place = Literal["mac", "machine"]
PLACES: tuple[Place, ...] = get_args(Place)


@dataclass(frozen=True)
class Check:
    """One check: its command, the folder it runs in, and its time limit.

    A command still running at its limit is stopped, so a test that hangs
    does not hold the queue.
    """

    command: tuple[str, ...]
    minutes: int
    folder: str = "."
    place: Place = "mac"


CHECKS = {
    # Builds the Mac app and runs its unit tests.
    "app": Check(("make", "mac-check"), minutes=30),
    # Draws each part of the app and compares it with its saved picture.
    "pictures": Check(
        ("swift", "test", "--only-use-versions-from-resolved-file"),
        minutes=20,
        folder="mac/Gallery",
    ),
    # Runs the app's side of the owner link against the service's.
    "link": Check(("make", "mac-link-check"), minutes=20),
    # Tries the ways out of macOS's sandbox. A test that hangs is stopped
    # after five minutes, with the stack of every thread printed.
    "wall": Check(
        ("uv", "run", "--locked", "pytest", "-q", "-m", "sandbox and not crash")
        + ("-o", "faulthandler_timeout=300")
        + ("-o", "faulthandler_exit_on_timeout=true"),
        minutes=20,
    ),
    # Starts the app and presses its buttons, on the desktop of a virtual
    # machine. The queue's own script is used, not the commit's.
    "screens": Check(
        (str(Path(__file__).with_name("screens.sh")),), minutes=45, place="machine"
    ),
}
