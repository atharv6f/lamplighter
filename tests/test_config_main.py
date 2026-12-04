"""The `config` command from the command line: on the store the settings name."""

from pathlib import Path

import pytest

from lamplighter.app.active_config import NO_CONFIG
from lamplighter.app.config_commands import NEEDS_TERMINAL
from lamplighter.app.main import main
from tests.config_kit import put_in_use, settings_file
from tests.settings_text import GOOD


def store_settings(tmp_path: Path) -> Path:
    return settings_file(
        tmp_path,
        GOOD.replace('dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'),
    )


def test_status_with_no_store_says_no_config_is_in_use_and_makes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = store_settings(tmp_path)
    assert main(["--config", str(settings), "config", "status"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(NO_CONFIG + "\nYour draft: ")
    assert not (tmp_path / "store").exists()


def test_status_reads_the_store_the_settings_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = store_settings(tmp_path)
    in_use = put_in_use(settings)
    assert main(["--config", str(settings), "config", "status"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"In use: {in_use}, since ")
    assert "Your draft is the config in use.\n" in out


def test_use_with_no_terminal_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # pytest's own standard input is not a terminal.
    settings = store_settings(tmp_path)
    assert main(["--config", str(settings), "config", "use"]) == 1
    assert capsys.readouterr().err == NEEDS_TERMINAL + "\n"
