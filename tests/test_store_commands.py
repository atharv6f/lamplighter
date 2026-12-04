"""The four store commands, run through the entry point as a person would."""

import asyncio
import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.sqlite import SqliteEffectLedger, SqliteEventLog
from lamplighter.app import main as main_module
from lamplighter.app.main import main
from lamplighter.app.single_instance import lock_store
from lamplighter.ports import (
    Begun,
    BlobHandle,
    EffectResult,
    Failure,
    JsonObject,
    NewEvent,
    Plan,
    ToolResult,
    to_plain,
)
from tests.builtin_kit import tools_on
from tests.sqlite.helpers import AT, note, opened
from tests.store_samples import TIMED_OUT, action
from tests.test_screen_sweep import adapter, dataset

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"


def settings_for(tmp_path: Path) -> Path:
    text = SETTINGS.read_text().replace(
        'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
    )
    path = tmp_path / "lamplighter.toml"
    path.write_text(text)
    return path


def make_store(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    connection = opened(folder / "state.db")
    log = SqliteEventLog(connection, {}, 10_000)
    ledger = SqliteEffectLedger(connection, SystemClock(), 10_000)
    blobs = FileBlobStore(folder / "blobs", SystemClock(), 10_000)

    async def fill() -> None:
        handle = await blobs.put(b"a made-up list", "text/plain")
        assert isinstance(handle, BlobHandle)
        held = NewEvent(type="note", v=1, payload={"file": to_plain(handle)}, at=AT)
        await log.append("sess-a", [note(), held], 0)
        started = NewEvent(type="run_started", v=1, payload={}, at=AT, run_id="r-1")
        await log.append("sess-b", [started], 0)
        await ledger.begin(action("sess-b"), None, None)
        await ledger.finish(1, TIMED_OUT)

    asyncio.run(fill())
    connection.close()


def store_command(tmp_path: Path, *words: str) -> int:
    return main(["--config", str(settings_for(tmp_path)), "store", *words])


def test_a_command_on_a_folder_with_no_store_makes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert store_command(tmp_path, "sessions") == 1
    assert "no store" in capsys.readouterr().err
    assert not (tmp_path / "store").exists()


def test_sessions_lists_each_session_with_its_state_and_unsettled_effects(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "sessions") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == [f"sess-a  2  {AT}  idle  0", f"sess-b  1  {AT}  unfinished  1"]


def test_sizes_reports_the_tables_and_the_blobs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "sizes") == 0
    out = capsys.readouterr().out
    assert "events: 3 rows" in out
    assert "blobs: 1, 14 bytes" in out
    assert "sess-a: 2 events" in out


def test_export_writes_a_folder_and_refuses_one_that_exists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "export", "sess-a", str(out)) == 0
    assert (out / "manifest.json").exists()
    assert "Exported 2 events" in capsys.readouterr().out
    assert store_command(tmp_path, "export", "sess-a", str(out)) == 1
    assert "already exists" in capsys.readouterr().err


