"""A new settings text replaces the file only once it reads as the service reads it."""

from pathlib import Path

import pytest

from lamplighter.app.config import Place
from lamplighter.app.repo_entries import with_repo
from lamplighter.app.settings_write import NotTaken, write_settings
from lamplighter.ports import Failure
from tests.repos_kit import Home, repo


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Home:
    return Home(tmp_path, monkeypatch)


def test_a_text_the_settings_take_replaces_the_file(home: Home) -> None:
    changed = with_repo(home.settings.read_text(), repo("shop"))
    assert isinstance(changed, str)
    place = write_settings(home.settings, changed)
    assert isinstance(place, Place) and place.code is not None
    assert [each.name for each in place.code.repos] == ["notes-app", "shop"]
    assert place.code.repos[1].path == str(home.shop)
    assert home.settings.read_text() == changed
    assert list(home.settings.parent.iterdir()) == [home.settings]


def test_a_text_the_settings_refuse_leaves_the_file_as_it_was(home: Home) -> None:
    before = home.settings.read_text()
    changed = with_repo(before, repo("shop", path="~/code/nowhere"))
    assert isinstance(changed, str)
    answer = write_settings(home.settings, changed)
    assert isinstance(answer, NotTaken)
    assert "code.repos 'shop'" in answer.line
    assert home.settings.read_text() == before
    assert list(home.settings.parent.iterdir()) == [home.settings]


def test_a_drive_that_refuses_is_unavailable(tmp_path: Path) -> None:
    answer = write_settings(tmp_path / "gone" / "settings.toml", "")
    assert isinstance(answer, Failure)
    assert (answer.kind, answer.effect) == ("unavailable", "unknown")
