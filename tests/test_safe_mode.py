"""The count of recent starts, and when it puts the service in safe mode."""

import asyncio
import dataclasses
import hashlib
import json
import stat
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.socket_terminal import SOCKET_FILE, VERSION
from lamplighter.adapters.sqlite import (
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
    open_database,
)
from lamplighter.app.heartbeat_file import HEARTBEAT_FILE, last_alive, write_heartbeat
from lamplighter.app.link_status import ask_status
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.safe_mode import (
    SAFE_NOTICE,
    STARTS_FILE,
    Start,
    clear_starts,
    count_start,
    is_safe,
    kept_starts,
    safe_notice,
)
from lamplighter.app.service import (
    LEFT_SAFE_MODE,
    SAFE_SENDER_WAIT_S,
    ServiceStores,
    run_service,
)
from lamplighter.app.terminal_link import other_version
from lamplighter.app.ticker import SETTLED_S, TICK_S
from lamplighter.core import SAFE_LINE
from lamplighter.core.event_types import READ_VERSION, SESSION_STARTED
from lamplighter.ports import Failure, InboxEntry, NewEvent, Outbound, utc_text
from tests.fake_bot_api import OWNER_ID
from tests.fake_clock import START
from tests.link.test_tell import MADE_UP_FAILURE, FailingActs
from tests.saved_notices import notices_in
from tests.service_kit import (
    ZONE,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)

# Whole milliseconds, as the file keeps them.
NOW = START.replace(microsecond=345_000)


def ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def starts(*minutes_ago: float) -> list[Start]:
    return [Start(ago(minutes), 100 + n) for n, minutes in enumerate(minutes_ago)]


def line(at: datetime, pid: int = 42) -> bytes:
    return f"{utc_text(at)} {pid}".encode("ascii")


@pytest.mark.parametrize(
    ("earlier", "safe"),
    [
        ((), False),
        ((1, 2), False),
        ((1, 2, 9.9), True),
        ((1, 2, 10.5), False),
        ((0, 0, 0), True),
        ((15, 25, 35, 45), False),
        ((15, 25, 35, 45, 55), True),
    ],
)
def test_three_starts_in_ten_minutes_or_five_in_an_hour_is_safe_mode(
    earlier: tuple[float, ...], safe: bool
) -> None:
    assert is_safe(starts(*earlier), NOW) is safe


def test_only_the_starts_of_the_last_hour_are_kept() -> None:
    lines = [line(ago(61)), line(ago(59), 7), line(NOW, 8), line(ago(-1))]
    assert kept_starts(lines, NOW) == [Start(ago(59), 7), Start(NOW, 8)]


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"not a start",
        line(NOW) + b" 9",
        f"{utc_text(NOW)} -4".encode(),
        f"{utc_text(NOW)} 0".encode(),
        f"{utc_text(NOW)} x".encode(),
        f"{NOW.isoformat()} 42".encode(),
        "2026-11-26T07:35:12.345Z ٤٢".encode(),
        b"\xff\xfe 42",
    ],
)
def test_a_line_that_does_not_read_is_dropped(bad: bytes) -> None:
    assert kept_starts([bad, line(NOW)], NOW) == [Start(NOW, 42)]


def test_a_start_is_added_to_the_file_and_the_old_ones_trimmed(tmp_path: Path) -> None:
    (tmp_path / STARTS_FILE).write_bytes(
        b"\n".join([line(ago(90), 5), b"junk", line(ago(3), 6)]) + b"\n"
    )
    assert count_start(tmp_path, NOW, 77) is False
    path = tmp_path / STARTS_FILE
    assert path.read_bytes() == line(ago(3), 6) + b"\n" + line(NOW, 77) + b"\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not (tmp_path / f"{STARTS_FILE}.new").exists()


def test_the_third_start_in_ten_minutes_is_safe_and_the_first_two_are_not(
    tmp_path: Path,
) -> None:
    assert count_start(tmp_path, ago(4), 1) is False
    assert count_start(tmp_path, ago(2), 2) is False
    assert count_start(tmp_path, ago(1), 3) is False
    assert count_start(tmp_path, NOW, 4) is True


def test_emptied_the_count_starts_again(tmp_path: Path) -> None:
    for n in range(5):
        count_start(tmp_path, ago(4 - n), n + 1)
    assert clear_starts(tmp_path) is None
    assert (tmp_path / STARTS_FILE).read_bytes() == b""
    assert count_start(tmp_path, NOW, 9) is False


