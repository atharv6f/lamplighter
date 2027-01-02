"""The read `search.find`, on the real SQLite store."""

import asyncio
import sqlite3
from collections.abc import Coroutine, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryInbox,
    InMemoryJobLedger,
    InMemoryMemoryStore,
    InMemoryRolloutLedger,
)
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteArtifactLibrary,
    SqliteArtifactStore,
    SqliteDeletedStore,
    SqliteEventLog,
    SqliteJobLedger,
    SqliteJobStore,
    SqliteLinkStore,
    SqliteOutbox,
    SqliteSessionSearch,
)
from lamplighter.app.link import LinkContext, SignalHub, search
from lamplighter.app.link.handlers import READS
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.search import SearchParts, search_find
from lamplighter.app.skill_header import with_outside_mark
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import (
    READ_VERSION,
    REPLY_READY,
    SESSION_NAMED,
    SESSION_STARTED,
)
from lamplighter.core.link.search_words import LINE_CHARS
from lamplighter.ports import (
    LONGEST_SEARCH,
    RUN_STARTED,
    USER_MESSAGE,
    ActChange,
    Asker,
    ByRun,
    ChangedBy,
    Failure,
    MemoryItem,
    NewEvent,
    NextStep,
    SideLogEvents,
    Standing,
    ToldLine,
    inbound_event_id,
    rollout_state,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import PAGE, Refusal
from lamplighter.ports.owner_records import SearchFindParams, SearchFindReturns, Status
from scripts.made_up_jobs import set_jobs
from tests.artifact_kit import new, text
from tests.config_kit import made_up_record, with_skill
from tests.contract.test_job_ledger import row
from tests.deleted_kit import session_delete
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.memory_kit import YOU, by_command, item
from tests.rollout_kit import override
from tests.schedule_kit import job
from tests.sqlite.helpers import AT, opened

LIMIT = 200_000
LATER = "2026-11-27T06:30:00.000Z"


async def _no_status() -> Status | Failure:
    raise AssertionError("a search reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


@dataclass
class Bench:
    """The stores a search reads, all but the facts and skills on one file."""

    connection: sqlite3.Connection
    log: SqliteEventLog
    acts: SqliteActStore
    artifacts: SqliteArtifactStore
    memory: InMemoryMemoryStore
    configs: InMemoryConfigStore
    rollout: InMemoryRolloutLedger
    plain: JsonObject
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

    def delete_chat(self, session: str) -> None:
        """Delete a chat, as the act does."""
        change = ActChange(delete=session_delete(session))
        assert not isinstance(run(self.acts.save(None, change)), Failure)

    def made(
        self,
        artifact_id: str,
        title: str,
        *said: str,
        by: ChangedBy = YOU,
        asker: Asker = "you",
        outside: bool = False,
    ) -> None:
        """Make a document with these paragraphs."""
        parts = [text(number, words) for number, words in enumerate(said, start=1)]
        made = replace(
            new(*parts, artifact_id=artifact_id),
            title=title,
            by=by,
            asker=asker,
            outside=outside,
        )
        assert not isinstance(run(self.artifacts.make(made)), Failure)

    def know(self, item_id: str, words: str, **more: Any) -> MemoryItem:
        """Save a fact, as you give one."""
        fact = by_command(item_id, words, **more)
        assert run(self.memory.put(fact, YOU)) is None
        return fact

    def skilled(self, skills: Mapping[str, str]) -> None:
        """Put a config in use that holds these skills."""
        record = self.plain
        for name, words in skills.items():
            record = with_skill(record, name, words)
        config = run(self.configs.put(record))
        assert isinstance(config, str), config
        rows = run(self.rollout.rows())
        assert not isinstance(rows, Failure)
        state = rollout_state(rows)
        assert run(self.rollout.append(override(config, state.active))) is None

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
    memory = InMemoryMemoryStore()
    configs = InMemoryConfigStore(lambda _record: None)
    rollout = InMemoryRolloutLedger()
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
                    artifacts=SqliteArtifactLibrary(connection),
                    links=SqliteLinkStore(connection),
                    deleted=SqliteDeletedStore(connection),
                    memory=memory,
                    jobs=SqliteJobStore(connection),
                    configs=configs,
                    rollout=rollout,
                )
            ]
        ),
    )
    return Bench(
        connection,
        log,
        SqliteActStore(connection, clock, LIMIT),
        SqliteArtifactStore(connection, clock, LIMIT),
        memory,
        configs,
        rollout,
        made_up_record(tmp_path),
        context,
    )


