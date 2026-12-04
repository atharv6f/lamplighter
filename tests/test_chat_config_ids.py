"""The config ids a chat saves can be worked out before its tool folders are made."""

import os
from pathlib import Path

from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config import Config, load_config
from lamplighter.app.main import chat_config_ids
from lamplighter.app.tool_folders import THROUGH_A_LINK
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock
from tests.tooling_kit import with_tool_folders


def settings_in(folder: Path) -> Config:
    """The repo's settings, with the store and the tools' folders in `folder`.

    The folder is resolved, because a temporary folder on a Mac is reached
    through a link, and the tools' folders must not be.
    """
    repo = load_config(REPO_ROOT / "lamplighter.toml")
    return with_tool_folders(repo, folder.resolve() / "store")


def test_the_tool_folders_are_made_before_the_ids_are_worked_out(
    tmp_path: Path,
) -> None:
    config = settings_in(tmp_path)
    assert not os.path.exists(config.tools.work_dir)
    ids = chat_config_ids(config, FakeClock())
    assert not isinstance(ids, Failure), ids
    assert len(ids) == 2
    assert os.path.isdir(config.tools.work_dir)
    assert os.path.isdir(config.tools.scratch_dir)
    assert chat_config_ids(config, FakeClock()) == ids


def test_a_work_folder_reached_through_a_link_is_refused(tmp_path: Path) -> None:
    config = settings_in(tmp_path)
    real = tmp_path.resolve() / "real"
    real.mkdir()
    Path(config.tools.work_dir).symlink_to(real)
    found = chat_config_ids(config, FakeClock())
    assert isinstance(found, Failure)
    assert found.message == THROUGH_A_LINK.format(
        setting="tools.work_dir", path=config.tools.work_dir, real=str(real)
    )
