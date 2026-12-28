"""The promises of FilesKeptHere, against every list of the files kept on this Mac."""

import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteFilesKeptHere
from lamplighter.ports import Failure, FileKeptHere, FilesKeptHere
from tests.sqlite.helpers import opened, run

CHAT = "sess-kept"


@dataclass
class World:
    """The list, the list of a process before it, and the two folders."""

    files: FilesKeptHere
    before: FilesKeptHere
    work: Path
    scratch: Path


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    work, scratch = tmp_path / "work", tmp_path / "scratch"
    work.mkdir()
    scratch.mkdir()
    connection = opened(tmp_path / "state.db")
    files, before = (
        SqliteFilesKeptHere(connection, str(work), str(scratch)) for _ in range(2)
    )
    yield World(files, before, work, scratch)
    connection.close()


def files_at(world: World, target: str) -> tuple[FileKeptHere, ...]:
    found = run(world.files.at(target))
    assert not isinstance(found, Failure), found
    return found


def names(world: World, target: str = ".") -> dict[str, str | None]:
    return {each.name: each.writer for each in files_at(world, target)}


def write(folder: Path, name: str, text: str = "made up") -> Path:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def begun(world: World) -> int:
    # A disk's time moves in steps, and what changed in the step before counts.
    time.sleep(0.02)
    number = run(world.files.begin(CHAT))
    assert isinstance(number, int), number
    return number


def test_nothing_is_kept_at_first(world: World) -> None:
    write(world.work, "notes.md")
    assert names(world) == {}


def test_a_file_is_kept_by_its_path_and_taken_back(world: World) -> None:
    write(world.work, "shop/notes.md")
    write(world.work, "shop/plan.md")
    assert run(world.files.keep("shop/notes.md", CHAT)) is None
    kept = {"shop/notes.md": CHAT}
    assert names(world) == names(world, "shop") == names(world, "shop/notes.md") == kept
    assert names(world, "shop/plan.md") == names(world, "sho") == {}
    assert run(world.files.drop("shop/notes.md")) is None
    assert names(world) == {}


def test_a_file_outside_the_work_folder_has_its_whole_path(
    world: World, tmp_path: Path
) -> None:
    path = str(write(tmp_path, "papers/lease.md").resolve())
    run(world.files.keep(path, CHAT))
    assert names(world, path) == names(world, str(tmp_path / "papers")) == {path: CHAT}
    assert names(world) == {}


def test_a_file_you_change_afterwards_stays_kept(world: World) -> None:
    write(world.work, "notes.md")
    run(world.files.keep("notes.md", CHAT))
    # As most programs save: a new file takes the name.
    write(world.work, "notes.new").replace(world.work / "notes.md")
    assert names(world) == {"notes.md": CHAT}


def test_what_a_command_changed_is_kept_and_nothing_else(world: World) -> None:
    write(world.work, "yours.md")
    edited = write(world.work, "edited.md")
    os.utime(edited, (1, 1))
    number = begun(world)
    # Kept from the moment it is there, while the command still runs.
    write(world.work, "deep/er/new.md")
    assert names(world) == {"deep/er/new.md": CHAT}
    edited.write_text("changed")
    # The time of the last write is set back, as `touch -t` does.
    os.utime(edited, (1, 1))
    write(world.scratch, "tmp/part.txt")
    assert run(world.files.settle(number)) is None
    part = str((world.scratch / "tmp/part.txt").resolve())
    assert names(world) == {"deep/er/new.md": CHAT, "edited.md": CHAT, part: CHAT}
    write(world.work, "later.md")
    assert "later.md" not in names(world)


def test_a_command_cut_off_by_a_kill_still_has_its_files_kept(world: World) -> None:
    number = run(world.before.begin(CHAT))
    assert isinstance(number, int)
    write(world.work, "half.md")
    assert names(world) == {"half.md": CHAT}
    # The note ended there, so a file of today isn't taken for the command's.
    write(world.work, "later.md")
    assert names(world) == {"half.md": CHAT}


def test_a_moved_file_stays_kept_at_its_new_place(world: World) -> None:
    write(world.work, "shop/notes.md")
    run(world.files.keep("shop/notes.md", CHAT))
    (world.work / "shop").rename(world.work / "market")
    assert names(world) == {"market/notes.md": CHAT}
    # Found once, it is at home there.
    assert names(world, "market/notes.md") == {"market/notes.md": CHAT}


def test_a_name_is_let_go_only_once_another_file_has_it(world: World) -> None:
    (write(world.work, "notes.md")).unlink()
    run(world.files.keep("notes.md", CHAT))
    gone = run(world.files.gone())
    assert not isinstance(gone, Failure)
    assert gone == (str((world.work / "notes.md").resolve()),)
    assert run(world.files.let_go(gone)) is None
    assert run(world.files.gone()) == gone
    write(world.work, "notes.md")
    # Until it is let go it counts as kept: an undo may have put it back.
    assert names(world) == {"notes.md": CHAT}
    assert run(world.files.let_go(gone)) is None
    assert names(world) == {}