def skill_text(name: str, description: str, body: str = "Do it.") -> str:
    """Give the SKILL.md of a skill you wrote."""
    return f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"


def outside_skill(name: str, description: str) -> dict[str, str]:
    """Give a skill whose words were written after a chat had read outside text."""
    return {name: with_outside_mark(skill_text(name, description))}


def test_a_name_hit_comes_before_a_newer_text_hit(bench: Bench) -> None:
    bench.named("sess-a", "Porto trip")
    said = bench.said("sess-b", "Book the Porto train")
    answer = bench.found("porto")
    assert [(hit.id, hit.item) for hit in answer.hits] == [
        ("sess-a", None),
        ("sess-b", said),
    ]
    assert {hit.what for hit in answer.hits} == {"chat"}
    # The app names a chat as it does everywhere, so its name isn't sent.
    assert answer.hits[0].line is None
    line = answer.hits[1].line
    assert line is not None and (line.text, line.source) == (
        "Book the Porto train",
        "you",
    )


def test_text_hits_come_newest_first_with_their_item(bench: Bench) -> None:
    said = bench.said("sess-a", "the plan for Monday")
    replied = bench.replied("sess-b", "Here is the plan.")
    answer = bench.found("PLAN")
    assert [hit.item for hit in answer.hits] == [replied, said]
    assert answer.hits[0].line is not None
    assert answer.hits[0].line.source == "model"
    assert answer.hits[0].at == AT


def test_a_hit_in_what_you_changed_since_says_it_was_replaced(bench: Bench) -> None:
    old = bench.said("sess-a", "the plan for Monday")
    payload: JsonObject = {"text": "a trip on Friday", "replaces": old}
    own_id = inbound_event_id("mac", "n-2")
    new = bench.save("sess-a", USER_MESSAGE, payload, event_id=own_id)
    for word, wanted, replaced in (("plan", old, True), ("trip", new, None)):
        [hit] = bench.found(word).hits
        assert (hit.item, hit.replaced) == (wanted, replaced)


def test_the_limit_is_for_each_kind_and_keeps_the_names(bench: Bench) -> None:
    bench.named("sess-a", "Plan A")
    bench.said("sess-c", "a plan")
    bench.said("sess-a", "the plan again")
    bench.know("m-0123456789ab", "The plan is made.")
    assert [hit.id for hit in bench.found("plan", limit=1).hits] == [
        "sess-a",
        "m-0123456789ab",
    ]
    assert [hit.id for hit in bench.found("plan", limit=2).hits] == [
        "sess-a",
        "sess-c",
        "m-0123456789ab",
    ]


def test_a_long_text_shows_a_line_around_the_word(bench: Bench) -> None:
    bench.said("sess-a", "x" * 400 + " Lisbon " + "y" * 400)
    [hit] = bench.found("lisbon").hits
    assert hit.line is not None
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


def test_a_search_too_long_for_the_artifacts_is_refused(bench: Bench) -> None:
    refused = bench.find("x" * (LONGEST_SEARCH + 1))
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"
    assert bench.found("x" * LONGEST_SEARCH).hits == ()


@pytest.mark.parametrize("limit", [0, -1, PAGE + 1])
def test_a_limit_out_of_range_is_refused(bench: Bench, limit: int) -> None:
    refused = bench.find("plan", limit)
    assert isinstance(refused, Refusal) and refused.reason == "bad_request"


def test_the_largest_limit_is_taken(bench: Bench) -> None:
    bench.said("sess-a", "a plan")
    assert len(bench.found("plan", limit=PAGE).hits) == 1


def test_each_chat_is_given_once_by_its_newest_text(bench: Bench) -> None:
    bench.said("sess-a", "a plan")
    newest = bench.replied("sess-a", "Here is the plan.")
    assert [(hit.id, hit.item) for hit in bench.found("plan").hits] == [
        ("sess-a", newest)
    ]