def test_a_folder_that_cannot_be_written_gives_a_failure(tmp_path: Path) -> None:
    gone = tmp_path / "missing"
    counted = count_start(gone, NOW, 1)
    assert isinstance(counted, Failure)
    assert counted.kind == "unavailable"
    cleared = clear_starts(gone)
    assert isinstance(cleared, Failure)


def test_the_heartbeat_file_gives_back_the_time_written(tmp_path: Path) -> None:
    assert last_alive(tmp_path) is None
    assert write_heartbeat(tmp_path, NOW) is None
    alive = last_alive(tmp_path)
    assert alive is not None
    assert utc_text(alive) == utc_text(NOW)
    assert stat.S_IMODE((tmp_path / HEARTBEAT_FILE).stat().st_mode) == 0o600


def test_a_heartbeat_file_that_does_not_read_is_none(tmp_path: Path) -> None:
    (tmp_path / HEARTBEAT_FILE).write_bytes(b"yesterday")
    assert last_alive(tmp_path) is None
    (tmp_path / HEARTBEAT_FILE).write_bytes(b"\xff")
    assert last_alive(tmp_path) is None


def test_a_heartbeat_that_cannot_be_saved_gives_a_failure(tmp_path: Path) -> None:
    saved = write_heartbeat(tmp_path / "missing", NOW)
    assert isinstance(saved, Failure)
    assert saved.effect == "unknown"


def safe_start(short_tmp: Path) -> Served:
    """A service whose store has three starts in the last ten minutes."""
    made = served(short_tmp)
    for minutes in (8, 5, 2):
        counted = count_start(
            made.folder, made.clock.now() - timedelta(minutes=minutes), 7
        )
        assert counted is False
    return made


def test_a_start_after_three_crashes_runs_nothing_and_says_so(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: SAFE_NOTICE in made.api.sent_texts(), "say safe mode")
        made.api.message("Hello.")
        await until_in_time(
            lambda: made.api.sent_texts().count(SAFE_NOTICE) == 2,
            made.clock,
            "answer the message",
        )
        made.api.message("/status")
        await until_in_time(
            lambda: bool(sent_starting(made.api, SAFE_LINE)), made.clock, "answer"
        )
        stop_politely()
        return await ended(running)

    made = safe_start(short_tmp)
    assert asyncio.run(scene(made)) == 0
    # The message is saved for later, and no model is called.
    assert made.model.begun == 0
    assert [row.inbound.text for row in asyncio.run(pending(made))] == ["Hello."]
    # The notice once at the start, then once for the message.
    assert made.api.sent_texts().count(SAFE_NOTICE) == 2
    # A polite stop in safe mode leaves the count, so the next start is
    # in safe mode too, until you resume.
    assert len((made.folder / STARTS_FILE).read_text().splitlines()) == 4


def test_safe_mode_keeps_the_count_after_ten_minutes(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: SAFE_NOTICE in made.api.sent_texts(), "say safe mode")
        await made.clock.advance(SETTLED_S + TICK_S)
        stop_politely()
        return await ended(running)

    made = safe_start(short_tmp)
    assert asyncio.run(scene(made)) == 0
    assert len((made.folder / STARTS_FILE).read_text().splitlines()) == 4
    # The ticker still writes the heartbeat.
    assert last_alive(made.folder) is not None


async def pending(made: Served) -> tuple[InboxEntry, ...]:
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure)
    try:
        rows = await SqliteInbox(connection, 100_000).pending()
    finally:
        connection.close()
    assert not isinstance(rows, Failure)
    return rows


def test_the_trial_s_safe_mode_says_how_to_resume_the_trial() -> None:
    assert (
        safe_notice("main")
        == SAFE_NOTICE
        == (
            "The service crashed again and again, so it is in safe mode. It runs"
            " nothing until you type lamplighter service resume on the Mac. Its log"
            " is ~/Library/Logs/Lamplighter/service.log."
        )
    )
    assert safe_notice("trial") == (
        "The service crashed again and again, so it is in safe mode. It runs"
        " nothing until you type lamplighter --config"
        " ~/lamplighter-service/trial.toml service resume on the Mac. Its log"
        " is ~/Library/Logs/Lamplighter/trial/service.log."
    )


