"""The wall `app/main.py` builds for a check: the check profile's folders and paths."""

import asyncio
import os
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.app.config import load_config
from lamplighter.app.main import check_wall
from lamplighter.ports import Command, ExecResult, Failure
from tests.settings_text import GOOD


def test_a_check_s_wall_protects_the_run_s_scratch_beside_the_rest(
    tmp_path: Path,
) -> None:
    path = tmp_path / "settings" / "settings.toml"
    path.parent.mkdir()
    path.write_text(GOOD)
    config = load_config(path)
    executor, env = check_wall(config, SystemClock())("/made-up/work", "/made-up/own")
    protected = (*config.protected, config.tools.scratch_dir)
    assert executor.wall()["protected"] == [os.path.realpath(p) for p in protected]
    # The check's own scratch folder, never the run's, is its home and temp.
    assert (env["HOME"], env["TMPDIR"], env["TMPPREFIX"]) == (
        "/made-up/own/home",
        "/made-up/own/tmp",
        "/made-up/own/tmp/zsh",
    )
    assert env["PATH"] == config.tools.shell_path


def test_a_check_s_wall_holds_its_commands_in_the_work_folder_it_was_given(
    tmp_path: Path,
) -> None:
    path = tmp_path / "settings" / "settings.toml"
    path.parent.mkdir()
    path.write_text(GOOD)
    work = tmp_path / "case-copy"
    work.mkdir()
    executor, env = check_wall(load_config(path), SystemClock())(
        str(work), str(tmp_path / "own")
    )

    def started(cwd: Path) -> ExecResult | Failure:
        command = Command(("/bin/true",), str(cwd), env, "check", 1_000, 1_000)
        return asyncio.run(executor.run(command))

    # The run's work folder is outside it, and refused before the wall.
    elsewhere = started(Path(load_config(path).tools.work_dir))
    assert isinstance(elsewhere, Failure) and "outside the work folder" in (
        elsewhere.message
    )
    here = started(work)
    assert not (isinstance(here, Failure) and "outside the work folder" in here.message)
