"""Tests for the settings of an installed app: your file over the one it carries."""

import dataclasses
import tomllib
from pathlib import Path

import pytest

from lamplighter.adapters import with_table
from lamplighter.app import settings_file
from lamplighter.app.code_place import CODE, Build
from lamplighter.app.settings_file import (
    read_settings,
    replace_settings,
    settings_text,
)

OURS = '# Ours.\n[service]\nport = 1\n\n[[models]]\nname = "one"\n'


@pytest.fixture
def yours(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give where your settings of a made-up installed app are, with none yet."""
    files = tmp_path / "files"
    files.mkdir()
    (files / "lamplighter.toml").write_text(OURS)
    path = tmp_path / "home" / "settings.toml"
    installed = dataclasses.replace(CODE, files=files, build=Build("1.5", 12, "a" * 40))
    monkeypatch.setattr(settings_file, "CODE", installed)
    monkeypatch.setattr(settings_file, "YOUR_SETTINGS", path)
    return path


def test_with_no_file_of_yours_ours_count(yours: Path) -> None:
    assert read_settings(yours) == tomllib.loads(OURS)


def test_a_change_keeps_only_what_you_changed(yours: Path) -> None:
    changed = with_table(settings_text(yours), ("service",), {"port": 1, "runs": 9})
    assert isinstance(changed, str)
    replace_settings(yours, changed)
    assert tomllib.loads(yours.read_text()) == {"service": {"runs": 9}}
    assert read_settings(yours)["service"] == {"port": 1, "runs": 9}


def test_ours_are_never_written(yours: Path) -> None:
    replace_settings(yours, "[service]\nport = 2\n")
    assert settings_file.CODE.our_settings.read_text() == OURS
    assert read_settings(yours) == {"service": {"port": 2}}


def test_a_text_that_is_not_toml_changes_nothing(yours: Path) -> None:
    replace_settings(yours, "[service]\nport = 2\n")
    before = yours.read_bytes()
    with pytest.raises(ValueError, match="Invalid value"):
        replace_settings(yours, "port = = 3")
    assert yours.read_bytes() == before


def test_a_file_of_yours_that_does_not_read_is_given_as_it_is(yours: Path) -> None:
    yours.parent.mkdir()
    yours.write_text("port = = 3")
    assert settings_text(yours) == "port = = 3"
    with pytest.raises(ValueError):
        read_settings(yours)


def test_a_file_you_name_yourself_stands_alone(yours: Path, tmp_path: Path) -> None:
    other = tmp_path / "trial.toml"
    other.write_text("# Mine.\n[store]\n")
    assert read_settings(other) == {"store": {}}
    assert settings_text(other) == "# Mine.\n[store]\n"


def test_a_clones_file_keeps_its_every_byte(tmp_path: Path) -> None:
    path = tmp_path / "lamplighter.toml"
    path.write_text(OURS)
    replace_settings(path, settings_text(path) + "# Mine.\n")
    assert path.read_text() == OURS + "# Mine.\n"