def test_delete_exports_then_removes_the_session_and_its_unused_blob(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    blobs = tmp_path / "store" / "blobs"
    # Makes the blob older than the sweep's hour, as if it was put long ago.
    for path in blobs.iterdir():
        if not path.name.startswith("."):
            old = path.stat().st_mtime - 7_200
            os.utime(path, (old, old))
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert "Removed 1 blobs" in capsys.readouterr().out
    assert (out / "manifest.json").exists()
    assert [p.name for p in blobs.iterdir() if not p.name.startswith(".")] == []
    assert store_command(tmp_path, "sessions") == 0
    assert "sess-a" not in capsys.readouterr().out


def test_delete_keeps_an_old_blob_that_another_session_uses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    folder = tmp_path / "store"
    connection = opened(folder / "state.db")
    blobs = FileBlobStore(folder / "blobs", SystemClock(), 10_000)

    async def keep_one() -> BlobHandle:
        handle = await blobs.put(b"a list another session keeps", "text/plain")
        assert isinstance(handle, BlobHandle)
        held = NewEvent(type="note", v=1, payload={"file": to_plain(handle)}, at=AT)
        await SqliteEventLog(connection, {}, 10_000).append("sess-c", [held], 0)
        return handle

    kept = asyncio.run(keep_one())
    connection.close()
    for path in (folder / "blobs").iterdir():
        old = path.stat().st_mtime - 7_200
        os.utime(path, (old, old))
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert "Removed 1 blobs" in capsys.readouterr().out
    assert (folder / "blobs" / kept.sha256).exists()


def test_delete_refuses_a_session_whose_run_has_not_ended(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-b", "--export-to", str(out)) == 1
    assert "did not end" in capsys.readouterr().err
    assert not out.exists()


def test_delete_removes_no_blob_while_a_command_is_running(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    folder = tmp_path / "store"
    connection = opened(folder / "state.db")
    ledger = SqliteEffectLedger(connection, SystemClock(), 10_000)
    assert not isinstance(
        asyncio.run(ledger.begin(action("sess-c"), None, None)), Failure
    )
    connection.close()
    for path in (folder / "blobs").iterdir():
        old = path.stat().st_mtime - 7_200
        os.utime(path, (old, old))
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    said = capsys.readouterr().out
    assert said.startswith(f"Deleted session sess-a after exporting it to {out}.\n")
    assert (
        "No blob was removed, since session sess-c has an effect begun and not"
        " finished, which may have copied files no row names yet. The next"
        " delete after it ends removes them." in said
    )
    assert [p.name for p in (folder / "blobs").iterdir() if not p.name.startswith(".")]


def copied_in(tmp_path: Path, session_id: str) -> JsonObject:
    """Run a command that removed a file, in a session of the store. Give its recipe."""
    folder = tmp_path / "store"
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.txt").write_bytes(b"Made-up words a command removed.\n")
    connection = opened(folder / "state.db")
    blobs = FileBlobStore(folder / "blobs", SystemClock(), 10_000)
    ledger = SqliteEffectLedger(connection, SystemClock(), 10_000)

    async def command() -> JsonObject:
        tools = tools_on(work.resolve(), blobs=blobs, copies=True)
        plan = Plan(target=".", probe=None, undo=None)
        result = await tools.apply("shell", {"command": "rm a.txt"}, plan)
        assert isinstance(result, ToolResult) and result.undo is not None
        begun = await ledger.begin(action(session_id), None, None)
        assert isinstance(begun, Begun)
        done = EffectResult("done", {}, undo=result.undo)
        assert await ledger.finish(begun.effect.effect_id, done) is None
        return result.undo

    recipe = asyncio.run(command())
    connection.close()
    return recipe


def test_delete_keeps_the_files_another_session_s_command_copied(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    folder = tmp_path / "store"
    copied_in(tmp_path, "sess-c")
    for path in (folder / "blobs").iterdir():
        old = path.stat().st_mtime - 7_200
        os.utime(path, (old, old))
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert "Removed 1 blobs" in capsys.readouterr().out
    kept = hashlib.sha256(b"Made-up words a command removed.\n").hexdigest()
    assert (folder / "blobs" / kept).exists()


def test_delete_stops_before_the_sweep_when_a_copy_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    folder = tmp_path / "store"
    recipe = copied_in(tmp_path, "sess-c")
    before = recipe["before"]
    assert isinstance(before, dict)
    manifest = folder / "blobs" / str(before["sha256"])
    manifest.unlink()
    manifest.mkdir()
    for path in (folder / "blobs").iterdir():
        old = path.stat().st_mtime - 7_200
        os.utime(path, (old, old))
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 1
    assert "could not be used" in capsys.readouterr().err
    kept = hashlib.sha256(b"Made-up words a command removed.\n").hexdigest()
    assert (folder / "blobs" / kept).exists()


def test_export_says_which_copied_files_the_store_lost(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    copied_in(tmp_path, "sess-a")
    lost = hashlib.sha256(b"Made-up words a command removed.\n").hexdigest()
    (tmp_path / "store" / "blobs" / lost).unlink()
    out = tmp_path / "copy"
    assert store_command(tmp_path, "export", "sess-a", str(out)) == 0
    assert (
        "1 files a command's copy listed were no longer in the store, so they"
        " are not in the export" in capsys.readouterr().out
    )


def screen_with_dataset(tmp_path: Path, screen: Path) -> Path:
    """The made-up screen, with one dataset that holds sess-a, read from the store."""
    dataset(screen, "1" * 64, ["sess-a"], store=str((tmp_path / "store").resolve()))
    adapter(screen, "a" * 64, "1" * 64)
    return screen


def test_delete_sweeps_the_screen_s_datasets_that_held_the_session(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    screen = screen_with_dataset(tmp_path, screen_home)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert list((screen / "datasets").iterdir()) == []
    stale = json.loads((screen / "adapters" / ("a" * 64) / "manifest.json").read_text())
    assert stale["stale_why"] == "The session sess-a is no longer in your store."


def test_delete_with_no_screen_makes_no_screen_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert not screen_home.exists()


def test_delete_leaves_the_screen_to_a_screen_command_that_holds_its_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    screen = screen_with_dataset(tmp_path, screen_home)
    held = lock_store(screen)
    assert held is not None
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 0
    assert "swept at the start of the next one" in capsys.readouterr().out
    assert [p.name for p in (screen / "datasets").iterdir()] == ["1" * 64]
    os.close(held)


def test_a_sweep_that_fails_after_a_delete_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    other = dataset(screen_home, "2" * 64, ["sess-a"], store="/made-up/other-store")
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 1
    said = capsys.readouterr()
    assert "Deleted session sess-a" in said.out
    assert said.err.startswith(
        f"The screen's datasets were not swept: The dataset {other.name} was read"
    )


def test_delete_sweeps_even_when_a_step_after_its_commit_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    screen_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    make_store(tmp_path)
    screen = screen_with_dataset(tmp_path, screen_home)
    refused = Failure("unavailable", "none", "A made-up failure after the commit.", "t")

    def running(connection: sqlite3.Connection) -> Failure:
        return refused

    monkeypatch.setattr(main_module, "sessions_running", running)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "delete", "sess-a", "--export-to", str(out)) == 1
    assert "A made-up failure after the commit." in capsys.readouterr().err
    assert list((screen / "datasets").iterdir()) == []
