"""The read `search.find`, on the real SQLite store."""

import asyncio
import sqlite3
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteJobLedger,
    SqliteMissedRunSearch,
    SqliteOutbox,
    SqliteSessionSearch,
)
from lamplighter.app.link import LinkContext, SignalHub
from lamplighter.app.link.handlers import READS
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.search import SearchParts, search_find
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import READ_VERSION, REPLY_READY, SESSION_NAMED
from lamplighter.core.link.search_words import LINE_CHARS
from lamplighter.ports import (
    USER_MESSAGE,
    ActChange,
    Failure,
    NewEvent,
    SideLogEvents,
    inbound_event_id,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import PAGE, Refusal
from lamplighter.ports.owner_records import SearchFindParams, SearchFindReturns, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.missed_times import skipped, write_ended, write_tick
from tests.sqlite.helpers import AT, opened

LIMIT = 200_000


async def _no_status() -> Status | Failure:
    raise AssertionError("a search reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Bench:
    """The log, the act store and the job ledger on one file, and the link."""

    log: SqliteEventLog
    acts: SqliteActStore
    ledger: SqliteJobLedger
    context: LinkContext

    def save(self, session: str, kind: str, payload: JsonObject, **more: Any) -> str:
        """Save one made-up event at the end of a session's stream; give its id."""
        held = run(self.log.read(session, 0))
        assert not isinstance(held, Failure), held
        event = NewEvent(kind, READ_VERSION.get(kind, 1), payload, AT, **more)
        assert not isinstance(
            run(self.log.append(session, [event], len(held))), Failure
        )
        stream = run(self.log.read(session, 0))
        assert not isinstance(stream, Failure), stream
        return stream[-1].event_id

    def said(self, session: str, text: str) -> str:
        """Save a message of yours."""
        own_id = inbound_event_id("mac", f"n-{text[:20]}")
        payload: JsonObject = {"text": text, "outside": False}
        return self.save(session, USER_MESSAGE, payload, event_id=own_id)

    def replied(self, session: str, text: str) -> str:
        """Save the model's reply."""
        payload: JsonObject = {"text": text, "kind": "reply", "held": False}
        return self.save(session, REPLY_READY, payload)

    def named(self, session: str, name: str) -> None:
        """Name a session, as the act does."""
        payload: JsonObject = {"session": session, "name": name}
        event = NewEvent(SESSION_NAMED, READ_VERSION[SESSION_NAMED], payload, AT)
        change = ActChange(side_logs=(SideLogEvents(session, (event,)),))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def find(self, words: str, limit: int | None = None) -> object:
        """Search as a client does."""
        params = SearchFindParams(words=words, limit=limit)
        return run(search_find(self.context, params))

    def found(self, words: str, limit: int | None = None) -> SearchFindReturns:
        """Search, and give the answer, which must not be refused."""
        answer = self.find(words, limit)
        assert isinstance(answer, SearchFindReturns), answer
        return answer


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection: sqlite3.Connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = SignalHub()
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts(
            [
                SearchParts(
                    sessions=SqliteSessionSearch(connection),
                    missed=SqliteMissedRunSearch(connection),
                )
            ]
        ),
    )
    acts = SqliteActStore(connection, clock, LIMIT)
    return Bench(log, acts, SqliteJobLedger(connection), context)


def test_a_name_hit_comes_before_a_newer_text_hit(bench: Bench) -> None:
    bench.named("sess-a", "Porto trip")
    said = bench.said("sess-b", "Book the Porto train")
    answer = bench.found("porto")
    assert [(hit.id, hit.item) for hit in answer.hits] == [
        ("sess-a", None),
        ("sess-b", said),
    ]
    assert {hit.what for hit in answer.hits} == {"session"}
    assert answer.hits[0].line.text == "Porto trip"
    assert answer.hits[1].line.source == "you"


def test_text_hits_come_newest_first_with_their_item(bench: Bench) -> None:
    said = bench.said("sess-a", "the plan for Monday")
    replied = bench.replied("sess-a", "Here is the plan.")
    answer = bench.found("PLAN")
    assert [hit.item for hit in answer.hits] == [replied, said]
    assert answer.hits[0].line.source == "model"
    assert answer.hits[0].at == AT


def test_a_hit_in_what_you_changed_since_says_it_was_replaced(bench: Bench) -> None:
    old = bench.said("sess-a", "the plan for Monday")
    payload: JsonObject = {"text": "a plan for Friday", "replaces": old}
    own_id = inbound_event_id("mac", "n-2")
    new = bench.save("sess-a", USER_MESSAGE, payload, event_id=own_id)
    hits = bench.found("plan").hits
    assert [(hit.item, hit.replaced) for hit in hits] == [(new, None), (old, True)]


def test_the_limit_counts_names_and_texts_together(bench: Bench) -> None:
    bench.named("sess-a", "Plan A")
    bench.named("sess-b", "Plan B")
    bench.said("sess-c", "a plan")
    bench.said("sess-d", "another plan")
    assert [hit.id for hit in bench.found("plan", limit=2).hits] == [
        "sess-b",
        "sess-a",
    ]
    assert len(bench.found("plan", limit=3).hits) == 3


def test_a_long_text_shows_a_line_around_the_word(bench: Bench) -> None:
    bench.said("sess-a", "x" * 400 + " Lisbon " + "y" * 400)
    [hit] = bench.found("lisbon").hits
    assert "Lisbon" in hit.line.text and hit.line.cut
    assert len(hit.line.text) == LINE_CHARS


def test_the_answer_is_read_at_the_log_s_head(bench: Bench) -> None:
    bench.said("sess-a", "anything")
    assert bench.found("nothing like it").at_pos == run(bench.log.head())


def test_nothing_found_is_no_hit(bench: Bench) -> None:
    bench.said("sess-a", "Water the plants")
    assert bench.found("lisbon").hits == ()


@pytest.mark.parametrize("words", ["", "   ", "\n\t"])
def test_no_words_is_refused(bench: Bench, words: str) -> None:
    refused = bench.find(words)
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"


@pytest.mark.parametrize("limit", [0, -1, PAGE + 1])
def test_a_limit_out_of_range_is_refused(bench: Bench, limit: int) -> None:
    refused = bench.find("plan", limit)
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"


def test_the_largest_limit_is_taken(bench: Bench) -> None:
    bench.said("sess-a", "a plan")
    assert len(bench.found("plan", limit=PAGE).hits) == 1


# Times around the made-up events' time, which is AT.
BEFORE = "2026-11-25T06:30:00.000Z"
AFTER = "2026-11-27T06:30:00.000Z"


def test_a_missed_time_is_a_hit_with_its_key_due_time_and_why(bench: Bench) -> None:
    key = write_ended(bench.ledger, "porto-fares", AFTER, "refused", "daily_cap")
    [hit] = bench.found("PORTO").hits
    assert (hit.what, hit.id, hit.item, hit.at) == ("occurrence", key, None, AFTER)
    assert hit.line.text == (
        "porto-fares did not run: the day's spending cap was reached."
    )
    assert hit.line.source == "harness"
    assert not hit.private


def test_missed_times_and_session_names_are_joined_newest_first(
    bench: Bench,
) -> None:
    newer = skipped("porto-fares", AFTER)
    older = skipped("porto-fares", BEFORE)
    write_tick(bench.ledger, newer, older)
    bench.named("sess-a", "Porto trip")
    said = bench.said("sess-b", "Porto")
    assert [hit.id for hit in bench.found("porto").hits] == [
        newer.key,
        "sess-a",
        older.key,
        "sess-b",
    ]
    assert bench.found("porto").hits[-1].item == said


def test_the_limit_keeps_the_newest_of_the_names_joined(bench: Bench) -> None:
    newer = skipped("porto-fares", AFTER)
    write_tick(bench.ledger, newer, skipped("porto-fares", BEFORE))
    bench.named("sess-a", "Porto trip")
    bench.said("sess-b", "Porto")
    assert [hit.id for hit in bench.found("porto", limit=2).hits] == [
        newer.key,
        "sess-a",
    ]


def test_the_link_answers_a_search_with_this_handler() -> None:
    assert READS["search.find"] is search_find
