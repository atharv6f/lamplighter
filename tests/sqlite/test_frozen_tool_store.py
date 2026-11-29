"""Twelve frozen stores of tool calls, as the loop wrote them, must read the same now.

Each holds every event the loop writes for reads and changes, and an effect
row in each state the ledger can reach, as `tests/frozen_tool_samples.py`
made them. The first was made before a model request saved its model and
a failed tool its failure kind, the second before a run saved its
portable config id and its code revision, the third before runs had
routes, the fourth before a model request saved its size, and the fifth
before a result marked its outside text and an intent said whether it is
outward, the sixth before an intent saved the decision that let its call
run, the seventh before a run saved its check's verdict or a reply its
stamp, the eighth before a reply saved its stamp, and the ninth before a
run saved its verdict, so each is read back row for row and read up
through the upcasters. The eighth and the ninth were made on two lines of
work at once, one with verdicts and one with stamps, and the tenth after
both, at layout version 5. A third line of work at once made the
eleventh, at layout version 3, once a reply saved when its first text
came, so it and the three before it are read back too. The twelfth was
made after all three, at layout version 6, and is compared with what this
code writes today.
"""

import dataclasses
import json
import sqlite3
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryBlobStore,
    InMemoryEffectLedger,
    InMemoryEventLog,
    InMemoryInbox,
    InMemoryOutbox,
)
from lamplighter.adapters.sqlite import (
    SqliteEffectLedger,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
)
from lamplighter.core import MODEL_REQUEST, ROUTE_DECIDED, UPCASTERS
from lamplighter.core.event_types import READ_VERSION, REPLY_READY
from lamplighter.ports import (
    CLAIMS,
    CLAIMS_CHECK_HASH,
    RUN_STARTED,
    USER_MESSAGE,
    Action,
    Begun,
    EffectLedger,
    Event,
    EventLog,
    Failure,
    Inbox,
    Outbox,
)
from tests.fake_clock import FakeClock
from tests.frozen_tool_samples import write_tool_samples
from tests.sqlite.helpers import opened, run

STORES = Path(__file__).parents[1] / "stores"
FIRST = STORES / "version_2_tools.sql"
WITH_MODEL = STORES / "version_2_tools_with_model.sql"
WITH_REVISION = STORES / "version_2_tools_with_revision.sql"
WITH_ROUTES = STORES / "version_2_routes.sql"
WITH_CONTEXT = STORES / "version_2_context.sql"
WITH_FLAGS = STORES / "version_2_flags.sql"
WITH_DECISIONS = STORES / "version_2_decisions.sql"
WITH_FIRST_TEXT = STORES / "version_3_tools.sql"
WITH_VERDICTS = STORES / "version_3_verdicts.sql"
WITH_STAMPS = STORES / "version_4_stamps.sql"
WITH_BOTH = STORES / "version_5_verdicts_and_stamps.sql"
WITH_ALL = STORES / "version_6_first_text_verdicts_and_stamps.sql"
# What the upcasters add to each event type, from each version it was saved at.
ADDED: dict[tuple[str, int], dict[str, object]] = {
    (RUN_STARTED, 1): {"private": False},
    (RUN_STARTED, 2): {"check": {"name": CLAIMS, "hash": CLAIMS_CHECK_HASH}},
    (RUN_STARTED, 3): {"attempt": 0},
    (MODEL_REQUEST, 1): {"model_name": None},
    (MODEL_REQUEST, 2): {"size_bytes": None, "estimate": None, "blobs": []},
    (USER_MESSAGE, 1): {"outside": False, "job_id": None},
    (USER_MESSAGE, 2): {"repair": None},
    (REPLY_READY, 1): {"held": False, "repair": False},
}
# The fields an upcaster takes from the event's own time, by the same key.
FROM_AT = {(USER_MESSAGE, 1): ("sent_at", "received_at")}
LIMIT = 4_194_304
STATES = {"intended", "done", "failed", "unknown", "resolved"}
SESSIONS = ("sess-a", "sess-b", "sess-c")


def frozen(tmp_path: Path, text: Path) -> sqlite3.Connection:
    path = tmp_path / "state.db"
    built = sqlite3.connect(path)
    built.executescript(text.read_text())
    built.close()
    return opened(path)