def test_the_trial_in_safe_mode_sends_the_trial_s_notice(short_tmp: Path) -> None:
    made = safe_start(short_tmp)
    service = dataclasses.replace(made.config.service, instance="trial")
    config = dataclasses.replace(made.config, service=service)
    notice = safe_notice("trial")

    hello = {"v": VERSION, "type": "hello", "session": None, "private": False}
    old = {"v": 0, "type": "holders"}
    answered: list[object] = []

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(config, made.parts))
        await until(lambda: notice in made.api.sent_texts(), "say safe mode")
        made.api.message("Hello.")
        await until_in_time(
            lambda: made.api.sent_texts().count(notice) == 2,
            made.clock,
            "answer the message",
        )
        for frame in (hello, old):
            answered.append(await _answer(made.folder / SOCKET_FILE, frame))
        answered.append(await ask_status(made.folder / SOCKET_FILE))
        stop_politely()
        return await ended(running)

    assert asyncio.run(scene()) == 0
    assert SAFE_NOTICE not in made.api.sent_texts()
    assert answered == [
        {"type": "refused", "text": notice},
        {"type": "refused", "text": other_version("trial")},
        answered[-1],
    ]
    # The status is given in safe mode too, over the owner link.
    status = answered[-1]
    assert isinstance(status, str) and status.startswith(SAFE_LINE), status


async def _answer(path: Path, frame: Mapping[str, object]) -> object:
    # One frame to the service's socket, and its first answer.
    reader, writer = await asyncio.open_unix_connection(path)
    try:
        writer.write(json.dumps(frame).encode() + b"\n")
        await writer.drain()
        return json.loads(await reader.readuntil(b"\n"))
    finally:
        writer.close()
        await writer.wait_closed()