def test_an_undo_that_puts_a_kept_file_back_makes_it_kept_again(world: World) -> None:
    kept = write(world.work, "notes.md")
    run(world.files.keep("notes.md", CHAT))
    aside = kept.rename(world.work.parent / "aside.md")
    assert names(world) == {}
    write(world.work, "notes.md", "another's")
    path = str(kept.resolve())
    run(world.files.let_go((path,)))
    assert names(world) == {} and run(world.files.gone()) == (path,)
    aside.replace(kept)
    assert names(world) == {"notes.md": CHAT}


def test_a_file_moved_away_is_followed_when_another_takes_its_name(
    world: World,
) -> None:
    write(world.work, "out/x.md")
    run(world.files.keep("out/x.md", CHAT))
    # As a build does: the old folder goes aside, and a new one is made.
    number = begun(world)
    (world.work / "out").rename(world.work / "old")
    write(world.work, "out/x.md", "new")
    run(world.files.settle(number))
    assert names(world) == {"old/x.md": CHAT, "out/x.md": CHAT}


def test_a_file_saved_anew_is_followed_from_then_on(world: World) -> None:
    write(world.work, "notes.md")
    run(world.files.keep("notes.md", CHAT))
    write(world.work, "notes.new").replace(world.work / "notes.md")
    assert names(world) == {"notes.md": CHAT}
    (world.work / "notes.md").rename(world.work / "later.md")
    assert names(world) == {"later.md": CHAT}


def test_a_file_moved_there_and_back_is_followed_still(world: World) -> None:
    at = write(world.work, "a.md")
    run(world.files.keep("a.md", CHAT))
    for name in ("b.md", "a.md", "c.md"):
        at = at.rename(world.work / name)
        assert names(world) == {name: CHAT}


def test_a_file_kept_before_it_is_there_is_followed_once_it_was_seen(
    world: World,
) -> None:
    run(world.files.keep("notes.md", CHAT))
    made = write(world.work, "notes.md")
    assert names(world) == {"notes.md": CHAT}
    made.rename(world.work / "later.md")
    assert names(world) == {"later.md": CHAT}


@pytest.mark.parametrize("asked", ["NOTES.md", "Shop/../notes.md", "link.md"])
def test_a_file_is_found_however_it_is_written(world: World, asked: str) -> None:
    write(world.work, "Shop/plan.md")
    write(world.work, "Notes.md")
    (world.work / "link.md").symlink_to("Notes.md")
    run(world.files.keep("Notes.md", CHAT))
    (found,) = files_at(world, asked)
    assert found.name == "Notes.md" and found.is_target


def test_only_the_file_itself_is_the_target_and_not_its_folder(world: World) -> None:
    write(world.work, "shop/notes.md")
    (world.work / "way").symlink_to("shop")
    run(world.files.keep("shop/notes.md", CHAT))
    for folder in ("shop", "way", "."):
        assert [each.is_target for each in files_at(world, folder)] == [False]
    # What a Mac calls a part of the file is the file.
    (part,) = files_at(world, "shop/notes.md/..namedfork/data")
    assert part.is_target


def test_a_file_two_wrote_in_is_neither_s_alone(world: World) -> None:
    write(world.work, "notes.md")
    write(world.work, "mine.md")
    run(world.files.keep("notes.md", "sess-other"))
    number = begun(world)
    os.chmod(world.work / "notes.md", 0o600)
    os.chmod(world.work / "mine.md", 0o600)
    both = {"notes.md": None, "mine.md": CHAT}
    assert names(world) == both
    run(world.files.settle(number))
    assert names(world) == both


def test_a_folder_that_can_t_be_opened_hides_no_kept_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(world.work, "shop/notes.md")
    write(world.work, "deep/plan.md")
    run(world.files.keep("shop/notes.md", CHAT))
    number = begun(world)
    os.chmod(world.work / "deep", 0o700)
    shut = [str((world.work / name).resolve()) for name in ("shop", "deep")]
    look, scan = os.lstat, os.scandir

    # The tests may run as a user that no mode stops.
    def lstat(path: str) -> os.stat_result:
        if any(path.startswith(f"{folder}/") for folder in shut):
            raise PermissionError(13, "Permission denied", path)
        return look(path)

    def scandir(path: str) -> object:
        if path in shut:
            raise PermissionError(13, "Permission denied", path)
        return scan(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "lstat", lstat)
        patch.setattr(os, "scandir", scandir)
        gone = run(world.files.gone())
        settled = run(world.files.settle(number))
        kept = names(world)
    assert gone == () and settled is None
    # The folder the command changed stands for all in it.
    assert kept == {"shop/notes.md": CHAT, "deep": CHAT}
    (found,) = files_at(world, "deep/plan.md")
    assert found.name == "deep" and found.is_target


def test_folders_deeper_than_calls_can_go_are_walked(world: World) -> None:
    number = begun(world)
    at = os.open(world.work, os.O_RDONLY)
    for _ in range(1_500):
        os.mkdir("d", dir_fd=at)
        inner = os.open("d", os.O_RDONLY, dir_fd=at)
        os.close(at)
        at = inner
    os.close(at)
    write(world.work, "notes.md")
    assert run(world.files.settle(number)) is None
    assert names(world)["notes.md"] == CHAT


def test_a_folder_that_is_not_there_is_a_failure_and_no_empty_answer(
    world: World,
) -> None:
    world.scratch.rmdir()
    failed = run(world.files.begin(CHAT))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