def rows_as_events(connection: sqlite3.Connection, session: str) -> list[Event]:
    """Build the events of a session from its rows, without the adapter."""
    rows = connection.execute(
        "SELECT session_id, seq, pos, event_id, type, v, payload, at, run_id,"
        " step, duration_ms, cause FROM events WHERE session_id = ? ORDER BY seq",
        (session,),
    ).fetchall()
    return [
        Event(
            session_id=row[0],
            seq=row[1],
            pos=row[2],
            event_id=row[3],
            type=row[4],
            v=row[5],
            payload=json.loads(row[6]),
            at=row[7],
            run_id=row[8],
            step=row[9],
            duration_ms=row[10],
            cause=row[11],
        )
        for row in rows
    ]


async def everything(
    log: EventLog,
    inbox: Inbox,
    outbox: Outbox,
    ledger: EffectLedger,
    actions: Sequence[Action],
) -> tuple[object, ...]:
    effects: list[object] = []
    for action in actions:
        found = await ledger.begin(action, None, None)
        assert isinstance(found, Begun), found
        assert not found.is_new
        effects.append(found.effect)
    reads = [await log.read(session, 0) for session in SESSIONS]
    return (
        *reads,
        await log.tail(0, 1_000),
        await log.sessions(None),
        await ledger.unresolved(),
        effects,
        await inbox.pending(),
        await outbox.due(),
    )


def fakes() -> tuple[tuple[object, ...], tuple[Action, ...]]:
    log = InMemoryEventLog(UPCASTERS, LIMIT)
    inbox = InMemoryInbox(LIMIT)
    outbox = InMemoryOutbox(FakeClock(), LIMIT)
    ledger = InMemoryEffectLedger(FakeClock(), LIMIT)
    actions = run(
        write_tool_samples(log, inbox, outbox, ledger, InMemoryBlobStore(LIMIT * 16))
    )
    return run(everything(log, inbox, outbox, ledger, actions)), actions


def test_the_first_frozen_tool_store_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, FIRST)
    log = SqliteEventLog(connection, {}, LIMIT)
    every: list[Event] = []
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        every.extend(read)
    assert run(log.tail(0, 1_000)) == tuple(sorted(every, key=lambda e: e.pos))
    # It was written before these fields were saved, so it is the store of
    # events that lack them.
    for event in every:
        for field in ("model", "provider", "failure_kind"):
            assert field not in event.payload, (event.seq, field)


def test_the_frozen_tool_store_with_the_model_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_MODEL)
    log = SqliteEventLog(connection, {}, LIMIT)
    started = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            if event.type == "run_started":
                started += 1
                assert "portable_config_id" not in event.payload
                assert "code_revision" not in event.payload
    assert started == 5


def test_the_frozen_tool_store_with_the_revision_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_REVISION)
    log = SqliteEventLog(connection, {}, LIMIT)
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        assert ROUTE_DECIDED not in {event.type for event in read}


def test_the_frozen_tool_store_with_routes_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_ROUTES)
    log = SqliteEventLog(connection, {}, LIMIT)
    asked = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            if event.type == MODEL_REQUEST:
                asked += 1
                assert event.v == 2 and "size_bytes" not in event.payload
    assert asked == 8


@pytest.mark.parametrize(
    ("text", "raised"),
    [
        (FIRST, 5 + 8 + 5 + 4),
        (WITH_MODEL, 5 + 8 + 5 + 4),
        (WITH_REVISION, 5 + 8 + 5 + 4),
        # Every store's five run_started are raised, since none holds its
        # check, and its four reply_ready, since none says it was held.
        (WITH_ROUTES, 5 + 8 + 5 + 4),
        (WITH_CONTEXT, 5 + 5 + 4),
    ],
    ids=["first", "model", "revision", "routes", "context"],
)
def test_an_older_store_reads_up_with_only_the_fields_each_upcaster_adds(
    tmp_path: Path, text: Path, raised: int
) -> None:
    # Before routes, each run was an ordinary one, on the one model of the
    # settings, which had no name. Before sizes, a request had no size, no
    # estimate and no blob of its own. Before the times of a message were
    # kept, each of its five messages was your own words, sent and seen
    # when saved. Before repairs, each run was a first attempt, no message
    # started a repair, and every reply was sent. Nothing else of an event
    # changes.
    connection = frozen(tmp_path, text)
    found = 0
    for session in SESSIONS:
        read = run(SqliteEventLog(connection, UPCASTERS, LIMIT).read(session, 0))
        assert not isinstance(read, Failure), read
        for event, row in zip(read, rows_as_events(connection, session), strict=True):
            if (row.type, row.v) not in UPCASTERS:
                assert event == row
                continue
            found += 1
            assert event.v == READ_VERSION[row.type]
            extra: dict[str, object] = {}
            for version in range(row.v, event.v):
                extra.update(ADDED[(row.type, version)])
                extra.update(
                    dict.fromkeys(FROM_AT.get((row.type, version), ()), row.at)
                )
            assert event.payload == {**row.payload, **extra}
            assert dataclasses.replace(event, v=row.v, payload=row.payload) == row
    assert found == raised


