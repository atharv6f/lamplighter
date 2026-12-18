"""The safe mode parts of the tests' link, which runs out of safe mode with no lanes."""

from lamplighter.app.link.safe_mode_messages import SafeModeParts
from lamplighter.ports import Failure
from tests.loop_kit import Loop


def _never_cleared() -> Failure | None:
    raise AssertionError("the tests' link is not in safe mode, so it never leaves it")


def _never_ended() -> None:
    raise AssertionError("the tests' link is not in safe mode, so it never ends it")


def safe_mode_parts(loop: Loop) -> SafeModeParts:
    """Give the parts of a link out of safe mode, where no session's run is going on."""
    del loop
    return SafeModeParts(
        running=lambda session_id: False,
        safe=False,
        clear_starts=_never_cleared,
        end=_never_ended,
    )
