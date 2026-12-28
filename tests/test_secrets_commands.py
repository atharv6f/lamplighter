"""`secrets scan` finds a key in each store, and `secrets check` shows nothing of it."""

import asyncio
import dataclasses
import shutil
import sqlite3
from pathlib import Path

import pytest

from lamplighter.adapters import FakeSecrets, FileBlobStore, SystemClock
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteJobStore,
    open_database,
)
from lamplighter.app.main import main
from lamplighter.app.secrets import CHANGES, EFFECTS, EVENTS, INBOX, JOBS
from lamplighter.core import UPCASTERS
from lamplighter.ports import (
    ActChange,
    EffectResult,
    Failure,
    JobPut,
    NewEvent,
    Standing,
    ThingChange,
    ThingName,
)
from tests.deleted_kit import deleted_folder
from tests.memory_kit import YOU, item
from tests.run_history import AT, inbound
from tests.schedule_kit import job
from tests.store_samples import action

SETTINGS = Path(__file__).parents[1] / "lamplighter.toml"
MARKER = "made-up-scan-marker-7d41c09e2b5a86f3e1d0c4b9a2f67e58"
HIT_ID = "m-0000000000aa"


def settings_in(tmp_path: Path) -> Path:
    path = tmp_path / "lamplighter.toml"
    path.write_text(
        SETTINGS.read_text().replace(
            'dir = "~/.lamplighter"', f'dir = "{tmp_path / "store"}"'
        )
    )
    return path


