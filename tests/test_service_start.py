"""The service's start, its polite stop, and its exit codes."""

import asyncio
import dataclasses
import logging
import os
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from lamplighter.adapters import ScriptedReply, SystemClock
from lamplighter.adapters.builtin_tools import closed_web
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.adapters.telegram.text import REPEAT_LINE
from lamplighter.app import service as service_module
from lamplighter.app.chat import Connectors, Tooling
from lamplighter.app.child_tools import OpenedChild
from lamplighter.app.config import Config, load_config
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE, write_heartbeat
from lamplighter.app.main import builtin_tooling
from lamplighter.app.owner import OWNER_FILE, Owner, write_owner
from lamplighter.app.safe_mode import STARTS_FILE
from lamplighter.app.service import (
    CANCEL_BOUND_S,
    EXIT_CRASH,
    EXIT_LOCK_HELD,
    EXIT_STORE,
    OFF_A_DAY,
    SENDER_BOUND_S,
    STOP_BOUND_S,
    run_service,
    serve,
)
from lamplighter.app.service_revision import (
    SERVICE_REVISION_FILE,
    service_revision,
    write_service_revision,
)
from lamplighter.app.shared_work_folder import SharedWorkFolder
from lamplighter.app.single_instance import lock_store
from lamplighter.app.ticker import SETTLED_S, TICK_S
from lamplighter.core.event_types import SESSION_STARTED
from lamplighter.core.harness_texts import EXPLORE_SYSTEM, READER_SYSTEM
from lamplighter.ports import (
    BlobStore,
    ChildStart,
    Failure,
    JsonObject,
    ModelRequest,
    Secret,
    TextPart,
    ToolCallPart,
)
from tests.fake_bot_api import OWNER_ID, MadeUpToken
from tests.model_by_request import assistant_turns
from tests.no_reader import only_reader
from tests.open_handles import handles_on
from tests.saved_notices import notices_in
from tests.service_kit import (
    PID,
    ZONE,
    Served,
    ended,
    in_use,
    place_of,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)
from tests.settings_text import with_browser
from tests.stub_tools import StubTools
from tests.test_service_run_config import every_event
from tests.waiting_clock import settle

AGAIN = f"{REPEAT_LINE}\nAnswer 1."


def starts_in(folder: Path) -> list[str]:
    path = folder / STARTS_FILE
    return path.read_text().splitlines() if path.exists() else []


