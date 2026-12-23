"""`lamplighter models add`: a model file you have, put among the downloaded models."""

import errno
import io
import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

import lamplighter.app.main as main_module
from lamplighter.app.main import main
from lamplighter.app.model_downloads import DownloadParts, ModelDownloads
from lamplighter.app.model_file_add import FileAddParts, add_model_file
from tests.fake_clock import FakeClock
from tests.model_files.made_up_gguf import write

GIB = 1024**3
FIRST, SECOND = "made-00001-of-00002.gguf", "made-00002-of-00002.gguf"


def no_link(file: Path, name: Path) -> None:
    """Refuse as macOS does for two disks."""
    raise OSError(errno.EXDEV, os.strerror(errno.EXDEV))


class Desk:
    """One Mac with a folder of downloaded models, and a file picked elsewhere."""

    def __init__(self, home: Path) -> None:
        self.picked = home / "Downloads"
        self.folder = home / "lamplighter-models" / "downloads"
        self.free = 500 * GIB
        self.memory = 64 * GIB
        self.said: list[str] = []
        self.link: Callable[[Path, Path], None] = os.link

    def add(self, file: Path) -> dict[str, object]:
        """Give the one line the command prints, once its exit code fits it."""
        out = io.StringIO()
        parts = FileAddParts(
            folder=self.folder,
            link=self.link,
            free_bytes=lambda _: self.free,
            memory_bytes=self.memory,
            out=out,
            say=self.said.append,
        )
        code = add_model_file(parts, file)
        [line] = out.getvalue().splitlines()
        said: dict[str, object] = json.loads(line)
        assert (code == 0) == said["ok"]
        return said

    def kept(self) -> list[str]:
        """Give each file in the folder of downloaded models."""
        return sorted(
            str(path.relative_to(self.folder))
            for path in self.folder.rglob("*")
            if path.is_file()
        )

    def refused(self, file: Path) -> object:
        """Give the reason of a refusal, which is said and leaves nothing behind."""
        before = self.kept()
        said = self.add(file)
        assert not said["ok"]
        assert self.said[-1:] == [said["message"]]
        assert self.kept() == before
        return said["reason"]


@pytest.fixture
def desk(tmp_path: Path) -> Desk:
    return Desk(tmp_path)


def test_a_file_gets_a_second_name_and_takes_no_room(desk: Desk) -> None:
    file = write(desk.picked / "made.gguf")
    desk.free = 0
    said = desk.add(file)
    kept = desk.folder / "Added files" / "made" / "made.gguf"
    assert said == {"ok": True, "name": str(kept)}
    assert kept.samefile(file)
    file.unlink()
    assert kept.read_bytes().startswith(b"GGUF")


def test_an_added_model_is_one_that_can_be_deleted(desk: Desk) -> None:
    file = write(desk.picked / "made.gguf")
    name = str(desk.add(file)["name"])

    downloads = ModelDownloads(
        DownloadParts(
            http=httpx.AsyncClient,
            clock=FakeClock(),
            folder=desk.folder,
            free_bytes=lambda _: 0,
        )
    )
    assert downloads.holds(name)
    assert downloads.delete(name)
    assert desk.kept() == []
    assert file.is_file()


def test_a_file_on_another_disk_is_copied(desk: Desk) -> None:
    file = write(desk.picked / "made.gguf")
    desk.link = no_link
    kept = Path(str(desk.add(file)["name"]))
    assert kept.read_bytes() == file.read_bytes()
    assert not kept.samefile(file)
    assert desk.kept() == ["Added files/made/made.gguf"]


def test_a_copy_needs_room_on_the_disk(desk: Desk) -> None:
    desk.link, desk.free = no_link, 1000
    assert desk.refused(write(desk.picked / "made.gguf")) == "no_space"
    assert not (desk.folder / "Added files" / "made").exists()


def test_every_part_of_a_model_is_added(desk: Desk) -> None:
    first = write(desk.picked / FIRST)
    write(desk.picked / SECOND)
    assert str(desk.add(first)["name"]).endswith(FIRST)
    folder = f"Added files/{FIRST.removesuffix('.gguf')}"
    assert desk.kept() == [f"{folder}/{FIRST}", f"{folder}/{SECOND}"]


