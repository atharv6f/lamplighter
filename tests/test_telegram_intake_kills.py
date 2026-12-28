"""The intake of Telegram killed at random: no message is lost, none saved twice.

Each run queues random messages and presses on the fake Bot API, then runs
the intake on the real SQLite stores of a temporary file, killing it after
a random step of "A message from Telegram": an image kept, the update read,
the current session saved, the inbox row saved, the stop flag raised, the ack, and the
poll that confirms with Telegram. A kill loses all that was in memory,
the place in Telegram's queue included, as a killed process does.
"""

import asyncio
import random
from collections import Counter
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters.fake_images import FakeImagePreparer
from lamplighter.adapters.in_memory import InMemoryBlobStore, InMemoryEventLog
from lamplighter.adapters.sqlite import (
    SqliteConversations,
    SqliteInbox,
    SqliteOutbox,
    open_database,
)
from lamplighter.adapters.telegram import TelegramChannel
from lamplighter.core.conversation_routing import RouteDeps
from lamplighter.core.intake import ChatIntake, run_chat_intake
from lamplighter.core.kept_image import keep_image
from lamplighter.core.running_sessions import RunningSessions
from lamplighter.core.session_roots import SessionRoots
from lamplighter.ports import (
    MOST_PREPARED_BYTES,
    Accepted,
    ApprovalAsk,
    BlobHandle,
    Capabilities,
    DeliveryReceipt,
    Failure,
    Inbound,
    Outbound,
    out_id_for,
    session_id_for,
)
from tests.fake_bot_api import (
    OWNER_ID,
    STRANGER_ID,
    Drained,
    FakeBotApi,
    MadeUpToken,
)
from tests.fake_clock import FakeClock
from tests.no_local_main import starts_elsewhere
from tests.no_pairing import no_pairing

MOST_LIVES = 200
QUESTION_SESSION = "sess-question"
KNOWN = "0123456789abcdef"
UNKNOWN = "fedcba9876543210"


class Kill(Exception):
    """The process ends here."""


@dataclass
class Killer:
    """Counts the steps of one life and ends it at the chosen one."""

    left: int | None
    steps: Counter[str] = field(default_factory=lambda: Counter[str]())

    def step(self, name: str) -> None:
        self.steps[name] += 1
        if self.left is None:
            return
        self.left -= 1
        if self.left == 0:
            raise Kill(name)


class KilledChannel:
    """The Telegram channel, with a step after each update read and each ack."""

    def __init__(self, inner: TelegramChannel, killer: Killer) -> None:
        self._inner = inner
        self._killer = killer

    @property
    def capabilities(self) -> Capabilities:
        return self._inner.capabilities

    async def receive(self) -> AsyncGenerator[Inbound]:
        async for inbound in self._inner.receive():
            self._killer.step("read")
            yield inbound

    async def ack(self, native_id: str) -> None:
        await self._inner.ack(native_id)
        self._killer.step("ack")

    async def send(self, out: Outbound) -> DeliveryReceipt | Failure:
        return await self._inner.send(out)

    async def show_progress(self, run_id: str, text: str) -> None:
        await self._inner.show_progress(run_id, text)


class KilledConversations(SqliteConversations):
    """Saves the current session, then takes a step."""

    killer: Killer

    async def set_current(
        self, channel: str, conversation: str, session_id: str
    ) -> None | Failure:
        saved = await super().set_current(channel, conversation, session_id)
        self.killer.step("current")
        return saved


class KilledInbox(SqliteInbox):
    """Saves a row, notes whether it was new, then takes a step."""

    killer: Killer
    news: Counter[str]

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        accepted = await super().accept(inbound)
        if isinstance(accepted, Accepted) and accepted.is_new:
            self.news[inbound.native_id] += 1
        self.killer.step("saved")
        return accepted


