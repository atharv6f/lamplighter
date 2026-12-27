"""The four store commands, run through the entry point as a person would."""

import asyncio
import hashlib
import json
import os
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.sqlite import (
    SqliteDeletedStore,
    SqliteEffectLedger,
    SqliteEventLog,
    hashes_in_use,
)
from lamplighter.app.audit_label import AUDIT_FOLDER
from lamplighter.app.main import main
from lamplighter.app.single_instance import lock_store
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED, TOOL_INTENT
from lamplighter.ports import (
    Begun,
    BlobHandle,
    EffectResult,
    Failure,
    JsonObject,
    NewEvent,
    Plan,
    ThingName,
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
        payload: JsonObject = {"channel": "terminal", "conversation": "c", "mode": None}
        chat = NewEvent("session_started", READ_VERSION[SESSION_STARTED], payload, AT)
        await log.append("sess-a", [chat, note(), held], 0)
        run_open = NewEvent(type="run_started", v=1, payload={}, at=AT, run_id="r-1")
        await log.append("sess-b", [chat, run_open], 0)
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
    assert lines[1:] == [f"sess-a  3  {AT}  idle  0", f"sess-b  2  {AT}  unfinished  1"]


def test_sizes_reports_the_tables_and_the_blobs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "sizes") == 0
    out = capsys.readouterr().out
    assert "events: 5 rows" in out
    assert "blobs: 1, 14 bytes" in out
    assert "sess-a: 3 events" in out


def test_export_writes_a_folder_and_refuses_one_that_exists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    out = tmp_path / "copy"
    assert store_command(tmp_path, "export", "sess-a", str(out)) == 0
    assert (out / "manifest.json").exists()
    assert "Exported 3 events" in capsys.readouterr().out
    assert store_command(tmp_path, "export", "sess-a", str(out)) == 1
    assert "already exists" in capsys.readouterr().err


def test_delete_keeps_the_session_for_30_days_with_its_blob(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    folder = tmp_path / "store"
    (folder / AUDIT_FOLDER / "sess-a").mkdir(parents=True)
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert capsys.readouterr().out == (
        "Deleted session sess-a. You can bring it back for 30 days.\n"
    )
    # Its audit packets are kept with it, and go when it is emptied.
    assert (folder / AUDIT_FOLDER / "sess-a").exists()
    assert store_command(tmp_path, "sessions") == 0
    assert "sess-a" not in capsys.readouterr().out
    connection = opened(folder / "state.db")
    kept = asyncio.run(SqliteDeletedStore(connection).kept())
    in_use = hashes_in_use(connection)
    connection.close()
    assert isinstance(kept, tuple)
    assert [each.name for each in kept] == [ThingName("chat", "sess-a")]
    assert not isinstance(in_use, Failure)
    assert hashlib.sha256(b"a made-up list").hexdigest() in in_use


def test_delete_takes_the_session_s_helpers_with_it(tmp_path: Path) -> None:
    make_store(tmp_path)
    connection = opened(tmp_path / "store" / "state.db")
    log = SqliteEventLog(connection, {}, 10_000)
    brief: JsonObject = {"call_id": "c-1", "sub_run": {"child": "sess-help"}}
    intent = NewEvent(TOOL_INTENT, READ_VERSION[TOOL_INTENT], brief, AT)
    assert asyncio.run(log.append("sess-a", [intent], 3)) == 4
    payload: JsonObject = {
        "channel": "sub_run",
        "conversation": "sess-help",
        "mode": None,
        "parent": {"session_id": "sess-a"},
    }
    began = NewEvent("session_started", READ_VERSION[SESSION_STARTED], payload, AT)
    assert asyncio.run(log.append("sess-help", [began], 0)) == 1
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert asyncio.run(log.read("sess-help", 0)) == ()
    connection.close()


def test_a_session_you_deleted_is_not_deleted_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert store_command(tmp_path, "delete", "sess-a") == 1
    assert "There is no session sess-a." in capsys.readouterr().err


def test_delete_refuses_a_helper_whose_chat_is_there(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    connection = opened(tmp_path / "store" / "state.db")
    parent: JsonObject = {"session_id": "sess-a", "run_id": "r-1", "call_id": "c1"}
    started: JsonObject = {
        "channel": "sub_run",
        "conversation": "helper",
        "mode": None,
        "parent": parent,
    }
    helper = NewEvent("session_started", READ_VERSION[SESSION_STARTED], started, AT)
    asyncio.run(SqliteEventLog(connection, {}, 10_000).append("helper", [helper], 0))
    connection.close()
    assert store_command(tmp_path, "delete", "helper") == 1
    assert "This is a helper of a chat." in capsys.readouterr().err


def test_delete_refuses_a_session_whose_run_has_not_ended(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "delete", "sess-b") == 1
    assert "did not end" in capsys.readouterr().err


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
        "1 files were no longer whole in the store, so they are not in the"
        " export" in capsys.readouterr().out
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
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert list((screen / "datasets").iterdir()) == []
    stale = json.loads((screen / "adapters" / ("a" * 64) / "manifest.json").read_text())
    assert stale["stale_why"] == "The session sess-a is no longer in your store."


def test_delete_with_no_screen_makes_no_screen_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert not screen_home.exists()


def test_delete_leaves_the_screen_to_a_screen_command_that_holds_its_lock(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    screen = screen_with_dataset(tmp_path, screen_home)
    held = lock_store(screen)
    assert held is not None
    assert store_command(tmp_path, "delete", "sess-a") == 0
    assert "swept at the start of the next one" in capsys.readouterr().out
    assert [p.name for p in (screen / "datasets").iterdir()] == ["1" * 64]
    os.close(held)


def test_a_sweep_that_fails_after_a_delete_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], screen_home: Path
) -> None:
    make_store(tmp_path)
    other = dataset(screen_home, "2" * 64, ["sess-a"], store="/made-up/other-store")
    assert store_command(tmp_path, "delete", "sess-a") == 1
    said = capsys.readouterr()
    assert "Deleted session sess-a" in said.out
    assert said.err.startswith(
        f"The screen's datasets were not swept: The dataset {other.name} was read"
    )
