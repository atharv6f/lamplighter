"""The promises of FilesKeptHere, against every list of the files kept on this Mac."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteFilesKeptHere
from lamplighter.ports import Failure, FilesKeptHere
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import opened, run

CHAT = "sess-kept"


@dataclass
class World:
    """The list, another process's list on the same store, and the two folders."""

    files: FilesKeptHere
    left: FilesKeptHere
    work: Path
    scratch: Path


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    work, scratch = tmp_path / "work", tmp_path / "scratch"
    work.mkdir()
    scratch.mkdir()
    connection = opened(tmp_path / "state.db")
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    files, left = (
        SqliteFilesKeptHere(connection, FakeClock(), pid, str(work), str(scratch))
        for pid in (os.getpid(), ended.pid)
    )
    yield World(files, left, work, scratch)
    connection.close()


def names(world: World, target: str = ".") -> dict[str, str | None]:
    found = run(world.files.at(target))
    assert not isinstance(found, Failure), found
    return {each.name: each.session_id for each in found}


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
    number = run(world.left.begin(CHAT))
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


def test_a_folder_that_is_not_there_is_a_failure_and_no_empty_answer(
    world: World,
) -> None:
    world.scratch.rmdir()
    failed = run(world.files.begin(CHAT))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