async def planted(folder: Path, marker: str) -> None:
    """Write a value holding `marker` into each store, past any scrub."""
    folder.mkdir(mode=0o700)
    connection = open_database(folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    clock = SystemClock()
    try:
        log = SqliteEventLog(connection, UPCASTERS, 100_000)
        made = NewEvent(type="made_up", v=1, payload={"text": "clean"}, at=AT)
        hit = dataclasses.replace(made, payload={"text": f"key {marker}"})
        assert await log.append("sess-a", [made, hit], 0) == 2
        inbox = SqliteInbox(connection, 100_000)
        assert not isinstance(await inbox.accept(inbound("m1", "clean")), Failure)
        assert not isinstance(await inbox.accept(inbound("m2", marker)), Failure)
        ledger = SqliteEffectLedger(connection, clock, 100_000)
        begun = await ledger.begin(action(), None, None)
        assert not isinstance(begun, Failure)
        done = EffectResult(outcome="done", output={"said": marker.encode().hex()})
        assert await ledger.finish(begun.effect.effect_id, done) is None
        acts = SqliteActStore(connection, clock, 100_000)
        for name in ("clean", marker):
            change = ThingChange(
                ThingName("folder", "f-1"), "made", AT, YOU, None, {"name": name}
            )
            thing = deleted_folder("f-1", title=name)
            saved = ActChange(changes=(change,), set_aside=(thing,))
            assert isinstance(await acts.save(None, saved), int)
        jobs = SqliteJobStore(connection)
        assert await jobs.put(JobPut(job("made-up"), None, YOU), AT) is None
        stands = Standing(f"It is {marker}", "", (), AT, "sess-a", False, False)
        assert await jobs.stand("made-up", stands) is None
        blobs = FileBlobStore(folder / "blobs", clock, 100_000)
        assert not isinstance(await blobs.put(b"clean", "text/plain"), Failure)
        kept = await blobs.put(f"a\n{marker}\n".encode(), "text/plain")
        assert not isinstance(kept, Failure)
        memory = FileMemoryStore(folder / "memory")
        assert await memory.put(item(), YOU) is None
        assert await memory.put(item(HIT_ID, f"The key is {marker}."), YOU) is None
    finally:
        connection.close()
    (folder / "sha").write_text(kept.sha256)


def test_the_scan_finds_the_key_in_each_store_and_names_each_place(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asyncio.run(planted(tmp_path / "store", MARKER))
    sha = (tmp_path / "store" / "sha").read_text()
    store = FakeSecrets({"anthropic": MARKER})
    assert main(["--config", str(settings_in(tmp_path)), "secrets", "scan"], store) == 1
    said = capsys.readouterr()
    assert said.out == (
        "event log: 1 (sess-a seq 2)\n"
        "inbox: 1 (row 2)\n"
        "effect ledger: 1 (effect 1)\n"
        "changes: 1 (folder f-1 change 2)\n"
        "jobs: 1 (job made-up)\n"
        "deleted things: 1 (folder f-1)\n"
        f"blobs: 1 ({sha})\n"
        f"memory: 1 ({HIT_ID})\n"
    )
    assert MARKER not in said.out + said.err


def test_a_clean_store_gives_only_zeros(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    asyncio.run(planted(tmp_path / "store", "made-up-other-value-0123456789abcdef"))
    store = FakeSecrets({"anthropic": MARKER})
    assert main(["--config", str(settings_in(tmp_path)), "secrets", "scan"], store) == 0
    assert capsys.readouterr().out == (
        "event log: 0\ninbox: 0\neffect ledger: 0\nchanges: 0\njobs: 0\n"
        "deleted things: 0\nblobs: 0\nmemory: 0\n"
    )


def saved_files(folder: Path) -> dict[str, bytes]:
    # SQLite makes its shared-memory and write-ahead files for any reader of
    # a store in WAL mode, read only too. They hold no saved row.
    return {
        p.name: p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and not p.name.endswith(("-shm", "-wal"))
    }


def test_the_scan_changes_nothing(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    asyncio.run(planted(folder, MARKER))
    before = saved_files(folder)
    store = FakeSecrets({"anthropic": MARKER})
    main(["--config", str(settings_in(tmp_path)), "secrets", "scan"], store)
    after = saved_files(folder)
    assert after == before


def test_the_scan_saves_no_write_ahead_page_into_the_store(tmp_path: Path) -> None:
    # A copy taken while a writer still held pages in the write-ahead file.
    # A read-write open would move them into state.db when it closed.
    asyncio.run(planted(tmp_path / "store", MARKER))
    copy = tmp_path / "copy"
    copy.mkdir()
    writer = sqlite3.connect(tmp_path / "store" / "state.db")
    try:
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("CREATE TABLE made_up (word TEXT)")
        writer.commit()
        for name in ("state.db", "state.db-wal"):
            shutil.copy(tmp_path / "store" / name, copy / name)
    finally:
        writer.close()
    before = (copy / "state.db").read_bytes()
    settings = (
        settings_in(tmp_path).read_text().replace(str(tmp_path / "store"), str(copy))
    )
    (tmp_path / "lamplighter.toml").write_text(settings)
    store = FakeSecrets({"anthropic": MARKER})
    main(["--config", str(tmp_path / "lamplighter.toml"), "secrets", "scan"], store)
    assert (copy / "state.db").read_bytes() == before
    assert (copy / "state.db-wal").exists()


def test_the_scan_reads_the_tables_the_adapters_make(tmp_path: Path) -> None:
    connection = open_database(tmp_path / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    try:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = {row[0] for row in rows}
    finally:
        connection.close()
    assert {EVENTS, INBOX, EFFECTS, CHANGES, JOBS} <= tables


def test_with_no_store_the_scan_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = FakeSecrets({"anthropic": MARKER})
    assert main(["--config", str(settings_in(tmp_path)), "secrets", "scan"], store) == 1
    assert capsys.readouterr().err.startswith("There is no store at ")
    assert not (tmp_path / "store").exists()


def test_the_check_says_found_and_nothing_of_the_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = FakeSecrets({"anthropic": MARKER})
    assert (
        main(["--config", str(settings_in(tmp_path)), "secrets", "check"], store) == 0
    )
    said = capsys.readouterr()
    assert said.out.startswith("anthropic: found, read in ")
    assert said.out.endswith(" ms\n")
    for piece in (MARKER, MARKER[:8], MARKER[-8:], str(len(MARKER))):
        assert piece not in said.out + said.err


def test_the_check_without_the_key_says_what_to_type(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            ["--config", str(settings_in(tmp_path)), "secrets", "check"],
            FakeSecrets({}),
        )
        == 1
    )
    assert capsys.readouterr().err == (
        "There is no secret named anthropic.\n"
        "security add-generic-password -U -s lamplighter -a anthropic -w\n"
    )