def test_the_frozen_tool_store_with_sizes_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_CONTEXT)
    log = SqliteEventLog(connection, {}, LIMIT)
    marked = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            # It was written before these fields were saved.
            assert "outside" not in event.payload and "outward" not in event.payload
            marked += event.payload.get("tainted") is True
    assert marked > 0


def test_the_frozen_tool_store_with_flags_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_FLAGS)
    log = SqliteEventLog(connection, {}, LIMIT)
    intents = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            # It was written before an intent saved its decision.
            assert "decision" not in event.payload
            intents += event.type == "tool_intent"
    assert intents > 0


def _read_back(connection: sqlite3.Connection) -> list[Event]:
    # Every event of the store, read by the adapter and checked against its rows.
    log = SqliteEventLog(connection, {}, LIMIT)
    events: list[Event] = []
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        events += read
    assert sum(event.type == "run_end" for event in events) == 4
    return events


def _types(events: Sequence[Event]) -> set[str]:
    return {event.type for event in events}


def _first_texts(events: Sequence[Event]) -> list[Event]:
    return [event for event in events if "first_text_ms" in event.payload]


def test_the_frozen_tool_store_with_decisions_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    events = _read_back(frozen(tmp_path, WITH_DECISIONS))
    # It was written before a reply saved when its first text came, and
    # before a run saved its check's verdict.
    assert _first_texts(events) == []
    assert "check_verdict" not in _types(events)


def test_the_frozen_tool_store_with_first_text_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    events = _read_back(frozen(tmp_path, WITH_FIRST_TEXT))
    # It was written before a run saved its check's verdict.
    assert "check_verdict" not in _types(events)


def test_the_frozen_tool_store_with_verdicts_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_VERDICTS)
    events = _read_back(connection)
    # It was written before a reply saved when its first text came, and
    # its replies before a reply had a stamp, so they are read without one.
    assert _first_texts(events) == []
    due = run(SqliteOutbox(connection, FakeClock(), LIMIT).due())
    assert isinstance(due, tuple) and due
    assert all(row.stamp is None for row in due)


def test_the_frozen_tool_store_with_stamps_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    events = _read_back(frozen(tmp_path, WITH_STAMPS))
    # It was written before a reply saved when its first text came, and
    # before a run saved its check's verdict.
    assert _first_texts(events) == []
    assert "check_verdict" not in _types(events)


def test_the_frozen_tool_store_with_both_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    events = _read_back(frozen(tmp_path, WITH_BOTH))
    # It was written before a reply saved when its first text came.
    assert _first_texts(events) == []


def test_the_frozen_tool_store_with_all_three_reads_as_this_code_would_write_it(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_ALL)
    expected, actions = fakes()
    from_file = run(
        everything(
            SqliteEventLog(connection, UPCASTERS, LIMIT),
            SqliteInbox(connection, LIMIT),
            SqliteOutbox(connection, FakeClock(), LIMIT),
            SqliteEffectLedger(connection, FakeClock(), LIMIT),
            actions,
        )
    )
    assert not any(isinstance(part, Failure) for part in from_file), from_file
    assert from_file == expected


def test_the_third_store_saves_both_ids_and_the_revision_on_each_run(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_REVISION)
    payloads = [
        json.loads(row[0])
        for row in connection.execute(
            "SELECT payload FROM events WHERE type = 'run_started'"
        )
    ]
    assert len(payloads) == 5
    for payload in payloads:
        assert payload["config_id"] == "c" * 64
        assert payload["portable_config_id"] == "p" * 64
        assert payload["code_revision"] == "unknown"


def test_the_second_store_saves_the_model_and_the_provider_on_each_request(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_MODEL)
    payloads = [
        json.loads(row[0])
        for row in connection.execute(
            "SELECT payload FROM events WHERE type = 'model_request'"
        )
    ]
    assert len(payloads) == 8
    for payload in payloads:
        assert payload["model"] == "made-up-1"
        assert payload["provider"] == "made-up"