# Artifacts.


def test_an_artifact_is_found_by_its_title_and_by_a_part(bench: Bench) -> None:
    bench.made("a-00000000000a", "Porto plan", "Trains")
    bench.made("a-00000000000b", "Notes", "The Porto train leaves at nine")
    title, part = bench.found("porto").hits
    assert (title.what, title.id, title.line) == ("artifact", "a-00000000000a", None)
    assert title.name is not None and title.name.text == "Porto plan"
    assert part.name is not None and part.name.text == "Notes"
    assert part.line is not None and "Porto train" in part.line.text
    assert {title.artifact_type, part.artifact_type} == {"document"}


def test_an_artifact_names_the_chat_it_was_made_in_while_that_is_kept(
    bench: Bench,
) -> None:
    chat = "sess-a"
    bench.said(chat, "Make me a plan")
    bench.made("a-00000000000a", "Porto trip", by=ByRun(chat, "run-1"))
    [hit] = bench.found("porto").hits
    assert hit.session == chat
    bench.delete_chat(chat)
    [hit] = bench.found("porto").hits
    assert (hit.what, hit.session) == ("artifact", None)


def test_words_from_outside_keep_their_mark(bench: Bench) -> None:
    bench.made("a-00000000000a", "Porto trip", "Porto by train", outside=True)
    run(set_jobs(bench.connection, [replace(job("porto"), outside=True)]))
    bench.know("m-0123456789ab", "The Porto shop closes at six.", tainted=True)
    bench.skilled(outside_skill("fares", "Compare the Porto fares."))
    hits = bench.found("porto").hits
    assert [hit.what for hit in hits] == ["artifact", "fact", "job", "skill"]
    shown = [text for hit in hits for text in (hit.name, hit.line) if text is not None]
    assert len(shown) == 4
    assert {text.source for text in shown} == {"outside"}


# Facts.


def test_a_fact_is_found_until_you_forget_it(bench: Bench) -> None:
    held = bench.know("m-0123456789ab", "The Porto shop closes at six.")
    [hit] = bench.found("PORTO six").hits
    assert (hit.what, hit.id) == ("fact", held.id)
    assert hit.line is not None and hit.line.text == held.text
    gone = replace(held, status="forgotten", reason="forgotten: by you, in the app")
    assert run(bench.memory.change(held, gone, YOU)) is None
    assert bench.found("porto").hits == ()


def test_a_fact_names_the_chat_it_came_from_while_that_is_kept(bench: Bench) -> None:
    bench.said("sess-a", "I moved.")
    told = item("m-0123456789ab", "The Porto shop is yours.", session_id="sess-a")
    assert run(bench.memory.put(told, YOU)) is None
    bench.know("m-0123456789ac", "Porto is wet.")
    assert {hit.id: hit.session for hit in bench.found("porto").hits} == {
        "m-0123456789ab": "sess-a",
        "m-0123456789ac": None,
    }
    bench.delete_chat("sess-a")
    assert [hit.session for hit in bench.found("porto").hits] == [None, None]


def test_the_newest_facts_come_first_up_to_the_limit(bench: Bench) -> None:
    bench.know("m-0123456789ab", "Porto is wet.", changed_at=AT)
    bench.know("m-0123456789ac", "Porto is warm.", changed_at=LATER)
    assert [hit.id for hit in bench.found("porto").hits] == [
        "m-0123456789ac",
        "m-0123456789ab",
    ]
    assert len(bench.found("porto", limit=1).hits) == 1


# Jobs.


def test_a_job_is_found_by_its_name_first_then_by_what_it_was_told(
    bench: Bench,
) -> None:
    told = replace(job("fares"), told=(ToldLine("Look at the Porto fares."),))
    named = replace(job("notes"), name="Porto notes")
    run(set_jobs(bench.connection, [named, told]))
    first, second = bench.found("porto").hits
    assert (first.what, first.id, first.line) == ("job", "notes", None)
    assert first.name is not None and first.name.text == "Porto notes"
    assert second.id == "fares"
    assert second.line is not None and second.line.source == "you"


