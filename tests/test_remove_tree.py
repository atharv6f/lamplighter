"""Removing a copy the agent locked: every folder goes, nothing of yours does."""

import stat
from pathlib import Path

from lamplighter.adapters.git_workspace.remove_tree import remove_tree


def test_a_folder_the_agent_locked_is_removed(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    locked = copy / "a" / "b"
    locked.mkdir(parents=True)
    (locked / "c.py").write_text("X = 1\n")
    (copy / "a").chmod(0)
    assert remove_tree(str(copy))
    assert not copy.exists()


def test_a_link_out_is_removed_and_what_it_leads_to_kept(tmp_path: Path) -> None:
    yours = tmp_path / "yours"
    yours.mkdir()
    (yours / "notes.txt").write_text("a file of yours\n")
    yours.chmod(0o500)
    copy = tmp_path / "copy"
    (copy / "a").mkdir(parents=True)
    (copy / "a" / "out").symlink_to(yours)
    (copy / "a").chmod(0)
    assert remove_tree(str(copy))
    assert (yours / "notes.txt").read_text() == "a file of yours\n"
    assert stat.S_IMODE(yours.stat().st_mode) == 0o500


def test_a_folder_that_is_not_there_is_gone(tmp_path: Path) -> None:
    assert remove_tree(str(tmp_path / "never"))
