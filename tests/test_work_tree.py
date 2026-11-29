"""Reading a folder of the work folder whole: what it gives, and its bounds."""

import os
import stat
from pathlib import Path

import pytest

from lamplighter.app import work_tree
from lamplighter.app.work_tree import Tree, read_work_file, read_work_folder


def test_a_folder_is_read_with_its_folders_first_and_its_files(tmp_path: Path) -> None:
    (tmp_path / "cases" / "b" / "deep").mkdir(parents=True)
    (tmp_path / "cases" / "a.txt").write_bytes(b"made-up a")
    (tmp_path / "cases" / "b" / "deep" / "c.txt").write_bytes(b"")
    assert read_work_folder(str(tmp_path), "cases") == Tree(
        folders=("b", "b/deep"),
        files=(("a.txt", b"made-up a"), ("b/deep/c.txt", b"")),
    )


def test_a_folder_given_through_a_link_is_refused(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "linked").symlink_to(tmp_path / "real")
    found = read_work_folder(str(tmp_path), "linked")
    assert isinstance(found, str) and "symbolic link" in found


def test_a_folder_too_deep_too_full_or_too_large_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deep = tmp_path / "cases" / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "file").write_bytes(b"12345")
    monkeypatch.setattr(work_tree, "MOST_TREE_DEPTH", 3)
    assert read_work_folder(str(tmp_path), "cases") == "cases is over 3 folders deep."
    monkeypatch.setattr(work_tree, "MOST_TREE_DEPTH", 4)
    assert isinstance(read_work_folder(str(tmp_path), "cases"), Tree)
    monkeypatch.setattr(work_tree, "MOST_TREE_ENTRIES", 3)
    assert read_work_folder(str(tmp_path), "cases") == "cases holds over 3 entries."
    monkeypatch.setattr(work_tree, "MOST_TREE_ENTRIES", 4)
    monkeypatch.setattr(work_tree, "MOST_TREE_BYTES", 4)
    assert read_work_folder(str(tmp_path), "cases") == ("cases is over 4 bytes in all.")
    monkeypatch.setattr(work_tree, "MOST_TREE_BYTES", 5)
    assert isinstance(read_work_folder(str(tmp_path), "cases"), Tree)


def test_a_file_is_read_whole_up_to_its_bound(tmp_path: Path) -> None:
    (tmp_path / "a.sh").write_bytes(b"12345")
    assert read_work_file(str(tmp_path), "a.sh", 5) == b"12345"
    assert read_work_file(str(tmp_path), "a.sh", 4) == (
        "a.sh is over 4 bytes, so nothing was copied."
    )
    (tmp_path / "folder").mkdir()
    assert (
        read_work_file(str(tmp_path), "folder", 5) == "folder is a folder, not a file."
    )


def test_a_pipe_swapped_in_after_the_look_is_refused_when_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "cases").mkdir()
    os.mkfifo(tmp_path / "cases" / "pipe")
    looked = os.stat(tmp_path)
    regular = os.stat_result((stat.S_IFREG | 0o644, *looked[1:]))

    def as_a_file(*args: object, **kwargs: object) -> os.stat_result:
        return regular

    # The look says a file, as it would just before a pipe took its place.
    monkeypatch.setattr(work_tree.os, "stat", as_a_file)
    assert read_work_folder(str(tmp_path), "cases") == (
        "cases/pipe is not a file or a folder, so nothing was copied."
    )


def test_a_work_folder_that_is_not_there_is_said(tmp_path: Path) -> None:
    missing = str(tmp_path / "missing")
    assert read_work_folder(missing, "cases") == (
        f"The work folder {missing} could not be opened: No such file or directory."
    )
    assert read_work_file(missing, "a.sh", 5) == (
        f"The work folder {missing} could not be opened: No such file or directory."
    )