@pytest.mark.parametrize("kept_here", [True, False])
def test_a_job_is_found_by_where_it_stands_with_that_run_s_marks(
    bench: Bench, kept_here: bool
) -> None:
    run(set_jobs(bench.connection, [job("fares")]))
    stands = Standing(
        headline="Two fares are open",
        line="",
        next=(NextStep("Ask about the Porto ferry"),),
        due_at=AT,
        session_id="sess-j",
        outside=True,
        kept_here=kept_here,
    )
    jobs = SqliteJobStore(bench.connection)
    assert run(jobs.stand("fares", stands)) is None
    for words in ("two fares", "porto ferry"):
        [hit] = bench.found(words).hits
        assert hit.line is not None and hit.line.source == "outside"
        assert hit.kept_here == kept_here


def test_a_job_is_found_once_by_the_newest_text_of_its_runs(bench: Bench) -> None:
    run(set_jobs(bench.connection, [replace(job("fares"), name="Fares")]))
    due = row("fares@2026-12-01T09:00:00Z")
    assert run(SqliteJobLedger(bench.connection).record_tick((due,), {}, ())) is None
    session = due.session_id
    assert session is not None
    bench.save(session, SESSION_STARTED, {"channel": "jobs", "job": "fares"})
    bench.replied(session, "Porto is 40 euros.")
    newest = bench.replied(session, "Porto is 38 euros.")
    [hit] = bench.found("porto").hits
    assert (hit.what, hit.id) == ("job", "fares")
    assert (hit.session, hit.item) == (session, newest)
    assert hit.name is not None and hit.name.text == "Fares"
    # Its own words come before a run's.
    [hit] = bench.found("fares").hits
    assert (hit.session, hit.line) == (None, None)


# Skills.


def test_a_skill_in_use_is_found_by_its_name_or_its_text(bench: Bench) -> None:
    bench.skilled(
        {
            "porto-fares": skill_text("porto-fares", "Compare the fares."),
            "trips": skill_text("trips", "Plan a trip.", "Begin with Porto."),
        }
    )
    named, by_text = bench.found("porto").hits
    assert (named.what, named.id, named.line) == ("skill", "porto-fares", None)
    assert by_text.id == "trips"
    assert by_text.line is not None and "Begin with Porto." in by_text.line.text
    assert [hit.id for hit in bench.found("porto fares").hits] == ["porto-fares"]
    bench.skilled({})
    assert bench.found("porto").hits == ()


# Who may know.


def test_what_is_private_is_shown_to_you_with_its_mark(bench: Bench) -> None:
    bench.said("sess-a", "Porto")
    bench.save("sess-a", RUN_STARTED, {"kept_here": True}, run_id="run-1")
    bench.made("a-00000000000a", "Porto trip", asker="kept_run")
    bench.know("m-0123456789ab", "Porto is wet.", kept_here=True)
    run(
        set_jobs(
            bench.connection,
            [replace(job("porto"), kept_here=True, channel="terminal")],
        )
    )
    hits = bench.found("porto").hits
    assert [(hit.what, hit.kept_here) for hit in hits] == [
        ("chat", True),
        ("artifact", True),
        ("fact", True),
        ("job", True),
    ]


def test_every_hit_passes_the_rule_on_who_may_know(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.said("sess-a", "Porto")
    bench.know("m-0123456789ab", "Porto is wet.", kept_here=True)
    asked: list[tuple[str, bool]] = []

    def may_know(asker: str, kept_here: bool) -> bool:
        asked.append((asker, kept_here))
        return not kept_here

    monkeypatch.setattr(search, "may_know", may_know)
    assert [hit.what for hit in bench.found("porto").hits] == ["chat"]
    assert asked == [("you", False), ("you", True)]


def test_a_store_that_fails_fails_the_search(bench: Bench) -> None:
    bench.said("sess-a", "Porto")
    run(set_jobs(bench.connection, [job("porto")]))
    bench.connection.execute("UPDATE jobs SET setup = '{}'")
    assert isinstance(bench.find("porto"), Failure)


def test_the_link_answers_a_search_with_this_handler() -> None:
    assert READS["search.find"] is search_find
