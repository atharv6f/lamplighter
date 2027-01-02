"""Tests of the first starts of a new version: what is kept, and what comes back.

The state on the disk is the whole state, so a start cut off anywhere is tried by
ending it at each write and starting again.
"""

import os
import shutil
import socket
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from lamplighter.app import new_version
from lamplighter.app.new_version import (
    Versions,
    begin_start,
    begin_start_locked,
    is_kept,
    keep_version,
)
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Failure

OLD, NEW = 4, 5


class CutOff(BaseException):
    """The Mac lost its power here. No code catches it."""


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """Give a Mac that version 4 was used on."""
    return made(tmp_path / "mac")


def made(home: Path) -> Path:
    """Make a home whose store and own folder are as version 4 left them."""
    store, own = home / "store", home / "own"
    (store / "blobs").mkdir(parents=True)
    (store / "state.db").write_text("layout 1")
    (store / "blobs" / "a").write_text("a picture")
    (store / "lock").write_text("")
    own.mkdir()
    (own / "settings.toml").write_text("yours")
    (own / "link").symlink_to("settings.toml")
    (home / "versions").mkdir()
    (home / "versions" / "accepted").write_text(f"{OLD}\n")
    return home


def version(home: Path, number: int) -> Versions:
    """Give the version `number` of the app on the Mac whose home this is."""
    held = {"store": home / "store", "own": home / "own"}
    return Versions(home / "versions", number, held)


def use(home: Path) -> None:
    """Change what is saved, as a new version does before it is kept."""
    (home / "store" / "state.db").write_text("layout 2")
    (home / "store" / "blobs" / "a").unlink(missing_ok=True)
    (home / "store" / "new").mkdir(exist_ok=True)
    (home / "own" / "settings.toml").write_text("changed")


def as_before(home: Path) -> bool:
    """Say whether all that is saved is as version 4 left it."""
    return saved(home) == {
        "store/blobs/a": "a picture",
        "store/lock": "",
        "store/state.db": "layout 1",
        "own/link": "-> settings.toml",
        "own/settings.toml": "yours",
    }


def saved(home: Path) -> dict[str, str]:
    """Give each file of the store and of your own folder, with what it holds."""
    return {
        str(path.relative_to(home)): (
            f"-> {path.readlink()}" if path.is_symlink() else path.read_text()
        )
        for name in ("store", "own")
        for path in (home / name).rglob("*")
        if path.is_symlink() or path.is_file()
    }


def left(home: Path) -> set[str]:
    """Give the names in the folder of versions."""
    return {path.name for path in (home / "versions").iterdir()}


def test_the_first_version_on_a_mac_is_no_trial(home: Path) -> None:
    shutil.rmtree(home / "versions")
    first = version(home, OLD)
    assert begin_start(first) == "usual"
    assert not is_kept(first)
    assert keep_version(first) is None
    assert is_kept(first)
    assert left(home) == {"accepted"}


def test_a_usual_start_changes_nothing(home: Path) -> None:
    assert begin_start(version(home, OLD)) == "usual"
    assert as_before(home)
    assert left(home) == {"accepted"}


def test_a_new_version_that_works_is_kept_and_the_copy_goes(home: Path) -> None:
    new = version(home, NEW)
    assert begin_start(new) == "trial"
    use(home)
    (home / "versions" / "trial").write_text(f"{NEW} 1\n")
    assert keep_version(new) is None
    assert left(home) == {"accepted"}
    assert begin_start(new) == "usual"
    assert (home / "store" / "state.db").read_text() == "layout 2"


def test_going_back_finds_all_as_it_was(home: Path) -> None:
    for _ in range(3):
        assert begin_start(version(home, NEW)) == "trial"
        use(home)
    assert begin_start(version(home, OLD)) == "usual"
    assert as_before(home)
    assert left(home) == {"accepted"}


def test_an_older_version_touches_nothing(home: Path) -> None:
    assert begin_start(version(home, OLD - 1)) == "older"
    assert as_before(home)


def test_a_third_version_still_goes_back_to_the_one_that_worked(home: Path) -> None:
    begin_start(version(home, NEW))
    use(home)
    assert begin_start(version(home, NEW + 1)) == "trial"
    begin_start(version(home, OLD))
    assert as_before(home)


def test_a_copy_left_by_a_version_that_was_kept_is_never_put_back(home: Path) -> None:
    begin_start(version(home, NEW))
    use(home)
    # Cut off after the number was written, and before the copy went.
    (home / "versions" / "accepted").write_text(f"{NEW}\n")
    after = saved(home)
    assert begin_start(version(home, NEW + 1)) == "trial"
    (home / "store" / "state.db").write_text("layout 3")
    begin_start(version(home, NEW))
    assert saved(home) == after


