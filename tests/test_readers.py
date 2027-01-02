"""Tests of the reader of each kind of saved thing."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryRolloutLedger,
)
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteDeletedStore,
    SqliteFolderStore,
    SqliteJobStore,
    SqliteSessionSearch,
)
from lamplighter.app.account_rows import AccountRow, rows_path, write_rows
from lamplighter.app.connector_file import add_mapping
from lamplighter.app.readers import (
    AccountReader,
    ChatReader,
    FactReader,
    FolderReader,
    JobReader,
    SkillReader,
)
from lamplighter.app.skill_history import skill_rev
from lamplighter.core import Deleted, Reader, Thing
from lamplighter.core.deleted_session import service_session_started
from lamplighter.core.event_types import (
    PRIVACY_CHANGED,
    SESSION_NAMED,
    SESSION_STARTED,
    TOOL_RESULT,
)
from lamplighter.ports import (
    RUN_STARTED,
    USER_MESSAGE,
    ActChange,
    ByYou,
    Failure,
    FolderRow,
    JobRemoval,
    SavedAct,
    ScheduledJob,
    ThingChange,
    ThingName,
    inbound_event_id,
    job_hash,
    job_json,
    service_session_id,
    side_log_id,
)
from scripts.made_up_jobs import set_jobs
from tests.config_kit import made_up_record, with_skill
from tests.deleted_kit import deleted_folder
from tests.link.chat_kit import ChatBench, chat_bench, run
from tests.memory_kit import YOU, by_command
from tests.rollout_kit import override
from tests.schedule_kit import job
from tests.test_connector_file import limits
from tests.test_job_runs import row_of

CHAT = "tea-room"
FACT = "m-0123456789ab"


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def read(reader: Reader, name: ThingName) -> Thing | Deleted | None:
    async def body() -> Thing | Deleted | None | Failure:
        return await reader(name)

    found = run(body())
    assert not isinstance(found, Failure), found
    return found


def chat_reader(bench: ChatBench) -> ChatReader:
    return ChatReader(bench.log, SqliteDeletedStore(bench.connection))


def chat_now(bench: ChatBench, **more: str | int) -> Thing | Deleted | None:
    name = ThingName("chat", CHAT, **more)  # type: ignore[arg-type]
    return read(chat_reader(bench), name)


def chat_thing(bench: ChatBench) -> Thing:
    found = chat_now(bench)
    assert isinstance(found, Thing), found
    return found


def set_kept(bench: ChatBench, to: bool) -> None:
    payload = {"session": CHAT, "to": to, "client": "mac"}
    bench.save(side_log_id(CHAT), PRIVACY_CHANGED, payload)


def test_a_chat_is_titled_by_its_name_and_versioned_by_its_last_event(
    bench: ChatBench,
) -> None:
    bench.started(CHAT)
    assert chat_thing(bench) == Thing(
        ThingName("chat", CHAT), "", kept_here=False, outside=False, version="1"
    )
    named = {"session": CHAT, "name": "Tea room"}
    bench.save(side_log_id(CHAT), SESSION_NAMED, named)
    # Your own act on a chat adds nothing to what was said in it.
    assert (chat_thing(bench).title, chat_thing(bench).version) == ("Tea room", "1")


def test_a_chat_is_kept_here_once_its_old_switch_was_on(bench: ChatBench) -> None:
    bench.started(CHAT)
    assert not chat_thing(bench).kept_here
    set_kept(bench, True)
    assert chat_thing(bench).kept_here
    # Turning the old switch off was no yes to send anything.
    set_kept(bench, False)
    assert chat_thing(bench).kept_here


def test_a_chat_with_a_run_kept_here_is_kept_from_the_others(bench: ChatBench) -> None:
    bench.started(CHAT)
    bench.save(CHAT, RUN_STARTED, {"kept_here": True}, run_id="r-1")
    assert chat_thing(bench).kept_here


def test_a_chat_reads_as_kept_when_the_search_says_so(bench: ChatBench) -> None:
    bench.started(CHAT)
    said = {"text": "The kettle is on.", "outside": False}
    bench.save(CHAT, USER_MESSAGE, said, event_id=inbound_event_id("mac", "n-1"))
    search = SqliteSessionSearch(bench.connection)

    def agree() -> bool:
        found = run(search.texts(("kettle",), 1))
        assert not isinstance(found, Failure), found
        assert found[0].once_kept == chat_thing(bench).kept_here
        return found[0].once_kept

    seen = [agree()]
    for to in (True, False):
        set_kept(bench, to)
        seen.append(agree())
    bench.save(CHAT, RUN_STARTED, {"kept_here": True}, run_id="r-1")
    set_kept(bench, False)
    assert [*seen, agree()] == [False, True, True, True]


def test_a_chat_that_read_outside_text_is_marked(bench: ChatBench) -> None:
    bench.started(CHAT)
    bench.save(CHAT, TOOL_RESULT, {"tainted": True}, run_id="r-1")
    assert chat_thing(bench).outside


def test_a_chat_has_the_parts_and_versions_its_events_reach(bench: ChatBench) -> None:
    bench.started(CHAT)
    assert isinstance(chat_now(bench, part="1", at=1), Thing)
    assert chat_now(bench, part="2") is None
    assert chat_now(bench, at=2) is None


@pytest.mark.parametrize("kept_here", [True, False])
def test_a_deleted_chat_reads_as_deleted_with_the_mark_it_had(
    bench: ChatBench, kept_here: bool
) -> None:
    bench.started(CHAT)
    bench.deleted(CHAT, kept_here=kept_here)
    assert chat_now(bench) == Deleted(ThingName("chat", CHAT), kept_here=kept_here)
    # A part or a version of it went with it.
    part = chat_now(bench, part="1", at=1)
    assert isinstance(part, Deleted) and part.kept_here == kept_here
    reader = chat_reader(bench)
    assert read(reader, ThingName("chat", "other")) is None


def test_a_stream_that_is_no_chat_reads_as_nothing(bench: ChatBench) -> None:
    bench.started(CHAT)
    set_kept(bench, True)
    started = service_session_started("2026-11-26T07:35:12.345Z")
    bench.save(service_session_id(), SESSION_STARTED, started.payload)
    reader = chat_reader(bench)
    for stream in (side_log_id(CHAT), service_session_id()):
        assert read(reader, ThingName("chat", stream)) is None


def jobs_reader(bench: ChatBench, *saved: ScheduledJob) -> JobReader:
    run(set_jobs(bench.connection, saved))
    return JobReader(
        SqliteJobStore(bench.connection),
        SqliteDeletedStore(bench.connection),
        InMemoryJobLedger(),
        SqliteChangeStore(bench.connection),
    )


def test_a_job_reads_with_its_own_name_and_marks(bench: ChatBench) -> None:
    notes = dataclasses.replace(
        job("notes"),
        name="Morning notes",
        channel="terminal",
        kept_here=True,
        outside=True,
    )
    name = ThingName("job", "notes")
    version = job_hash(job_json(notes))
    assert read(jobs_reader(bench, job("tea"), notes), name) == Thing(
        name, "Morning notes", kept_here=True, outside=True, version=version
    )
    assert read(jobs_reader(bench), ThingName("job", "never-there")) is None


def test_a_job_deleted_long_ago_that_ran_reads_as_deleted_with_the_mark_its_runs_kept(
    bench: ChatBench,
) -> None:
    name = ThingName("job", "notes")
    for was_kept in ((False, False), (True, False)):
        reader = jobs_reader(bench)
        for day, kept_here in enumerate(was_kept, start=1):
            ran = dataclasses.replace(
                job("notes"), channel="terminal", kept_here=kept_here
            )
            row = dataclasses.replace(
                row_of(),
                key=f"notes@2026-11-0{day}T07:30:00Z",
                job_id="notes",
                due_at=f"2026-11-0{day}T07:30:00.000Z",
                job_json=job_json(ran),
            )
            assert run(reader.ledger.record_tick((row,), {}, ())) is None
        assert read(reader, name) == Deleted(name, kept_here=any(was_kept))


@pytest.mark.parametrize("kept_here", [True, False])
def test_a_removed_job_reads_as_deleted_with_the_mark_it_had(
    bench: ChatBench, kept_here: bool
) -> None:
    notes = dataclasses.replace(job("notes"), channel="terminal", kept_here=kept_here)
    reader = jobs_reader(bench, notes)
    removal = ActChange(remove_job=JobRemoval("notes", YOU))
    act = SavedAct("req-1", "job.remove", "a" * 64, {}, "2026-11-26T07:35:12.345Z")
    assert not isinstance(run(bench.acts.save(act, removal)), Failure)
    name = ThingName("job", "notes")
    assert read(reader, name) == Deleted(name, kept_here)


def test_a_job_deleted_long_ago_that_never_ran_reads_as_kept(
    bench: ChatBench,
) -> None:
    # Only its changes are left, and they don't say whether it was kept here.
    name = ThingName("job", "notes")
    line = ThingChange(name, "deleted", "2026-11-26T07:35:12.345Z", YOU, None, None)
    assert not isinstance(
        run(bench.acts.save(None, ActChange(changes=(line,)))), Failure
    )
    assert read(jobs_reader(bench), name) == Deleted(name, kept_here=True)


def test_a_fact_reads_until_you_forget_it() -> None:
    name = ThingName("fact", FACT)
    store = InMemoryMemoryStore()
    reader = FactReader(store)
    assert read(reader, name) is None
    held = by_command(
        FACT,
        "The shop closes at six.",
        kept_here=True,
        tainted=True,
        status="quarantined",
    )
    assert run(store.put(held, YOU)) is None
    assert read(reader, name) == Thing(
        name, held.text, kept_here=True, outside=True, version=held.changed_at
    )
    gone = dataclasses.replace(held, status="rejected", reason="you_said_no")
    assert run(store.change(held, gone, YOU)) is None
    assert read(reader, name) == Deleted(name, kept_here=True)


def test_a_skill_reads_from_the_version_in_use(tmp_path: Path) -> None:
    configs, rollout = (
        InMemoryConfigStore(lambda _record: None),
        InMemoryRolloutLedger(),
    )
    reader = SkillReader(configs, rollout)
    name = ThingName("skill", "tidy")
    plain = made_up_record(tmp_path)
    assert read(reader, name) is None
    previous = None
    for record, expected in (
        (with_skill(plain, "tidy"), Thing),
        (plain, Deleted),
    ):
        config = run(configs.put(record))
        assert isinstance(config, str), config
        assert run(rollout.append(override(config, previous))) is None
        previous = config
        found = read(reader, name)
        assert isinstance(found, expected), found
        assert not found.kept_here
        if isinstance(found, Thing):
            files = with_skill(plain, "tidy")["skills"]["tidy"]["files"]  # type: ignore[index]
            assert found.version == skill_rev(files["SKILL.md"])  # type: ignore[index]


def test_a_folder_is_titled_by_its_name(bench: ChatBench) -> None:
    row = FolderRow("f-1", "Garden", "2026-11-26T07:35:12.345Z")
    assert isinstance(run(bench.acts.save(None, ActChange(folders=(row,)))), int)
    reader = FolderReader(
        SqliteFolderStore(bench.connection), SqliteDeletedStore(bench.connection)
    )
    name = ThingName("folder", "f-1")
    assert read(reader, name) == Thing(name, "Garden", False, False, None)
    assert read(reader, ThingName("folder", "f-2")) is None
    removed = ThingChange(
        name, "deleted", row.created_at, ByYou("mac"), {"name": "Garden"}, None
    )
    change = ActChange(set_aside=(deleted_folder("f-1"),), changes=(removed,))
    assert isinstance(run(bench.acts.save(None, change)), int)
    assert read(reader, name) == Deleted(name, kept_here=False)


def test_an_account_reads_by_its_name_and_as_deleted_once_removed(
    tmp_path: Path,
) -> None:
    reader = AccountReader(str(tmp_path), str(tmp_path / "store"), limits(tmp_path))
    name = ThingName("account", "mail")
    assert read(reader, name) is None
    add_mapping(str(tmp_path), "mail", b"v = 1\n")
    assert read(reader, name) == Thing(name, "Mail", False, False, None)
    row = AccountRow("mail", "mail", "Home", use="private")
    write_rows(str(tmp_path / "store"), [row])
    assert read(reader, name) == Thing(name, "Home", True, False, None)
    write_rows(str(tmp_path / "store"), [dataclasses.replace(row, removed=True)])
    assert read(reader, name) == Deleted(name, kept_here=True)
    rows_path(str(tmp_path / "store")).write_bytes(b"cut")
    assert isinstance(asyncio.run(reader(name)), Failure)
