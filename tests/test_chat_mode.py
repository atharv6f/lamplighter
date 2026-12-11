"""A chat started on its own saves your default mode in its session's first event."""

from pathlib import Path

import pytest

from lamplighter.app.owner import OWNER_FILE, Owner, write_owner
from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.ports.owner_records import PERMISSION_MODE_VALUES, PermissionMode
from tests.terminal_kit import Keyboard, Screen
from tests.test_chat_command import chat_with, config_in
from tests.test_service_run_config import every_event


def chatted(tmp_path: Path, owner_text: str | None) -> tuple[PermissionMode, str]:
    """Chat once with this owner file, and give the mode saved and the screen."""
    config = config_in(tmp_path)
    folder = Path(config.store.dir)
    folder.mkdir(parents=True, exist_ok=True)
    if owner_text is not None:
        (folder / OWNER_FILE).write_text(owner_text)
    keyboard = Keyboard()

    def person(screen: Screen) -> None:
        if screen.wait_for("> "):
            keyboard.type(b"Hello.\n")
            screen.wait_for("Answer 1.")
        keyboard.close()

    code, screen, errors = chat_with(tmp_path, keyboard, person=person, config=config)
    assert (code, errors) == (0, ""), screen
    (first,) = [e for e in every_event(folder) if e.type == SESSION_STARTED]
    mode: PermissionMode = next(
        m for m in PERMISSION_MODE_VALUES if m == first.payload["mode"]
    )
    return mode, screen


@pytest.mark.parametrize("mode", ["ask", "read_only"])
def test_a_new_chat_saves_your_default_mode(
    tmp_path: Path, mode: PermissionMode
) -> None:
    folder = Path(config_in(tmp_path).store.dir)
    folder.mkdir(parents=True)
    assert write_owner(folder, Owner(default_mode=mode)) is None
    assert chatted(tmp_path, None)[0] == mode


def test_with_no_owner_file_a_chat_starts_in_auto(tmp_path: Path) -> None:
    assert chatted(tmp_path, None)[0] == "auto"


def test_an_owner_file_that_does_not_read_starts_auto_and_says_so(
    tmp_path: Path,
) -> None:
    mode, screen = chatted(tmp_path, "v = 2\ndefault_mode = 'everything'\n")
    assert mode == "auto"
    assert "The chat starts in the default mode, auto." in screen