def test_when_a_part_cannot_be_added_none_is_left(desk: Desk) -> None:
    first = write(desk.picked / FIRST)
    write(desk.picked / SECOND)

    def only_first(file: Path, name: Path) -> None:
        if name.name == SECOND:
            no_link(file, name)
        os.link(file, name)

    desk.link, desk.free = only_first, 0
    assert desk.refused(first) == "no_space"


def test_a_link_in_a_cache_is_followed_to_its_file(desk: Desk) -> None:
    blob = write(desk.picked / "blobs" / "0a1b")
    linked = desk.picked / "made.gguf"
    linked.symlink_to(blob)
    kept = Path(str(desk.add(linked)["name"]))
    assert not kept.is_symlink()
    assert kept.samefile(blob)


def test_a_file_added_before_stays(desk: Desk) -> None:
    file = write(desk.picked / "made.gguf")
    desk.link = no_link
    kept = Path(str(desk.add(file)["name"]))
    before = kept.stat().st_ino
    assert desk.add(file)["ok"]
    assert kept.stat().st_ino == before


def test_another_model_of_the_same_name_does_not_take_its_place(desk: Desk) -> None:
    desk.add(write(desk.picked / "made.gguf"))
    other = write(desk.picked / "other" / "made.gguf", {"general.name": "Other"})
    assert desk.refused(other) == "name_taken"


@pytest.mark.parametrize(
    ("name", "fields", "reason"),
    [
        ("made.gguf", {"general.type": "adapter"}, "not_a_model"),
        ("made.gguf", {"tokenizer.chat_template": "{{ messages }}"}, "no_tools"),
        ("made.gguf", {"made.context_length": 2048}, "small_window"),
        (SECOND, {}, "not_first"),
        (FIRST, {}, "part_missing"),
    ],
)
def test_a_file_that_cannot_be_used_says_why(
    desk: Desk, name: str, fields: dict[str, str | int], reason: str
) -> None:
    assert desk.refused(write(desk.picked / name, fields)) == reason


def test_what_is_no_model_or_is_not_there_is_refused(desk: Desk) -> None:
    text = desk.picked / "notes.gguf"
    text.parent.mkdir()
    text.write_text("no model")
    assert desk.refused(text) == "not_a_model"
    assert desk.refused(desk.picked / "gone.gguf") == "part_missing"


def test_a_model_too_big_for_the_mac_is_refused(desk: Desk) -> None:
    desk.memory = 100
    assert desk.refused(write(desk.picked / "made.gguf")) == "too_big"


def test_a_folder_that_cannot_be_written_is_said(desk: Desk) -> None:
    file = write(desk.picked / "made.gguf")
    desk.folder.parent.mkdir()
    desk.folder.write_text("in the way")
    said = desk.add(file)
    assert said["reason"] == "disk"


def test_the_command_adds_to_the_folder_of_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(main_module, "physical_memory", lambda: 64 * GIB)
    before = signal.getsignal(signal.SIGTERM)
    try:
        code = main(["models", "add", str(write(tmp_path / "made.gguf"))])
    finally:
        signal.signal(signal.SIGTERM, before)
    assert code == 0
    kept = tmp_path / "lamplighter-models/downloads/Added files/made/made.gguf"
    assert json.loads(capsys.readouterr().out) == {"ok": True, "name": str(kept)}
    assert kept.is_file()


def test_a_copy_that_the_app_stops_leaves_nothing(tmp_path: Path) -> None:
    file = write(tmp_path / "made.gguf")
    # The copy tells when it is under way, then goes on until it is stopped.
    script = """
import errno, os, shutil, sys, time
from pathlib import Path
import lamplighter.app.main as app

def no_link(file, name):
    raise OSError(errno.EXDEV, "made up")

def slow(source, target, length):
    target.write(source.read(4))
    target.flush()
    print("copying", flush=True)
    time.sleep(60)

os.link = no_link
shutil.copyfileobj = slow
app.physical_memory = lambda: 64 * 1024**3
app._free_bytes = lambda folder: 1024**4
sys.exit(app.main(["models", "add", sys.argv[1]]))
"""
    with subprocess.Popen(
        [sys.executable, "-c", script, str(file)],
        env={**os.environ, "HOME": str(tmp_path)},
        stdout=subprocess.PIPE,
        text=True,
    ) as command:
        assert command.stdout is not None
        assert command.stdout.readline() == "copying\n"
        command.terminate()
        assert command.wait(timeout=20) == 1
    downloads = tmp_path / "lamplighter-models" / "downloads"
    assert [path for path in downloads.rglob("*") if path.is_file()] == []