class KilledBlobs(InMemoryBlobStore):
    """Keeps an image's file, then takes a step. What it holds outlives the kill."""

    killer: Killer

    async def put(self, data: bytes, media_type: str) -> BlobHandle | Failure:
        handle = await super().put(data, media_type)
        self.killer.step("kept")
        return handle


class KilledRunning(RunningSessions):
    """Raises a stop flag, then takes a step."""

    def __init__(self, killer: Killer) -> None:
        super().__init__()
        self._killer = killer

    def ask_stop(self, session_id: str) -> None:
        super().ask_stop(session_id)
        self._killer.step("stop")


@dataclass(frozen=True)
class Plan:
    """What a run queued: each message to save, its session and its images."""

    sessions: dict[str, str]
    images: dict[str, int]


def queue_random(api: FakeBotApi, chance: random.Random) -> Plan:
    sessions: dict[str, str] = {}
    images: dict[str, int] = {}
    first: str | None = None
    mine: list[int] = []
    for _ in range(chance.randint(1, 14)):
        pick = chance.random()
        if pick < 0.1:
            api.message("Made-up stranger.", sender=STRANGER_ID)
            continue
        if pick < 0.15:
            api.message(None, sticker={"file_id": "made-up"})
            continue
        if pick < 0.25:
            api.press(f"n:{UNKNOWN}")
            continue
        if pick < 0.4:
            update = api.press(f"y:{KNOWN}")
            press_id = f"c:{update['callback_query']['id']}"
            sessions[press_id], images[press_id] = QUESTION_SESSION, 0
            continue
        count = chance.randint(1, 3) if pick > 0.8 else 0
        text = "/stop" if pick < 0.5 else f"Made-up note {pick:.3f}."
        if count:
            # More than one is an album, which comes as an update for each.
            album: dict[str, Any] = (
                {"media_group_id": f"album-{pick}"} if count > 1 else {}
            )
            update, *_ = [api.photo(text, **album) for _ in range(count)]
        elif mine and chance.random() < 0.3:
            replied = {
                "message_id": chance.choice(mine),
                "chat": {"id": OWNER_ID, "type": "private"},
            }
            update = api.message(text, reply_to_message=replied)
        else:
            update = api.message(text)
        message_id = update["message"]["message_id"]
        native_id = f"m:{OWNER_ID}:{message_id}"
        if first is None:
            first = session_id_for("telegram", native_id)
        sessions[native_id] = first
        images[native_id] = count
        mine.append(message_id)
    return Plan(sessions, images)


async def a_question_shown(database: Path, clock: FakeClock) -> None:
    connection = open_database(database, timeout_s=1)
    assert not isinstance(connection, Failure)
    ask = ApprovalAsk(
        approval_id=KNOWN,
        summary="Delete a made-up file?",
        code_reason=None,
        expires_at="2026-11-26T09:00:00.000Z",
    )
    out = Outbound(
        out_id=out_id_for(QUESTION_SESSION, 4),
        session_id=QUESTION_SESSION,
        kind="approval_request",
        text="Delete a made-up file?",
        approval=ask,
    )
    assert await SqliteOutbox(connection, clock, 20_000).enqueue(out) is None
    connection.close()