def test_a_socket_in_the_store_is_left_out(home: Path) -> None:
    here = Path.cwd()
    os.chdir(home / "store")
    with socket.socket(socket.AF_UNIX) as link:
        link.bind("s")
        os.chdir(here)
        assert begin_start(version(home, NEW)) == "trial"
    begin_start(version(home, OLD))
    assert as_before(home)


def test_a_store_in_use_is_not_copied(home: Path) -> None:
    store = home / "store"
    held = lock_store(store)
    assert held is not None
    refused = begin_start_locked(version(home, NEW), store)
    assert isinstance(refused, Failure)
    assert left(home) == {"accepted"}
    os.close(held)
    assert begin_start_locked(version(home, NEW), store) == "trial"
    free = lock_store(store)
    assert free is not None
    os.close(free)


def test_a_drive_that_refuses_keeps_no_version(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(path: Path, data: bytes) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(new_version, "replace_flushed", full)
    store = home / "store"
    assert isinstance(begin_start_locked(version(home, NEW), store), Failure)
    assert isinstance(keep_version(version(home, NEW)), Failure)
    assert not is_kept(version(home, NEW))


def test_half_a_copy_being_deleted_is_never_put_back(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    begin_start(version(home, NEW))
    use(home)
    whole = shutil.rmtree

    def half(copy: Path) -> None:
        if copy.parent == home / "versions":
            whole(copy / "store")
            raise CutOff
        whole(copy)

    with monkeypatch.context() as cutting:
        cutting.setattr(shutil, "rmtree", half)
        with pytest.raises(CutOff):
            begin_start(version(home, OLD))
    assert begin_start(version(home, OLD)) == "usual"
    assert as_before(home)


def cut_at(nth: int, monkeypatch: pytest.MonkeyPatch) -> Iterator[int]:
    """Lose the power right before the `nth` change on the disk from here on."""
    count = iter(range(1, 10_000))

    def cut[**P, T](change: Callable[P, T]) -> Callable[P, T]:
        def changed(*args: P.args, **kwargs: P.kwargs) -> T:
            if next(count) == nth:
                raise CutOff
            return change(*args, **kwargs)

        return changed

    for owner, name in (
        (os, "unlink"),
        (os, "rename"),
        (os, "replace"),
        (os, "mkdir"),
        (os, "rmdir"),
        (os, "symlink"),
        (shutil, "copy2"),
    ):
        monkeypatch.setattr(owner, name, cut(getattr(owner, name)))
    yield nth


def every_cut(
    monkeypatch: pytest.MonkeyPatch,
    prepare: Callable[[], None],
    work: Callable[[], object],
) -> Iterator[int]:
    """Do `work` again and again, cut off one change later each time, until it ends."""
    for nth in range(1, 500):
        prepare()
        with monkeypatch.context() as cutting:
            list(cut_at(nth, cutting))
            try:
                work()
            except CutOff:
                pass
            else:
                return
        yield nth
    raise AssertionError("the work never ended")


def test_a_trial_cut_off_anywhere_can_still_go_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "mac"

    def prepare() -> None:
        shutil.rmtree(here, ignore_errors=True)
        made(here)

    def trial() -> None:
        begin_start(version(here, NEW))
        use(here)

    cuts = 0
    for _ in every_cut(monkeypatch, prepare, trial):
        cuts += 1
        # The next start of the new version goes on from there.
        assert begin_start(version(here, NEW)) == "trial"
        use(here)
        assert begin_start(version(here, OLD)) == "usual"
        assert as_before(here)
        assert left(here) == {"accepted"}
    assert cuts > 10


def test_a_going_back_cut_off_anywhere_is_done_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "mac"

    def prepare() -> None:
        shutil.rmtree(here, ignore_errors=True)
        made(here)
        begin_start(version(here, NEW))
        use(here)

    cuts = 0
    for _ in every_cut(monkeypatch, prepare, lambda: begin_start(version(here, OLD))):
        cuts += 1
        assert begin_start(version(here, OLD)) == "usual"
        assert as_before(here)
        assert left(here) == {"accepted"}
    assert cuts > 10


def test_a_keep_cut_off_anywhere_is_all_or_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = tmp_path / "mac"

    def prepare() -> None:
        shutil.rmtree(here, ignore_errors=True)
        made(here)
        begin_start(version(here, NEW))
        use(here)

    both: set[bool] = set()
    for _ in every_cut(monkeypatch, prepare, lambda: keep_version(version(here, NEW))):
        kept = is_kept(version(here, NEW))
        both.add(kept)
        if kept:
            after = saved(here)
            assert begin_start(version(here, NEW)) == "usual"
            assert saved(here) == after
            assert left(here) == {"accepted"}
        else:
            begin_start(version(here, OLD))
            assert as_before(here)
    assert both == {True, False}