@pytest.mark.parametrize(
    "text",
    [
        FIRST,
        WITH_MODEL,
        WITH_REVISION,
        WITH_ROUTES,
        WITH_CONTEXT,
        WITH_FLAGS,
        WITH_DECISIONS,
        WITH_VERDICTS,
        WITH_STAMPS,
        WITH_BOTH,
        WITH_ALL,
    ],
    ids=[
        "first",
        "with_model",
        "with_revision",
        "with_routes",
        "with_context",
        "with_flags",
        "with_decisions",
        "with_verdicts",
        "with_stamps",
        "with_both",
        "with_all",
    ],
)
def test_it_holds_every_tool_payload_and_an_effect_in_each_state(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    states = {row[0] for row in connection.execute("SELECT state FROM effects")}
    assert states == STATES
    payloads = [
        row[0]
        for row in connection.execute(
            "SELECT payload FROM events WHERE type IN ('tool_intent', 'tool_result')"
        )
    ]
    for piece in (
        '"action_class":"read"',
        '"effect_id":',
        '"full_output":',
        '"tainted":true',
        '"harness":"arguments_invalid"',
        '"harness":"unconfirmed"',
        '"harness":"not_run"',
        '"harness":"interrupted"',
    ):
        assert any(piece in payload for payload in payloads), piece
    types = {row[0] for row in connection.execute("SELECT type FROM events")}
    assert {"limit_hit", "cancelled", "tool_intent", "tool_result"} <= types


def test_the_sixth_store_marks_outside_text_and_says_each_intent_is_inward(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_FLAGS)
    rows = connection.execute(
        "SELECT type, payload FROM events WHERE type IN ('tool_intent', 'tool_result')"
    )
    payloads = [(kind, json.loads(payload)) for kind, payload in rows]
    intents = [payload for kind, payload in payloads if kind == "tool_intent"]
    changes = [payload for payload in intents if payload["action_class"] != "read"]
    assert changes and all(payload["outward"] is False for payload in changes)
    marked = [payload for _, payload in payloads if payload.get("outside")]
    assert marked and all(payload["tainted"] is True for payload in marked)


@pytest.mark.parametrize(
    "text", [WITH_FIRST_TEXT, WITH_ALL], ids=["with_first_text", "with_all"]
)
def test_a_store_with_first_text_saves_it_on_each_text_reply(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    rows = connection.execute(
        "SELECT payload FROM events WHERE type = 'model_response'"
    )
    replies = [json.loads(payload) for (payload,) in rows]
    texts = [
        reply
        for reply in replies
        if any(part["kind"] == "text" for part in reply["message"]["parts"])
    ]
    assert texts and len(texts) < len(replies)
    for reply in replies:
        assert (reply in texts) == isinstance(reply.get("first_text_ms"), int)


def test_the_seventh_store_saves_the_decision_and_its_rule_on_each_intent(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_DECISIONS)
    rows = connection.execute("SELECT payload FROM events WHERE type = 'tool_intent'")
    intents = [json.loads(payload) for (payload,) in rows]
    assert intents
    for intent in intents:
        assert intent["decision"] == "allow"
        assert intent["rule_id"] == f"allow_{intent['action_class']}"


@pytest.mark.parametrize(
    "text",
    [WITH_VERDICTS, WITH_BOTH, WITH_ALL],
    ids=["with_verdicts", "with_both", "with_all"],
)
def test_a_store_with_verdicts_saves_one_before_each_reply_with_its_footer(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    for session in SESSIONS:
        events = rows_as_events(connection, session)
        runs = {event.run_id for event in events if event.type == "run_end"}
        for run_id in runs:
            of_run = [event.type for event in events if event.run_id == run_id]
            assert of_run.count("check_verdict") == 1
            assert of_run[-3:] == ["check_verdict", "reply_ready", "run_end"]
        for event in events:
            if event.type == "reply_ready":
                assert "\n\n[Check: " in str(event.payload["text"])


@pytest.mark.parametrize(
    "text",
    [WITH_STAMPS, WITH_BOTH, WITH_ALL],
    ids=["with_stamps", "with_both", "with_all"],
)
def test_a_store_with_stamps_stamps_each_reply_and_no_notice(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    saved = [
        json.loads(outbound)
        for (outbound,) in connection.execute("SELECT outbound FROM outbox")
    ]
    replies = [row for row in saved if row["kind"] == "reply"]
    assert replies and all(row["stamp"]["sent_at"] for row in replies)
    assert all(row.get("stamp") is None for row in saved if row["kind"] != "reply")
