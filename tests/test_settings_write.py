"""A new settings text replaces the file only once it reads as the service reads it."""

from pathlib import Path

import pytest

from lamplighter.app.config import Place
from lamplighter.app.settings_write import NotTaken, write_settings
from lamplighter.ports import Failure
from tests.config_kit import settings_file
from tests.settings_text import GOOD


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return settings_file(tmp_path, GOOD)


def test_a_text_the_settings_take_replaces_the_file(settings: Path) -> None:
    changed = settings.read_text() + "\n[code]\nmax_lines = 7\n"
    place = write_settings(settings, changed)
    assert isinstance(place, Place) and place.code is not None
    assert place.code.max_lines == 7
    assert settings.read_text() == changed
    assert list(settings.parent.iterdir()) == [settings]


def test_a_text_the_settings_refuse_leaves_the_file_as_it_was(settings: Path) -> None:
    before = settings.read_text()
    answer = write_settings(settings, before + "\n[code]\nmax_lines = 0\n")
    assert isinstance(answer, NotTaken)
    assert "code.max_lines" in answer.line
    assert settings.read_text() == before
    assert list(settings.parent.iterdir()) == [settings]


def test_a_drive_that_refuses_is_unavailable(tmp_path: Path) -> None:
    answer = write_settings(tmp_path / "gone" / "settings.toml", "")
    assert isinstance(answer, Failure)
    assert (answer.kind, answer.effect) == ("unavailable", "unknown")
