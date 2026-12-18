"""Locking a copy's protected files with the disk's immutable flag, and removal."""

import os
import stat
import sys
from pathlib import Path

import pytest

from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.adapters.seatbelt.locked_files import lock_files


def flags(path: Path) -> int:
    # Only a Mac has them; elsewhere the checker reads the rest as unreachable.
    assert sys.platform == "darwin"
    return os.lstat(path).st_flags


def set_flags(path: Path, value: int) -> None:
    assert sys.platform == "darwin"
    os.chflags(path, value, follow_symlinks=False)


@pytest.mark.skipif(sys.platform == "darwin", reason="only off a Mac")
def test_off_a_mac_nothing_is_locked_and_the_wall_says_why(tmp_path: Path) -> None:
    found = lock_files([str(tmp_path / "test_prices.py")])
    assert found == f"Files are locked only on macOS, and this is {sys.platform}."


@pytest.mark.sandbox
def test_a_locked_file_cannot_be_written_removed_or_renamed(tmp_path: Path) -> None:
    locked = tmp_path / "test_prices.py"
    locked.write_text("made up\n")
    assert lock_files([str(locked)]) is None
    assert flags(locked) & stat.UF_IMMUTABLE
    with pytest.raises(PermissionError):
        locked.write_text("changed\n")
    with pytest.raises(PermissionError):
        locked.unlink()
    with pytest.raises(PermissionError):
        locked.rename(tmp_path / "moved.py")
    assert locked.read_text() == "made up\n"
    assert remove_tree(str(tmp_path))


@pytest.mark.sandbox
def test_a_second_lock_leaves_the_flags_as_they_are(tmp_path: Path) -> None:
    locked = tmp_path / "test_prices.py"
    locked.write_text("made up\n")
    set_flags(locked, stat.UF_HIDDEN)
    assert lock_files([str(locked)]) is None
    assert lock_files([str(locked)]) is None
    assert flags(locked) == stat.UF_HIDDEN | stat.UF_IMMUTABLE
    assert remove_tree(str(tmp_path))


@pytest.mark.sandbox
def test_a_link_is_locked_itself_and_not_what_it_leads_to(tmp_path: Path) -> None:
    target = tmp_path / "data.json"
    target.write_text("{}\n")
    link = tmp_path / "latest"
    link.symlink_to(target)
    assert lock_files([str(link)]) is None
    assert flags(link) & stat.UF_IMMUTABLE
    assert not flags(target) & stat.UF_IMMUTABLE
    target.write_text("[]\n")
    with pytest.raises(PermissionError):
        link.unlink()
    assert remove_tree(str(tmp_path))


@pytest.mark.sandbox
def test_a_missing_file_is_named_and_the_rest_still_locked_before_it(
    tmp_path: Path,
) -> None:
    first = tmp_path / "test_a.py"
    first.write_text("made up\n")
    gone = tmp_path / "test_gone.py"
    found = lock_files([str(first), str(gone)])
    assert found == (
        f"The protected file {gone} could not be locked: No such file or directory."
    )
    assert flags(first) & stat.UF_IMMUTABLE
    assert remove_tree(str(tmp_path))


@pytest.mark.sandbox
def test_a_copy_of_locked_files_and_folders_is_removed_whole(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    folder = copy / "tests" / "unit"
    folder.mkdir(parents=True)
    files = [folder / "test_a.py", copy / "tests" / "test_b.py"]
    for path in files:
        path.write_text("made up\n")
    assert lock_files([str(path) for path in files]) is None
    # A folder made immutable, as an agent may in a wall that locks no file.
    set_flags(folder, stat.UF_IMMUTABLE)
    assert remove_tree(str(copy))
    assert not copy.exists()
