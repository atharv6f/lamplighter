"""The parts of the tests' link for acts on whole sessions: it writes no file."""

from pathlib import Path

from lamplighter.app.link.manage_sessions import Exported, ManageSessionsParts
from lamplighter.ports import Failure
from tests.loop_kit import Loop

_NO_FILE = "The tests' link writes no file."


async def _no_export(session_id: str, folder: Path) -> Exported | Failure:
    return Failure("unavailable", "none", _NO_FILE, "test")


def _never_cleared(session_id: str) -> bool:
    raise AssertionError("the tests' link exports nothing, so it deletes nothing")


def _none_left(folder: Path) -> None:
    raise AssertionError("the tests' link exports nothing, so it deletes nothing")


def manage_sessions_parts(loop: Loop) -> ManageSessionsParts:
    """Give the parts of a link that refuses every export, so it deletes nothing."""
    del loop
    return ManageSessionsParts(
        export=_no_export,
        folder_for=lambda session_id, request_id: f"{session_id}-{request_id}",
        delete_refused=lambda session_id, unshown: None,
        clear_after_delete=_never_cleared,
        files_left=_none_left,
    )
