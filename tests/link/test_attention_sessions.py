"""The attention list, kept by what was saved since, is the one read from the start."""

import dataclasses
import random
from collections import Counter
from pathlib import Path

import pytest

from lamplighter.app.link import ATTENTION
from lamplighter.app.link.attention import attention_now
from lamplighter.app.link.attention_sessions import AttentionSessions
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.feed import Feed
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.core.event_types import APPROVAL_EXPIRED, RUN_SEEN
from lamplighter.core.link import attention_of, question_entry, run_entries
from lamplighter.ports import (
    RUN_END,
    Event,
    EventLog,
    Failure,
    JsonObject,
    SessionInfo,
    SessionState,
    ToolCallPart,
    side_log_id,
)
from lamplighter.ports.owner_records import AttentionEntry
from tests.link.act_kit import run
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.test_deleted import bring_back
from tests.link.test_manage_sessions import Bench, chats_bench

CHATS = tuple(f"sess-{number}" for number in range(6))
ENDED: JsonObject = {"detail": "", "second_look": []}


class CountingLog:
    """A log that notes what is read of it. Satisfies EventLog."""

    def __init__(self, log: EventLog) -> None:
        self._log = log
        self.append, self.tail, self.head = log.append, log.tail, log.head
        self.session_of_run = log.session_of_run
        self.read_sessions: list[str] = []
        self.listings = 0

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        self.read_sessions.append(session_id)
        return await self._log.read(session_id, after_seq)

    async def sessions(
        self, state: SessionState | None
    ) -> tuple[SessionInfo, ...] | Failure:
        self.listings += 1
        return await self._log.sessions(state)


class Life:
    """One store whose chats live on, and the service that reads its list."""

    def __init__(self, bench: Bench) -> None:
        self.bench = bench
        self.runs: Counter[str] = Counter()
        self.open: dict[str, str] = {}
        self.deleted: set[str] = set()
        self.context = self.restarted()

    def restarted(self) -> LinkContext:
        """Give the link as a service that has just started has it."""
        place = run(self.bench.log.head())
        assert isinstance(place, int), place
        return dataclasses.replace(
            self.bench.context,
            attention=ATTENTION,
            own=OwnParts([AttentionSessions()]),
            feed=Feed(self.bench.context.feed.parts, place),
        )

    def feed_reads(self) -> None:
        """Let the feed read all that was saved."""
        while (more := run(self.context.feed.step())) is not False:
            assert more is True, more

    def log_of(self, chat: str) -> Log:
        """Give the made-up events that come next in a chat."""
        log = Log(session=chat)
        for stream in (chat, side_log_id(chat)):
            events = run(self.bench.log.read(stream, 0))
            assert not isinstance(events, Failure), events
            log.seqs[stream] = len(events)
        log.pos = sum(self.runs.values()) * 10
        return log

    def asks(self, chat: str) -> None:
        """Start a run that asks for a yes."""
        log = self.log_of(chat)
        self.runs[chat] += 1
        self.open[chat] = run_id = f"{chat}-run-{self.runs[chat]}"
        call = ToolCallPart("call-1", "put", {})
        first = () if log.seqs[chat] else (log.started(),)
        started = log.run(run_id)
        replied = dataclasses.replace(log.replied(call), run_id=run_id)
        asked = log.question(replied.seq, approval_id=f"q-{run_id}")
        asked = dataclasses.replace(asked, run_id=run_id)
        self.save(*first, started, replied, asked)

    def ends(self, chat: str, reason: str) -> None:
        """End the chat's open run, whose question runs out."""
        run_id = self.open.pop(chat)
        log = self.log_of(chat)
        out: JsonObject = {"approval_id": f"q-{run_id}"}
        self.save(
            log.in_run(APPROVAL_EXPIRED, out, run_id),
            log.in_run(RUN_END, {**ENDED, "reason": reason}, run_id),
        )

    def seen(self, chat: str) -> None:
        """Mark every run of the chat seen."""
        runs = [f"{chat}-run-{number + 1}" for number in range(self.runs[chat])]
        payload: JsonObject = {"session": chat, "runs": [*runs]}
        self.save(self.log_of(chat).side(RUN_SEEN, payload))

    def save(self, *events: Event) -> None:
        run(save_made(self.bench.log, *events))

    def changes(self, drawn: random.Random) -> None:
        """Make one drawn change to one chat."""
        chat = drawn.choice(CHATS)
        if chat in self.deleted:
            bring_back(self.bench, "chat", chat)
            self.deleted.discard(chat)
        elif chat in self.open:
            self.ends(chat, drawn.choice(("done", "failed", "failed")))
        elif not self.runs[chat] or drawn.random() < 0.5:
            self.asks(chat)
        elif drawn.random() < 0.5:
            self.seen(chat)
        else:
            self.bench.delete(chat)
            self.deleted.add(chat)

    def listed(self) -> tuple[AttentionEntry, ...]:
        """Give the list as the running service gives it."""
        found = run(attention_now(self.context))
        assert not isinstance(found, Failure), found
        return found

    def read_from_the_start(self) -> tuple[AttentionEntry, ...]:
        """Give the list from every event of every session."""
        parts = self.context.feed.parts
        infos = run(parts.log.sessions(None))
        assert not isinstance(infos, Failure), infos
        folds = run(SessionShelf().folds(parts.log, parts.outside, infos))
        assert not isinstance(folds, Failure), folds
        asked = [question_entry(each.question) for each in folds if each.question]
        return attention_of((asked, run_entries(folds, self.context.clock.now())))


@pytest.fixture
def life(tmp_path: Path) -> Life:
    return Life(chats_bench(tmp_path))


@pytest.mark.parametrize("seed", range(6))
def test_the_list_is_right_after_each_change_and_each_restart(
    life: Life, seed: int
) -> None:
    drawn = random.Random(seed)
    kinds: set[str] = set()
    for _ in range(80):
        life.changes(drawn)
        if drawn.random() < 0.3:
            # It is asked for before the feed has read the change, too.
            life.listed()
        if drawn.random() < 0.1:
            life.context = life.restarted()
        else:
            life.feed_reads()
        listed = life.listed()
        assert listed == life.read_from_the_start()
        kinds |= {entry.kind for entry in listed}
    assert kinds == {"question", "failed_run"}


def test_what_another_program_saved_shows_before_the_feed_reads_it(
    life: Life,
) -> None:
    assert life.listed() == ()
    life.asks(CHATS[0])
    assert [entry.kind for entry in life.listed()] == ["question"]
    life.ends(CHATS[0], "failed")
    assert [entry.kind for entry in life.listed()] == ["failed_run"]


def test_a_change_reads_only_the_session_it_is_of(life: Life) -> None:
    for chat in CHATS:
        life.asks(chat)
    life.context = life.restarted()
    assert len(life.listed()) == len(CHATS)
    log = CountingLog(life.bench.log)
    life.context = dataclasses.replace(
        life.context,
        log=log,
        feed=Feed(
            dataclasses.replace(life.context.feed.parts, log=log),
            life.context.feed.place,
        ),
    )
    life.ends(CHATS[0], "failed")
    assert len(life.listed()) == len(CHATS)
    assert set(log.read_sessions) == {CHATS[0], side_log_id(CHATS[0])}
    assert log.listings == 0