async def answered_then_stopped(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    made.api.message("Hello.")
    await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
    stop_politely()
    return await ended(running)


async def ticked_then_stopped(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    await made.clock.advance(TICK_S)
    stop_politely()
    return await ended(running)


def test_a_message_on_telegram_is_answered_and_a_polite_stop_exits_0(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    assert asyncio.run(answered_then_stopped(made)) == 0
    assert len(made.model.requests) == 1
    # A polite stop outside safe mode empties the count of starts.
    assert starts_in(made.folder) == []
    # The revision it ran is left for `loop try` to read.
    assert service_revision(made.folder) == made.parts.code_revision


def test_a_stop_closes_every_handle_the_tools_held_on_the_work_folder(
    short_tmp: Path,
) -> None:
    # The real tools of each config, as `main` builds them, which hold the
    # work folder open from the moment they are made.
    made = served(short_tmp)
    shared = SharedWorkFolder(made.config.tools.work_dir)

    def tooling(config: Config, blobs: BlobStore) -> Tooling:
        return builtin_tooling(config, SystemClock(), closed_web(), shared)(blobs)

    parts = dataclasses.replace(made.parts, tooling=tooling, private_tooling=tooling)
    work = Path(made.config.tools.work_dir)
    held: list[int] = []

    async def answered_then_stopped() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        held.append(handles_on(work))
        stop_politely()
        return await ended(running)

    assert asyncio.run(answered_then_stopped()) == 0
    assert held == [1]
    assert handles_on(work) == 0


def test_a_revision_that_cannot_be_saved_exits_74_before_the_stores_open(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    (made.folder / SERVICE_REVISION_FILE).mkdir()

    def never_opened(folder: Path) -> Failure:
        raise AssertionError("the stores were opened")

    parts = dataclasses.replace(made.parts, open_stores=never_opened)
    assert serve(made.config, parts) == EXIT_STORE
    # The start was counted first, so a start that keeps failing here
    # still brings safe mode.
    assert [line.split(" ")[1] for line in starts_in(made.folder)] == [str(PID)]


def test_a_store_another_process_holds_exits_75_and_is_not_counted(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    held = lock_store(made.folder)
    assert held is not None
    # The service that holds the store started on its own revision.
    assert write_service_revision(made.folder, "9" * 40) is None
    try:
        assert asyncio.run(run_service(made.config, made.parts)) == EXIT_LOCK_HELD
    finally:
        os.close(held)
    assert starts_in(made.folder) == []
    assert service_revision(made.folder) == "9" * 40
    assert made.api.calls == []


def test_a_store_that_does_not_open_exits_74_and_counts_as_a_crash(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    failure = Failure(kind="unavailable", effect="none", message="no", source="t")

    def not_opened(folder: Path) -> Failure:
        return failure

    parts = dataclasses.replace(made.parts, open_stores=not_opened)
    assert serve(made.config, parts) == EXIT_STORE
    assert [line.split(" ")[1] for line in starts_in(made.folder)] == [str(PID)]


def test_an_exception_exits_70_and_the_next_start_carries_on(short_tmp: Path) -> None:
    made = served(short_tmp)

    def broken(token: Secret, user_id: int, zone: ZoneInfo) -> TelegramChannel:
        raise RuntimeError("a bug")

    assert serve(made.config, dataclasses.replace(made.parts, telegram=broken)) == (
        EXIT_CRASH
    )
    assert asyncio.run(answered_then_stopped(made)) == 0
    assert len(made.model.requests) == 1


def test_a_reply_cut_off_in_its_send_is_sent_again_by_the_first_round(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> None:
        # The first start is cut off, as a kill would, while the reply is
        # being sent, so the outbox has it as begun and not sent.
        made.api.hang("sendMessage", 0)
        first = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(made.api.calls_of("sendMessage")), "try to send")
        first.cancel()
        await asyncio.wait([first])
        second = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(sent_starting(made.api, AGAIN)), "send again")
        stop_politely()
        assert await ended(second) == 0

    made = served(short_tmp)
    asyncio.run(scene(made))
    assert len(made.model.requests) == 1
    assert len(sent_starting(made.api, AGAIN)) == 1


def test_a_message_saved_before_a_kill_is_answered_after_the_next_start(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> None:
        # The first start is killed during the model call.
        first = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        # Cut off as a kill would.
        first.cancel()
        await asyncio.wait([first])
        made.model.release()
        second = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        stop_politely()
        assert await ended(second) == 0

    made = served(short_tmp, held=True)
    asyncio.run(scene(made))
    assert len(sent_starting(made.api, "Answer 1.")) == 1


def test_a_polite_stop_during_a_model_call_ends_it_and_exits_0(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "call the model")
        stop_politely()
        return await ended(running)

    made = served(short_tmp, held=True)
    assert asyncio.run(scene(made)) == 0
    assert made.clock.seconds < STOP_BOUND_S
    assert starts_in(made.folder) == []


def test_the_stop_gives_the_sender_five_seconds_for_its_send(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        made.api.hang("sendMessage", 0)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(made.api.calls_of("sendMessage")), "send")
        stop_politely()
        await settle()
        assert not running.done()
        await made.clock.advance(SENDER_BOUND_S)
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0


def test_a_store_that_fails_while_up_exits_74(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: made.inboxes != [], "open its stores")
        made.inboxes[0].failing = True
        made.api.message("Hello.")
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == EXIT_STORE
    assert made.model.begun == 0


def test_a_heartbeat_more_than_a_day_old_is_told_once_on_the_mac(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[int, int]:
        first = await answered_then_stopped(made)
        # A start again that measures the same time off, as after a kill
        # before the first heartbeat, tells nothing new.
        assert write_heartbeat(made.folder, off) is None
        return first, await ticked_then_stopped(made)

    made = served(short_tmp)
    off = made.clock.now() - timedelta(hours=25)
    assert write_heartbeat(made.folder, off) is None
    assert asyncio.run(scene(made)) == (0, 0)
    (notice,) = asyncio.run(notices_in(made))
    assert (notice.notice_kind, notice.text.text) == ("was_off", OFF_A_DAY)
    # It is no news to act on, so the phone gets no copy.
    assert (notice.needs_you, notice.to_phone) == (False, False)
    assert OFF_A_DAY not in made.api.sent_texts()


def test_a_long_time_off_is_not_told_with_no_phone_paired(short_tmp: Path) -> None:
    # The notice is of Telegram's messages lost, so with no Telegram it is
    # not told.
    made = served(short_tmp, paired=False)
    assert write_heartbeat(made.folder, made.clock.now() - timedelta(hours=25)) is None
    assert asyncio.run(ticked_then_stopped(made)) == 0
    assert asyncio.run(notices_in(made)) == []


def test_a_heartbeat_of_less_than_a_day_brings_none(short_tmp: Path) -> None:
    made = served(short_tmp)
    assert write_heartbeat(made.folder, made.clock.now() - timedelta(hours=23)) is None
    assert asyncio.run(answered_then_stopped(made)) == 0
    assert asyncio.run(notices_in(made)) == []


def test_with_no_owner_file_the_service_runs_without_telegram(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / HEARTBEAT_FILE).exists(), "tick")
        stop_politely()
        return await ended(running)

    made = served(short_tmp, paired=False)
    assert asyncio.run(scene(made)) == 0
    assert made.api.calls == []


@pytest.mark.parametrize(
    ("token", "why"),
    [
        (None, "its token could not be read."),
        (MadeUpToken("not-a-token"), "its token in the Keychain has the wrong form."),
    ],
)
def test_with_no_usable_token_the_service_runs_without_telegram_and_says_why(
    short_tmp: Path, caplog: pytest.LogCaptureFixture, token: Secret | None, why: str
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / HEARTBEAT_FILE).exists(), "tick")
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    made.parts = dataclasses.replace(made.parts, telegram_token=token)
    with caplog.at_level(logging.WARNING, logger="lamplighter.app.service"):
        assert asyncio.run(scene(made)) == 0
    assert made.api.calls == []
    assert f"Telegram is off: {why}" in caplog.messages


def test_an_owner_file_that_does_not_read_runs_without_telegram_and_says_why(
    short_tmp: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: (made.folder / HEARTBEAT_FILE).exists(), "tick")
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    # A paired phone, and one setting of the wrong kind.
    owner = made.folder / OWNER_FILE
    owner.write_text(
        f"v = 2\nnotices_to_phone = 1\n\n[phone]\ntelegram_user_id = {OWNER_ID}\n"
    )
    with caplog.at_level(logging.WARNING, logger="lamplighter.app.service"):
        assert asyncio.run(scene(made)) == 0
    assert made.api.calls == []
    assert any(
        line.startswith("The owner file is not used, so Telegram is off:")
        and "notices_to_phone" in line
        for line in caplog.messages
    )


def test_a_chat_from_the_phone_starts_in_your_default_mode(short_tmp: Path) -> None:
    made = served(short_tmp)
    owner = Owner(OWNER_ID, ZONE, default_mode="ask")
    assert write_owner(made.folder, owner) is None
    assert asyncio.run(answered_then_stopped(made)) == 0
    (first,) = [e for e in every_event(made.folder) if e.type == SESSION_STARTED]
    assert (first.payload["channel"], first.payload["mode"]) == ("telegram", "ask")


def test_ten_minutes_up_empties_the_count_of_starts(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: len(starts_in(made.folder)) == 1, "count its start")
        await made.clock.advance(SETTLED_S - TICK_S)
        assert len(starts_in(made.folder)) == 1
        await made.clock.advance(TICK_S)
        assert starts_in(made.folder) == []
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0


def test_status_on_telegram_gives_the_status_text(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Up since")), made.clock, "say"
        )
        stop_politely()
        return await ended(running)

    made = served(short_tmp)
    assert asyncio.run(scene(made)) == 0
    status = sent_starting(made.api, "Up since")[0].splitlines()
    assert status[1:] == [
        "Nothing is running.",
        "Today (UTC): $0.00 of $3.00, 1 of 100 runs.",
        "Heartbeat: not set up.",
    ]


def test_a_stop_past_its_bound_ends_the_commands_and_still_exits_0(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    free = asyncio.Event()
    reached = [False]
    cancels = [0]

    async def stubborn(request: httpx.Request) -> httpx.Response:
        # A send that does not end on a cancel, as a thread stuck in a write.
        if request.url.path.endswith("/sendMessage"):
            reached[0] = True
            while not free.is_set():
                try:
                    await free.wait()
                except asyncio.CancelledError:
                    cancels[0] += 1
        return await inner.handle_async_request(request)

    async def scene(made: Served) -> int:
        try:
            return await stopped_past_its_bound(made)
        finally:
            # Freed, so this test's own loop can end.
            free.set()

    async def stopped_past_its_bound(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        made.api.message("Hello.")
        await until(lambda: reached[0], "send")
        stop_politely()
        start = made.clock.seconds
        while not running.done():
            await made.clock.advance(1.0)
            assert made.clock.seconds - start < bound + 2 * CANCEL_BOUND_S
        assert cancels[0] > 0
        return await ended(running)

    # A bound shorter than the sender's own, so the stop goes past it.
    bound = SENDER_BOUND_S / 2
    monkeypatch.setattr(service_module, "STOP_BOUND_S", bound)
    made = served(short_tmp)
    inner = made.api.transport
    made.api.transport = httpx.MockTransport(stubborn)
    killed: list[str] = []
    plain = made.parts.tooling

    def tooling(each: Config, blobs: BlobStore) -> Tooling:
        connectors = Connectors(kill=lambda: killed.append("killed"))
        return dataclasses.replace(plain(each, blobs), connectors=connectors)

    made.parts = dataclasses.replace(made.parts, tooling=tooling)
    assert asyncio.run(scene(made)) == 0
    # A stop past its bound is still polite: the count of starts is emptied.
    assert starts_in(made.folder) == []
    # Its local connector programs are killed too, so their close is quick.
    assert killed == ["killed"]


def _explores(request: ModelRequest) -> ScriptedReply:
    # The parent starts one explorer, whose report the parent then answers with.
    turn = assistant_turns(request)
    if EXPLORE_SYSTEM in request.system:
        return ScriptedReply((TextPart(text="Found it."),), "end")
    if turn == 0:
        call = ToolCallPart(id="c1", name="explore", arguments={"task": "Look."})
        return ScriptedReply((call,), "tool_calls")
    return ScriptedReply((TextPart(text="Answer 1."),), "end")


def test_a_run_of_the_service_can_start_an_explorer(short_tmp: Path) -> None:
    made = served(short_tmp, _explores)
    assert asyncio.run(answered_then_stopped(made)) == 0
    children = [r for r in made.model.requests if EXPLORE_SYSTEM in r.system]
    assert len(children) == 1
    # The child's report reached the parent, so its tools were built.
    parent = made.model.requests[-1]
    assert "Found it." in str(parent.messages[-1])


def _reads_a_site(request: ModelRequest) -> ScriptedReply:
    # The parent starts one reader of the docs site, whose report it answers with.
    if READER_SYSTEM in request.system:
        return ScriptedReply((TextPart(text="Read it."),), "end")
    if assistant_turns(request) == 0:
        arguments: JsonObject = {"task": "Look.", "site": "docs"}
        call = ToolCallPart(id="c1", name="read_pages", arguments=arguments)
        return ScriptedReply((call,), "tool_calls")
    return ScriptedReply((TextPart(text="Answer 1."),), "end")


def test_a_run_of_the_service_can_start_a_reader_of_a_site(short_tmp: Path) -> None:
    starts: list[ChildStart] = []
    closed: list[str] = []

    async def close() -> None:
        closed.append("reader")

    async def reader(start: ChildStart) -> OpenedChild | Failure:
        starts.append(start)
        return OpenedChild(StubTools(made.clock), close)

    made = served(short_tmp, _reads_a_site)
    settings = short_tmp / "settings" / "browser.toml"
    settings.parent.mkdir()
    settings.write_text(with_browser())
    made.config = dataclasses.replace(
        made.config, browser=load_config(settings).browser
    )
    made.parts = dataclasses.replace(
        made.parts,
        reader=only_reader(reader),
        rollout=in_use(made.config),
        place=place_of(made.config),
    )
    assert asyncio.run(answered_then_stopped(made)) == 0
    # The reader was built for the site its parent named, and its report
    # reached the parent.
    assert [start.settings["site"] for start in starts] == ["docs"]
    assert closed == ["reader"]
    parent = made.model.requests[-1]
    assert "Read it." in str(parent.messages[-1])
