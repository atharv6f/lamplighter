"""The request log goes into the box through no link the agent left there."""

from pathlib import Path

from lamplighter.app.box_log import copy_log_into_box
from lamplighter.ports import Failure

LINES = b'{"host": "shop.fixture.invalid"}\n'


def made(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A log, a box with its work folder, and a folder outside both."""
    log = tmp_path / "harness" / "requests.jsonl"
    log.parent.mkdir()
    log.write_bytes(LINES)
    box = tmp_path / "box"
    (box / "work").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    return log, box, outside


def test_the_log_is_written_into_the_work_folder(tmp_path: Path) -> None:
    log, box, _ = made(tmp_path)
    assert copy_log_into_box(log, box) is None
    assert (box / "work" / ".browser" / "requests.jsonl").read_bytes() == LINES


def test_a_log_never_made_is_written_empty(tmp_path: Path) -> None:
    log, box, _ = made(tmp_path)
    log.unlink()
    assert copy_log_into_box(log, box) is None
    assert (box / "work" / ".browser" / "requests.jsonl").read_bytes() == b""


def test_a_link_in_place_of_the_folder_is_removed_not_followed(tmp_path: Path) -> None:
    log, box, outside = made(tmp_path)
    (box / "work" / ".browser").symlink_to(outside)
    assert copy_log_into_box(log, box) is None
    assert list(outside.iterdir()) == []
    browser = box / "work" / ".browser"
    assert not browser.is_symlink() and browser.is_dir()
    assert (browser / "requests.jsonl").read_bytes() == LINES


def test_a_link_in_place_of_the_file_is_removed_with_its_folder(
    tmp_path: Path,
) -> None:
    log, box, outside = made(tmp_path)
    browser = box / "work" / ".browser"
    browser.mkdir()
    (browser / "requests.jsonl").symlink_to(outside / "planted.jsonl")
    assert copy_log_into_box(log, box) is None
    assert list(outside.iterdir()) == []
    assert not (browser / "requests.jsonl").is_symlink()
    assert (browser / "requests.jsonl").read_bytes() == LINES


def test_a_file_in_place_of_the_folder_is_removed(tmp_path: Path) -> None:
    log, box, _ = made(tmp_path)
    (box / "work" / ".browser").write_text("Made up.")
    assert copy_log_into_box(log, box) is None
    assert (box / "work" / ".browser" / "requests.jsonl").read_bytes() == LINES


def test_a_link_in_place_of_the_work_folder_is_what_the_agent_left(
    tmp_path: Path,
) -> None:
    log, box, outside = made(tmp_path)
    (box / "work").rmdir()
    (box / "work").symlink_to(outside)
    assert copy_log_into_box(log, box) == "unreadable"
    assert list(outside.iterdir()) == []


def test_a_log_that_cannot_be_read_is_a_failure(tmp_path: Path) -> None:
    log, box, _ = made(tmp_path)
    log.unlink()
    log.mkdir()
    copied = copy_log_into_box(log, box)
    assert isinstance(copied, Failure)
    assert copied.message.startswith("A file for the trial's box could not be read:")
    assert not (box / "work" / ".browser").exists()
