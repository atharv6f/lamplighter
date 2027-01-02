"""A job in the running service: claimed at its time, run, delivered and settled."""

import asyncio
import dataclasses
import hashlib
import json
import re
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import (
    FakeCheck,
    FakeSecrets,
    HeldCheck,
    ScriptedReply,
    ScriptedTool,
    ScriptedTools,
)
from lamplighter.adapters.builtin_tools import builtin_entries, loaded_skill
from lamplighter.adapters.sqlite import (
    SqliteEventLog,
    SqliteFilesKeptHere,
    SqliteJobLedger,
    SqliteJobStore,
    open_database,
    open_read_only,
)
from lamplighter.app.chat import Tooling, run_spec
from lamplighter.app.config import Config
from lamplighter.app.job_tools_parts import JobToolsParts, PageToKeep
from lamplighter.app.main import service_parts
from lamplighter.app.model_keys import held_keys
from lamplighter.app.own_files import ReadSkill
from lamplighter.app.read_chat import NO_SUCH_CHAT
from lamplighter.app.send_places import FindPlaces
from lamplighter.app.service import (
    ServiceStores,
    run_service,
    session_toolings,
    store_tools,
)
from lamplighter.app.skill_tools import SkillTools
from lamplighter.app.tool_folders import make_tool_folders
from lamplighter.core import UPCASTERS, GivesWay, GoesFirst, worker
from lamplighter.core.event_types import READ_VERSION, REPLY_READY, SESSION_STARTED
from lamplighter.core.model_called import NamedModel
from lamplighter.ports import (
    NOTHING_NEW,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    BlobStore,
    CheckOutcome,
    CheckRef,
    Event,
    Failure,
    JobStore,
    JsonObject,
    ModelRequest,
    NewEvent,
    OccurrenceRow,
    Plan,
    SavedJob,
    TextPart,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from scripts.made_up_jobs import write_jobs
from tests.any_page import any_page
from tests.any_skill import any_skill
from tests.builtin_kit import settings_for
from tests.fake_clock import FakeClock
from tests.kill_kit import TOLD_TIME
from tests.link.version_kit import version_stores
from tests.no_places import no_places
from tests.no_reader import no_reader
from tests.redaction_kit import NO_SECRETS
from tests.saved_jobs_kit import jobs_saved
from tests.service_kit import (
    USAGE,
    ZONE,
    Served,
    answers,
    deps_given,
    ended,
    place_of,
    sent_starting,
    served,
    service_config,
    stop_politely,
    until,
    until_in_time,
    wired_as_main,
)
from tests.skill_kit import Deleted
from tests.sqlite.helpers import opened
from tests.stub_tools import StubTools
from tests.tooling_kit import undoing_tooling_for
from tests.waiting_clock import settle

# Every five minutes, so one is due within minutes of the clock's start.
JOBS = (
    'zone = "UTC"\n[[jobs]]\nid = "notes"\nevery_minutes = 5\n'
    'brief = "Read my made-up notes."\n'
)


def ledger_rows(folder: Path) -> tuple[OccurrenceRow, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        found = asyncio.run(
            SqliteJobLedger(connection).rows("2000-01-01T00:00:00.000Z", 10)
        )
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def saved_jobs(folder: Path) -> tuple[SavedJob, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        found = asyncio.run(SqliteJobStore(connection).all())
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def claimed(folder: Path) -> bool:
    """Say whether the ledger has a row, read with SQL from inside a test's loop."""
    connection = open_read_only(folder / "state.db", 5.0)
    if isinstance(connection, Failure):
        return False
    try:
        rows = connection.execute("SELECT 1 FROM occurrences").fetchall()
    except sqlite3.OperationalError:
        # The service has not made its tables yet.
        return False
    finally:
        connection.close()
    return bool(rows)


def session_events(folder: Path, session_id: str) -> tuple[Event, ...]:
    connection = open_database(folder / "state.db", 5.0)
    assert isinstance(connection, sqlite3.Connection)
    try:
        log = SqliteEventLog(connection, UPCASTERS, 4_194_304)
        found = asyncio.run(log.read(session_id, 0))
    finally:
        connection.close()
    assert not isinstance(found, Failure), found
    return found


def test_a_job_runs_at_its_time_and_its_reply_reaches_telegram_stamped(
    short_tmp: Path,
) -> None:
    offered: list[tuple[str, ...]] = []

    def answered(request: ModelRequest) -> ScriptedReply:
        offered.append(tuple(spec.name for spec in request.tools))
        return answers(request)

    async def scene(made: Served) -> int:
        write_jobs(made.folder, JOBS)
        running = asyncio.ensure_future(run_service(made.config, made.parts))

        def settled() -> bool:
            return bool(sent_starting(made.api, "Answer 1.")) and made.model.begun > 0

        await until_in_time(settled, made.clock, "run the job")
        # A tick or two more, so the sent reply settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    made = wired_as_main(served(short_tmp, answered))
    assert asyncio.run(scene(made)) == 0
    # The service's runs may propose a job, and an ordinary one a skill, or
    # change one.
    assert all("change_skill" in names for names in offered)
    assert offered and all("propose_job" in names for names in offered)
    assert all("propose_skill" in names for names in offered)
    assert all({"search_chats", "read_chat"} <= set(names) for names in offered)
    assert all("make_artifact" in names for names in offered)
    # A job's run says how the job went, and what it said is kept with its end.
    assert all("end_job" in names for names in offered)
    # Chatham, the owner's zone, is 13 hours and 45 minutes ahead in summer.
    (reply,) = sent_starting(made.api, "Answer 1.")
    assert reply == "Answer 1.\n\n(job notes, due 9:25 PM)"
    (row,) = ledger_rows(made.folder)
    assert (row.key, row.state, row.mode) == (
        "notes@2026-11-26T07:40:00Z",
        "ok",
        "on_time",
    )
    # The run says a job started it, and its brief names the job.
    events = session_events(made.folder, row.session_id or "")
    (started,) = [e for e in events if e.type == RUN_STARTED]
    (brief,) = [e for e in events if e.type == USER_MESSAGE]
    assert started.payload["trigger"] == "job"
    assert brief.payload["job_id"] == "notes"
    assert str(brief.payload["text"]).endswith("\nRead my made-up notes.")
    # The model is told the time in the owner's zone.
    assert str(brief.payload["told_time"]).endswith(", 21:25, Pacific/Chatham")
    (end,) = [e for e in events if e.type == RUN_END]
    assert end.payload["job_ending"] == {
        "ending": "done",
        "headline": "Notes read",
        "user_must": "",
        "otherwise": "",
    }
    # The job stands as that run said, for its next run and its page.
    (saved,) = saved_jobs(made.folder)
    assert saved.standing is not None
    stands = saved.standing.headline, saved.standing.session_id
    assert stands == ("Notes read", row.session_id)


def test_the_service_answers_a_chat_while_a_job_s_call_is_out(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    given = deps_given(monkeypatch)

    async def scene(made: Served) -> int:
        write_jobs(made.folder, JOBS)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(lambda: made.model.begun == 1, made.clock, "run the job")
        made.api.message("Hello.")
        # The chat's call goes out with the job's still held. The clock moves
        # on, since it may have passed the end of a poll on the way to the
        # job, and the next poll then waits on the clock.
        await until_in_time(
            lambda: made.model.begun == 2, made.clock, "call the model for the chat"
        )
        made.model.release()
        await until_in_time(
            lambda: len(sent_starting(made.api, "Answer 1.")) == 2, made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene(served(short_tmp, held=True))) == 0
    # Both change the one work folder, so both take their turns in it.
    job, chat = given
    assert job.folder_turns is not None and job.folder_turns is chat.folder_turns
    # Both know which files a model on this Mac wrote.
    assert job.files_here is not None and job.files_here is chat.files_here
    # Both share the models of this Mac, where the chat goes first.
    assert isinstance(job.way, GivesWay) and isinstance(chat.way, GoesFirst)
    assert job.way.way is chat.way.way


def test_the_service_starts_by_noting_what_a_killed_command_had_changed(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    tools = made.config.tools
    make_tool_folders(tools)
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    before = SqliteFilesKeptHere(connection, tools.work_dir, tools.scratch_dir)
    assert isinstance(asyncio.run(before.begin("sess-kept")), int)
    (Path(tools.work_dir) / "half.md").write_text("made up")
    connection.close()

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    kept = open_read_only(made.folder / "state.db", 5.0)
    assert not isinstance(kept, Failure)
    assert kept.execute("SELECT * FROM commands_kept_here").fetchall() == []
    (path,) = kept.execute("SELECT path FROM files_kept_here").fetchone()
    assert path.endswith("/half.md")
    kept.close()


def test_a_job_waits_for_the_undos_a_kill_cut_off(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scene(made: Served) -> int:
        finished = asyncio.Event()

        async def undone(_: worker.Worker) -> None:
            await finished.wait()

        monkeypatch.setattr(worker.Worker, "undos_finished", undone)
        write_jobs(made.folder, JOBS)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until_in_time(lambda: claimed(made.folder), made.clock, "claim the job")
        await settle()
        assert made.model.begun == 0
        finished.set()
        await until(lambda: made.model.begun == 1, "run the job")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene(served(short_tmp))) == 0


SCRIPT = b"#!/bin/sh\nexit 1\n"


def by_attempt(request: ModelRequest) -> ScriptedReply:
    """Answer each attempt with its number, from the repair line it starts with.

    A repair's history starts at its own message, so that line is first,
    and the check's message follows it.
    """
    (first, *rest) = request.messages[0].parts
    text = TOLD_TIME.sub("", first.text) if isinstance(first, TextPart) else ""
    found = re.match(r"\[Repair (\d) of 2", text)
    if found is not None:
        told = rest[0].text if rest and isinstance(rest[0], TextPart) else ""
        assert json.loads(told)["from"] == "check"
    attempt = int(found.group(1)) if found else 0
    return ScriptedReply((TextPart(text=f"Answer {attempt + 1}."),), "end", USAGE)


def test_a_job_s_run_is_judged_by_the_check_it_names_as_claimed(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, by_attempt)
    # It fails every attempt, so the last repair's reply is sent with it.
    fails: dict[str, CheckOutcome] = {f"Answer {n}.": "fail" for n in (1, 2, 3)}
    held = HeldCheck(hashlib.sha256(SCRIPT).hexdigest(), fails)
    check = FakeCheck({"notes-tidy": held})
    built = made.parts.tooling

    def checking(each: Config, blobs: BlobStore) -> Tooling:
        return dataclasses.replace(built(each, blobs), check=check)

    parts = dataclasses.replace(made.parts, tooling=checking)

    async def scene() -> int:
        (made.folder / "checks").mkdir()
        (made.folder / "checks" / "notes-tidy.sh").write_bytes(SCRIPT)
        write_jobs(made.folder, JOBS + 'check = "notes-tidy"\n')
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 3.")), made.clock, "run it"
        )
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert [ref for ref, _ in check.calls] == [CheckRef("notes-tidy", held.hash)] * 3
    assert all(result.job_id == "notes" for _, result in check.calls)
    (reply,) = sent_starting(made.api, "Answer 3.")
    # The one reply that reaches you reports the two attempts it follows.
    assert reply == (
        "Answer 3.\n\n[Earlier attempts of this job:]"
        "\n[First attempt: fail. The reply was judged fail.]"
        "\n[Repair 1: fail. The reply was judged fail.]"
        "\n\n[Check failed, notes-tidy: The reply was judged fail.]"
        "\n\n(job notes, due 9:25 PM)"
    )


def test_a_job_whose_check_fails_once_is_repaired_and_only_the_repair_is_sent(
    short_tmp: Path,
) -> None:
    made = served(short_tmp, by_attempt)
    held = HeldCheck(hashlib.sha256(SCRIPT).hexdigest(), {"Answer 1.": "fail"})
    check = FakeCheck({"notes-tidy": held})
    built = made.parts.tooling

    def checking(each: Config, blobs: BlobStore) -> Tooling:
        return dataclasses.replace(built(each, blobs), check=check)

    parts = dataclasses.replace(made.parts, tooling=checking)

    async def scene() -> int:
        (made.folder / "checks").mkdir()
        (made.folder / "checks" / "notes-tidy.sh").write_bytes(SCRIPT)
        write_jobs(made.folder, JOBS + 'check = "notes-tidy"\n')
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 2.")), made.clock, "repair"
        )
        # A tick or two more, so the sent reply settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    # The failed attempt was held: its reply never reached Telegram, and
    # the repair's reply says what became of it.
    assert sent_starting(made.api, "Answer 1.") == []
    (reply,) = sent_starting(made.api, "Answer 2.")
    assert "\n\n[Earlier attempts of this job:]\n[First attempt: fail." in reply
    assert [result.attempt for _, result in check.calls] == [0, 1]
    (row,) = ledger_rows(made.folder)
    assert (row.state, row.reason) == ("ok", None)
    events = session_events(made.folder, row.session_id or "")
    started = [e.payload for e in events if e.type == RUN_STARTED]
    assert [(p["trigger"], p["attempt"]) for p in started] == [
        ("job", 0),
        ("repair", 1),
    ]


def test_a_job_whose_wake_test_finds_nothing_new_is_skipped_unseen(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    due = "2026-11-26T07:40:00.000Z"
    held = HeldCheck(hashlib.sha256(SCRIPT).hexdigest(), {}, {due: "nothing_new"})
    check = FakeCheck({"notes-new": held})
    built = made.parts.tooling

    def checking(each: Config, blobs: BlobStore) -> Tooling:
        return dataclasses.replace(built(each, blobs), check=check)

    parts = dataclasses.replace(made.parts, tooling=checking)

    async def scene() -> int:
        (made.folder / "checks").mkdir()
        (made.folder / "checks" / "notes-new.sh").write_bytes(SCRIPT)
        write_jobs(made.folder, JOBS + 'wake_test = "notes-new"\n')
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(lambda: bool(check.wake_calls), made.clock, "test it")
        # A tick or two more, so the turn's end settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (row,) = ledger_rows(made.folder)
    assert (row.key, row.state, row.reason) == (
        "notes@2026-11-26T07:40:00Z",
        "skipped",
        "nothing_new",
    )
    ((ref, job_id, due_at),) = check.wake_calls
    assert (ref, job_id, due_at) == (CheckRef("notes-new", held.hash), "notes", due)
    # No run started, so no model was asked and nothing was sent.
    events = session_events(made.folder, row.session_id or "")
    assert [event.type for event in events] == ["session_started", "wake_checked"]
    assert made.model.begun == 0
    assert sent_starting(made.api, "") == []


PAGE = "https://example.com/made-up-notes"
FETCH = ToolSpec(
    name="web_fetch",
    description="Fetch a made-up page.",
    arguments_schema={"type": "object", "properties": {"url": {"type": "string"}}},
)


def test_a_job_runs_when_its_page_is_new_and_not_again_for_the_same_page(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    fetched: list[str] = []

    async def fetch(arguments: JsonObject) -> ToolResult:
        fetched.append(str(arguments.get("url")))
        return ToolResult("URL: made-up\n\nTwo notes.", is_error=False, effect="none")

    built = made.parts.tooling

    def fetching(each: Config, blobs: BlobStore) -> Tooling:
        tools = ScriptedTools([ScriptedTool(FETCH, fetch)])
        return dataclasses.replace(built(each, blobs), tools=tools)

    parts = dataclasses.replace(made.parts, tooling=fetching)

    async def scene() -> int:
        write_jobs(made.folder, JOBS + f'wake_on_change = ["{PAGE}"]\n')
        running = asyncio.ensure_future(run_service(made.config, parts))
        # The first occurrence has no good run to compare with, so it runs;
        # the next, five minutes on, finds the same page and is skipped.
        await until_in_time(lambda: len(fetched) == 2, made.clock, "fetch twice")
        # A tick or two more, so the turn's end settles the occurrence.
        for _ in range(40):
            await made.clock.advance(1.0)
            await asyncio.sleep(0.002)
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert fetched == [PAGE, PAGE]
    assert len(sent_starting(made.api, "Answer 1.")) == 1
    skipped, ran = ledger_rows(made.folder)
    assert (ran.state, skipped.state, skipped.reason) == ("ok", "skipped", NOTHING_NEW)
    checks = [
        event.payload
        for row in (ran, skipped)
        for event in session_events(made.folder, row.session_id or "")
        if event.type == "wake_checked"
    ]
    assert [check["result"] for check in checks] == ["wake", "nothing_new"]
    assert checks[0]["pages"] == checks[1]["pages"]


# Once a day at 03:00 UTC, which is 16:45 in the owner's zone, so it does
# not come due while the test runs.
PRIVATE = (
    'zone = "UTC"\n[[jobs]]\nid = "diary"\ntimes = ["03:00"]\n'
    'brief = "Read my made-up diary."\nprivate = true\nchannel = "terminal"\n'
)


def test_the_status_on_your_phone_names_a_job_kept_here_as_any_other(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        write_jobs(made.folder, PRIVATE)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Up since")), made.clock, "say"
        )
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0
    status = sent_starting(made.api, "Up since")[0].splitlines()
    # You read it there, and no model does.
    assert status[2] == "Next: job diary at 4:45 PM Fri."


def _job_tool_given(folder: Path, paired: bool) -> tuple[JobStore, str | None, bool]:
    """Start the service, and return what its job tool was built from."""
    made = served(folder, paired=paired)
    given: list[tuple[JobStore, str | None, bool]] = []
    build = made.parts.job_tools

    def recorded(
        saved: JobStore,
        zone: Callable[[], str | None],
        phone: Callable[[], bool],
        accounts: Callable[[bool], Mapping[str, Sequence[str]]],
        skill_problem: Callable[[str, bool], Awaitable[str | Failure | None]],
        page_to_keep: PageToKeep,
        places: FindPlaces,
    ) -> ToolProvider:
        given.append((saved, zone(), phone()))
        return build(saved, zone, phone, accounts, skill_problem, page_to_keep, places)

    parts = dataclasses.replace(made.parts, job_tools=recorded)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        await until_in_time(lambda: bool(given), made.clock, "build its tools")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    (only,) = given
    return only


def test_the_job_tool_gets_the_store_s_jobs_your_zone_and_your_phone(
    short_tmp: Path,
) -> None:
    saved, zone, phone = _job_tool_given(short_tmp / "paired", paired=True)
    assert isinstance(saved, SqliteJobStore) and (zone, phone) == (ZONE, True)
    saved, zone, phone = _job_tool_given(short_tmp / "alone", paired=False)
    assert isinstance(saved, SqliteJobStore) and (zone, phone) == (None, False)


def test_main_builds_the_job_tool_on_the_store_with_the_run_limits(
    short_tmp: Path,
) -> None:
    config = service_config(short_tmp)
    built = service_parts(
        config,
        place_of(config),
        held_keys(),
        FakeSecrets({}),
        None,
        None,
        NO_SECRETS,
        FakeClock(),
        no_reader,
    )
    store = Path(config.store.dir)
    store.mkdir(parents=True, exist_ok=True)
    jobs = built.job_tools(
        SqliteJobStore(opened(store / "state.db")),
        lambda: "Pacific/Auckland",
        lambda: True,
        lambda kept_here: {"mail": ("mail__find",)},
        any_skill,
        any_page,
        no_places,
    )
    arguments: JsonObject = {
        "id": "made-up",
        "once": "2030-01-01 09:00",
        "brief": "Hi.",
        "accounts": ["mail"],
        "kept_here": False,
        "outside": False,
        "from_chat": "chat-1",
        "from_run": "run-1",
    }

    async def proposed(fields: JsonObject) -> object:
        plan = await jobs.plan("propose_job", fields)
        if not isinstance(plan, Plan):
            return plan
        return await jobs.apply("propose_job", fields, plan)

    over = {**arguments, "max_steps": 0}
    found = asyncio.run(proposed(over))
    assert isinstance(found, ToolResult) and "max_steps" in found.text
    found = asyncio.run(proposed(arguments))
    assert isinstance(found, ToolResult) and not found.is_error
    (job,) = jobs_saved(store)
    assert (job.id, job.zone) == ("made-up", "Pacific/Auckland")


async def no_models() -> tuple[NamedModel, ...]:
    """Give no model a job can be given."""
    return ()


async def never_here(model: str | None) -> bool:
    """Say that no model is on this Mac."""
    return False


def both_toolings(made: Served) -> tuple[ServiceStores, Tooling, Tooling]:
    """Open the service's stores and give them, with both kinds of session's tools."""
    assert make_tool_folders(made.config.tools) is None
    stores = made.parts.open_stores(made.folder)
    assert not isinstance(stores, Failure), stores
    on_jobs = JobToolsParts(
        folder=made.folder,
        saved=stores.saved_jobs,
        ledger=stores.jobs,
        log=stores.stores.log,
        clock=made.parts.clock,
        account_tools=lambda kept_here: {},
        skill_problem=any_skill,
        page_to_keep=any_page,
        places=no_places,
        asker="kept_run",
        starts_here=never_here,
        models=no_models,
        phone_paired=lambda: True,
    )
    skills = SkillTools(version_stores(made.folder), Deleted(), lambda: None)
    on_store = store_tools(
        made.parts,
        stores,
        lambda: "UTC",
        lambda: True,
        on_jobs,
        (skills,),
        lambda: ZoneInfo("UTC"),
        lambda: None,
    )
    blobs = stores.stores.blobs
    return stores, *session_toolings(made.parts, made.config, blobs, on_store)


class LoadsNothing(StubTools):
    """The made-up tools, with a `load_skill` that has no skill to load."""

    def __init__(self) -> None:
        super().__init__(FakeClock())

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the stub entries, and the one of `load_skill`."""
        built = builtin_entries(settings_for(Path("/made-up")), (), False)
        loads = [entry for entry in built if entry.spec.name == "load_skill"]
        return (*super().list_tools(), *loads)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Load nothing, and run the stubs as they are."""
        if name == "load_skill":
            return loaded_skill((), arguments)
        return await super().call(name, arguments, confirmed)


def test_only_a_session_kept_here_is_given_the_skills_kept_here(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    skill = ReadSkill("trips", "Trips.", "Pack.", (), (), "", kept_here=True)
    own = dataclasses.replace(made.config.own, skills=(skill,))
    made = dataclasses.replace(
        made,
        config=dataclasses.replace(made.config, own=own, stored_as="made-up"),
        parts=dataclasses.replace(
            made.parts,
            tooling=lambda each, blobs: undoing_tooling_for(each, LoadsNothing())(
                blobs
            ),
        ),
    )
    stores, ordinary, kept_here = both_toolings(made)
    for tooling, here in ((ordinary, False), (kept_here, True)):
        spec = run_spec(made.config, tooling, "", kept_here=here)
        assert ("trips" in "".join(spec.system_texts)) is here
        assert [each.name for each in spec.skills] == (["trips"] if here else [])
    found = asyncio.run(kept_here.tools.call("load_skill", {"name": "trips"}))
    assert isinstance(found, ToolResult) and "Pack." in found.text
    found = asyncio.run(ordinary.tools.call("load_skill", {"name": "trips"}))
    assert isinstance(found, ToolResult) and "Pack." not in found.text
    stores.connection.close()


def test_a_session_kept_here_has_every_tool_the_others_have(
    short_tmp: Path,
) -> None:
    stores, ordinary, kept_here = both_toolings(served(short_tmp))
    stores.connection.close()

    def names(tooling: Tooling) -> set[str]:
        return {entry.spec.name for entry in tooling.tools.list_tools()}

    assert {"propose_job", "propose_skill", "change_skill"} <= names(ordinary)
    assert names(kept_here) == names(ordinary)


def test_only_a_kept_session_finds_what_a_kept_chat_holds(
    short_tmp: Path,
) -> None:
    stores, ordinary, kept_here = both_toolings(served(short_tmp))
    at = "2026-11-26T07:35:12.000Z"

    async def found(tooling: Tooling) -> str:
        got = await tooling.tools.call("search_chats", {"words": "lamp"})
        assert isinstance(got, ToolResult), got
        return got.text

    async def scene() -> tuple[str, str]:
        for session, text, is_kept in (
            ("sess-a", "The lamp is in the hall.", False),
            ("sess-b", "The lamp cost a made-up 40.", True),
        ):
            started = READ_VERSION[RUN_STARTED]
            reply = {"text": text, "kind": "reply", "held": False}
            batch = (
                NewEvent(REPLY_READY, READ_VERSION[REPLY_READY], reply, at),
                NewEvent(RUN_STARTED, started, {"kept_here": is_kept}, at),
            )
            saved = await stores.stores.log.append(session, batch, 0)
            assert not isinstance(saved, Failure), saved
        return await found(ordinary), await found(kept_here)

    seen_by_ordinary, seen_by_kept = asyncio.run(scene())
    stores.connection.close()
    assert "in the hall" in seen_by_ordinary and "in the hall" in seen_by_kept
    assert "made-up 40" not in seen_by_ordinary
    assert "made-up 40" in seen_by_kept


def test_only_a_kept_session_reads_a_kept_chat(short_tmp: Path) -> None:
    opened, ordinary, kept_here = both_toolings(served(short_tmp))
    at = "2026-11-26T07:35:12.000Z"
    place: JsonObject = {"channel": "mac", "conversation": "sess-b", "mode": "auto"}
    begun = [
        NewEvent(kind, READ_VERSION[kind], payload, at)
        for kind, payload in (
            (SESSION_STARTED, place),
            (RUN_STARTED, {"kept_here": True}),
        )
    ]

    async def read(tooling: Tooling) -> str:
        got = await tooling.tools.call("read_chat", {"chat": "sess-b"})
        assert isinstance(got, ToolResult), got
        return got.text

    async def scene() -> tuple[str, str]:
        saved = await opened.stores.log.append("sess-b", begun, 0)
        assert not isinstance(saved, Failure), saved
        return await read(ordinary), await read(kept_here)

    read_by_ordinary, read_by_kept = asyncio.run(scene())
    opened.connection.close()
    assert read_by_ordinary == NO_SUCH_CHAT
    assert read_by_kept == "The chat has 0 finished turns."
