"""The guard every test runs under: the real own folder is never read."""

from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from tests.test_own_files import write_skill

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def test_the_settings_file_of_the_repo_reads_no_own_folder_in_a_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A made-up home folder holds a skill where the settings file looks.
    monkeypatch.setenv("HOME", str(tmp_path))
    own = tmp_path / ".config" / "lamplighter"
    write_skill(own, "made-up-skill")
    (own / "AGENTS.md").write_text("Made-up instructions.\n")
    config = load_config(SETTINGS)
    assert config.context.own_dir == str(own)
    assert (config.own.instructions, config.own.skills) == (None, ())