async def one_life(
    database: Path,
    api: FakeBotApi,
    killer: Killer,
    news: Counter[str],
    blobs: KilledBlobs,
) -> str | None:
    # Gives the step the life was killed after, or None when it took all.
    connection = open_database(database, timeout_s=1)
    assert not isinstance(connection, Failure)
    inbox = KilledInbox(connection, 20_000)
    inbox.killer, inbox.news = killer, news
    conversations = KilledConversations(connection)
    conversations.killer = killer
    blobs.killer = killer
    api.after_poll = lambda: killer.step("confirmed")
    keep = partial(keep_image, FakeImagePreparer(), blobs)
    channel = TelegramChannel(
        MadeUpToken(), OWNER_ID, lambda: ZoneInfo("UTC"), api.clock, keep, api.transport
    )

    async def status() -> str:
        return "Made-up status."

    log = InMemoryEventLog({}, 20_000)
    intake = ChatIntake(
        channel=KilledChannel(channel, killer),
        inbox=inbox,
        log=log,
        routes=RouteDeps(
            outbox=SqliteOutbox(connection, api.clock, 20_000),
            inbox=inbox,
            conversations=conversations,
            open_questions=lambda: [],
            working_for=lambda channel: (),
            channel_of=_nowhere,
        ),
        running=KilledRunning(killer),
        wake=lambda: None,
        tell=channel.tell,
        status=status,
        workspaces=status,
        roots=SessionRoots(log),
        default_branches={},
        pairing=no_pairing,
        starts_here=starts_elsewhere,
    )
    try:
        assert await run_chat_intake(intake) is None
    except Kill as kill:
        return str(kill)
    except Drained:
        return None
    finally:
        await channel.close()
        connection.close()
    raise AssertionError("the intake ended while Telegram still had input")


async def one_run(
    seed: int, folder: Path
) -> tuple[Plan, Counter[str], Path, Counter[str], KilledBlobs]:
    chance = random.Random(seed)
    clock = FakeClock()
    api = FakeBotApi(clock)
    database = folder / f"state-{seed}.db"
    await a_question_shown(database, clock)
    plan = queue_random(api, chance)
    blobs = KilledBlobs(MOST_PREPARED_BYTES)
    news: Counter[str] = Counter()
    kills: Counter[str] = Counter()
    for life in range(MOST_LIVES):
        last = life == MOST_LIVES - 1
        # The first life ends sooner: only it saves a chat's first session.
        steps = chance.randint(1, 12 if life else 4)
        killer = Killer(None if last else steps)
        killed = await one_life(database, api, killer, news, blobs)
        if killed is None:
            return plan, news, database, kills, blobs
        kills[killed] += 1
        # A new process starts a little later.
        clock.wall += timedelta(seconds=1)
    raise AssertionError("the last life was killed")


def saved(database: Path) -> dict[str, Inbound]:
    async def read() -> dict[str, Inbound]:
        connection = open_database(database, timeout_s=1)
        assert not isinstance(connection, Failure)
        rows = await SqliteInbox(connection, 20_000).pending()
        connection.close()
        assert not isinstance(rows, Failure)
        return {row.inbound.native_id: row.inbound for row in rows}

    return asyncio.run(read())


def check_run(seed: int, folder: Path) -> Counter[str]:
    plan, news, database, kills, blobs = asyncio.run(one_run(seed, folder))
    rows = saved(database)
    sessions = {native_id: row.conversation for native_id, row in rows.items()}
    assert sessions == plan.sessions, f"seed {seed}"
    images = {native_id: len(row.images) for native_id, row in rows.items()}
    assert images == plan.images, f"seed {seed}"
    kept = [image.handle.sha256 for row in rows.values() for image in row.images]
    assert set(kept) <= set(blobs.by_hash), f"seed {seed}"
    assert news == Counter(dict.fromkeys(plan.sessions, 1)), f"seed {seed}"
    return kills


def test_no_message_is_lost_or_saved_twice_when_the_intake_is_killed(
    tmp_path: Path,
) -> None:
    kills: Counter[str] = Counter()
    for seed in range(30):
        kills += check_run(seed, tmp_path)
    # Every step of the intake was a place of a kill in some run.
    assert set(kills) == {
        "kept",
        "read",
        "current",
        "saved",
        "stop",
        "ack",
        "confirmed",
    }


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(30, 530))
def test_no_message_is_lost_or_saved_twice_over_many_runs(
    seed: int, tmp_path: Path
) -> None:
    check_run(seed, tmp_path)


async def _nowhere(session_id: str) -> str | None:
    # No question is open, so no session's channel is asked for.
    return None
