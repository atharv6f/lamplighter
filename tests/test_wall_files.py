"""Reading what a wall wrote: a link, a pipe or a large file is refused unread."""

import os
from pathlib import Path

from lamplighter.adapters.git_workspace.wall_files import Unread, read_regular


def test_a_plain_file_within_the_cap_is_read(tmp_path: Path) -> None:
    (tmp_path / "commit").write_bytes(b"a" * 40 + b"\n")
    assert read_regular(str(tmp_path), "commit", 64) == b"a" * 40 + b"\n"


def test_a_link_is_refused_and_its_target_never_read(tmp_path: Path) -> None:
    (tmp_path / "yours").write_bytes(b"a secret of yours\n")
    (tmp_path / "pack").symlink_to(tmp_path / "yours")
    found = read_regular(str(tmp_path), "pack", 1024)
    assert isinstance(found, Unread) and found.reason.startswith(
        "pack cannot be opened"
    )


def test_a_pipe_with_no_writer_is_refused_at_once(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "pack")
    found = read_regular(str(tmp_path), "pack", 1024)
    assert found == Unread("pack is not a plain file.")


def test_a_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "pack").mkdir()
    assert read_regular(str(tmp_path), "pack", 1024) == Unread(
        "pack is not a plain file."
    )


def test_a_file_over_the_cap_gives_its_size(tmp_path: Path) -> None:
    (tmp_path / "pack").write_bytes(b"x" * 2048)
    assert read_regular(str(tmp_path), "pack", 1024) == Unread(
        "pack is over 1024 bytes.", 2048
    )


def test_a_file_that_is_missing_is_refused(tmp_path: Path) -> None:
    found = read_regular(str(tmp_path), "commit", 64)
    assert isinstance(found, Unread) and found.size is None


def test_a_link_in_place_of_the_folder_is_refused(tmp_path: Path) -> None:
    yours = tmp_path / "yours"
    yours.mkdir()
    (yours / "pack").write_bytes(b"a secret of yours\n")
    (tmp_path / "snapshot").symlink_to(yours)
    found = read_regular(str(tmp_path / "snapshot"), "pack", 1024)
    assert isinstance(found, Unread) and found.reason.startswith(
        "pack cannot be opened"
    )