def test_safe_mode_is_told_once_a_stretch_and_its_end_on_the_mac(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[int, int, int]:
        first = await _safe_until_told(made)
        # A start again in safe mode is the same stretch.
        again = await _ticked_then_stopped(made)
        assert clear_starts(made.folder) is None
        return first, again, await _until_sent(made, LEFT_SAFE_MODE)

    made = safe_start(short_tmp)
    assert asyncio.run(scene(made)) == (0, 0, 0)
    left, found = asyncio.run(notices_in(made))
    assert (found.notice_kind, found.text.text) == ("safe_mode", SAFE_NOTICE)
    assert (found.needs_you, found.to_phone) == (True, True)
    assert (left.notice_kind, left.text.text) == ("safe_mode", LEFT_SAFE_MODE)
    # The end follows its beginning to the phone, so no stale word of safe
    # mode is left there.
    assert (left.needs_you, left.to_phone) == (False, True)
    assert made.api.sent_texts() == [SAFE_NOTICE, LEFT_SAFE_MODE]


def test_with_copies_to_the_phone_off_safe_mode_is_told_on_the_mac_alone(
    short_tmp: Path,
) -> None:
    made = safe_start(short_tmp)
    quiet = Owner(OWNER_ID, ZONE, notices_to_phone=False)
    assert write_owner(made.folder, quiet) is None
    assert asyncio.run(_ticked_then_stopped(made)) == 0
    (found,) = asyncio.run(notices_in(made))
    assert (found.notice_kind, found.needs_you, found.to_phone) == (
        "safe_mode",
        True,
        False,
    )
    assert made.api.sent_texts() == []


def test_safe_mode_sends_its_notice_and_leaves_a_chat_s_reply_waiting(
    short_tmp: Path,
) -> None:
    made = safe_start(short_tmp)
    waiting = asyncio.run(_reply_waiting(made))
    assert asyncio.run(_safe_until_told(made)) == 0
    assert made.api.sent_texts() == [SAFE_NOTICE]
    assert asyncio.run(_state_of(made, waiting)) == "pending"


def test_safe_mode_sends_its_notice_straight_when_it_cannot_be_saved(
    short_tmp: Path,
) -> None:
    made = safe_start(short_tmp)
    made.parts = dataclasses.replace(
        made.parts, open_stores=_failing(made.parts.open_stores, _no_acts)
    )
    assert asyncio.run(_answered_in_safe_mode(made)) == 0
    # Sent straight at the start, then as the answer to your message.
    assert made.api.sent_texts() == [SAFE_NOTICE, SAFE_NOTICE]
    assert [row.inbound.text for row in asyncio.run(pending(made))] == ["Hello."]
    assert asyncio.run(notices_in(made)) == []


def test_safe_mode_takes_messages_while_its_sender_meets_a_failing_store(
    short_tmp: Path,
) -> None:
    made = safe_start(short_tmp)
    made.parts = dataclasses.replace(
        made.parts, open_stores=_failing(made.parts.open_stores, _no_due_rows)
    )
    assert asyncio.run(_answered_in_safe_mode(made)) == 0
    # The notice is saved, but its phone copy waits for an outbox that
    # answers: only the safe intake's answer reached you.
    assert made.api.sent_texts() == [SAFE_NOTICE]
    assert [row.inbound.text for row in asyncio.run(pending(made))] == ["Hello."]
    assert [n.notice_kind for n in asyncio.run(notices_in(made))] == ["safe_mode"]


def test_safe_mode_s_sender_tries_again_after_a_store_failed_it(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await made.clock.advance(TICK_S)
        assert made.api.sent_texts() == []
        down[0] = False
        # Past the sender's rest, the phone copy goes.
        await until_in_time(
            lambda: SAFE_NOTICE in made.api.sent_texts(), made.clock, "tell"
        )
        stop_politely()
        return await ended(running)

    down = [True]
    made = safe_start(short_tmp)
    made.parts = dataclasses.replace(
        made.parts, open_stores=_failing(made.parts.open_stores, _due_while(down))
    )
    assert asyncio.run(scene(made)) == 0
    assert made.api.sent_texts() == [SAFE_NOTICE]


def _due_while(down: list[bool]) -> Callable[[ServiceStores], ServiceStores]:
    def broken(stores: ServiceStores) -> ServiceStores:
        outbox = stores.stores.outbox
        real = outbox.due

        async def due() -> tuple[Outbound, ...] | Failure:
            return MADE_UP_FAILURE if down[0] else await real()

        setattr(outbox, "due", due)  # noqa: B010
        return stores

    return broken


async def _answered_in_safe_mode(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    # A minute passes, so a sender that rests after a failure is run again.
    await made.clock.advance(SAFE_SENDER_WAIT_S + TICK_S)
    made.api.message("Hello.")
    await until_in_time(
        lambda: SAFE_NOTICE in made.api.sent_texts()[-1:], made.clock, "answer"
    )
    stop_politely()
    return await ended(running)


def _failing(
    open_stores: Callable[[Path], ServiceStores | Failure],
    broken: Callable[[ServiceStores], ServiceStores],
) -> Callable[[Path], ServiceStores | Failure]:
    def opened(at: Path) -> ServiceStores | Failure:
        stores = open_stores(at)
        if isinstance(stores, Failure):
            return stores
        return broken(stores)

    return opened


def _no_acts(stores: ServiceStores) -> ServiceStores:
    return dataclasses.replace(stores, acts=FailingActs())


def _no_due_rows(stores: ServiceStores) -> ServiceStores:
    async def due() -> Failure:
        return MADE_UP_FAILURE

    # The one call the sender reads its rows with.
    setattr(stores.stores.outbox, "due", due)  # noqa: B010
    return stores


async def _safe_until_told(made: Served) -> int:
    return await _until_sent(made, SAFE_NOTICE)


async def _until_sent(made: Served, text: str) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    await until_in_time(lambda: text in made.api.sent_texts(), made.clock, "tell")
    stop_politely()
    return await ended(running)


async def _ticked_then_stopped(made: Served) -> int:
    running = asyncio.ensure_future(run_service(made.config, made.parts))
    await made.clock.advance(TICK_S)
    stop_politely()
    return await ended(running)


async def _reply_waiting(made: Served) -> Outbound:
    # A chat's reply that a kill left unsent, before safe mode began.
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    clock = SystemClock()
    log = SqliteEventLog(connection, {}, 200_000)
    started = NewEvent(
        SESSION_STARTED,
        READ_VERSION[SESSION_STARTED],
        {"channel": "telegram", "mode": None},
        utc_text(NOW),
    )
    assert not isinstance(await log.append("sess-chat", [started], 0), Failure)
    out_id = hashlib.sha256(b"a reply that waits").hexdigest()
    reply = Outbound(out_id, "sess-chat", "reply", "A reply that waits.")
    assert await SqliteOutbox(connection, clock, 200_000).enqueue(reply) is None
    connection.close()
    return reply


async def _state_of(made: Served, out: Outbound) -> str:
    connection = open_database(made.folder / "state.db", 5.0)
    assert not isinstance(connection, Failure), connection
    outbox = SqliteOutbox(connection, SystemClock(), 200_000)
    row = await outbox.row(out.out_id)
    connection.close()
    assert row is not None and not isinstance(row, Failure), row
    return row.state
