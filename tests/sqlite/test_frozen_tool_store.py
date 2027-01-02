"""The frozen stores of tool calls, as the loop wrote them, read the same now.

Each holds every event the loop writes for reads and changes, and an effect
row in each state the ledger can reach, as `tests/frozen_tool_samples.py`
made them. The first was made before a model request saved its model and
a failed tool its failure kind, the second before a run saved its
portable config id and its code revision, the third before runs had
routes, the fourth before a model request saved its size, and the fifth
before a result marked its outside text and an intent said whether it is
outward. The sixth was made before an intent saved the decision that let
its call run, and the seventh after. The eighth saved the hash of what a
request's history was shown under, but had none of the fifth's flags or the
seventh's decisions, and the ninth had both. The tenth saved when a reply's
first text came, the eleventh a run's check verdict, the twelfth a reply's
stamp, and the thirteenth the stamp and the hash. The fourteenth saved
verdicts and stamps, and the fifteenth those and the first text, but
neither the hash. The sixteenth saved verdicts, stamps and the hash but no
first text, and the seventeenth verdicts, stamps and whether others can see
what each call sends, but neither the first text nor the hash. These were
made on lines of work built side by side, so each is read back row for row
and read up through the upcasters. The eighteenth has all of them but
whether others can see a call, and reads as this code would write it with
that left out. The nineteenth was made after all of them, at layout
version 6, and reads up as this code would write it. The twentieth was made
at layout version 7, once sessions, messages, answers and run ends saved
what the owner link needs. None of these saved a request's output allowance
or cache marks, or a reply's footer apart from its text, so those are left
out before comparing. The last was made at layout version 9, once a reply
saved both, and is compared with what this code writes today. No store saved
what a reply would have cost with no cache or what was charged for it, so both
are left out for each. All were made before a request told its model which one
it is, so what this code writes to compare with them is written without that
text. All held a tool's fields sorted by name, so the text a request is shown
under is written so too.
"""

import dataclasses
import hashlib
import json
import sqlite3
from collections.abc import Sequence
from pathlib import Path
from typing import cast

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
from lamplighter.core import (
    MODEL_REQUEST,
    MODEL_RESPONSE,
    ROUTE_DECIDED,
    UPCASTERS,
    NamedModel,
    RunSpec,
)
from lamplighter.core.context_build import SHOWN_UNDER, NamedText, shown_under
from lamplighter.core.context_settings import ContextSettings
from lamplighter.core.event_types import (
    CHECK_VERDICT,
    READ_VERSION,
    REPLY_READY,
    SESSION_STARTED,
)
from lamplighter.core.harness_texts import LimitName, limit_notice
from lamplighter.core.prompt_front import Front
from lamplighter.core.reply_footer import above_footer
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    CLAIMS,
    CLAIMS_CHECK_HASH,
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    Action,
    Begun,
    EffectLedger,
    Event,
    EventLog,
    Failure,
    Inbox,
    Outbound,
    Outbox,
    ToolSpec,
)
from lamplighter.ports.json_text import canonical_json
from tests.fake_clock import FakeClock
from tests.frozen_tool_samples import write_tool_samples
from tests.sqlite.helpers import before_charges, opened, run

STORES = Path(__file__).parents[1] / "stores"
FIRST = STORES / "version_2_tools.sql"
WITH_MODEL = STORES / "version_2_tools_with_model.sql"
WITH_REVISION = STORES / "version_2_tools_with_revision.sql"
WITH_ROUTES = STORES / "version_2_routes.sql"
WITH_CONTEXT = STORES / "version_2_context.sql"
WITH_FLAGS = STORES / "version_2_flags.sql"
WITH_DECISIONS = STORES / "version_2_decisions.sql"
WITH_HASH = STORES / "version_2_built_under.sql"
WITH_DECISIONS_AND_HASH = STORES / "version_2_decisions_and_built_under.sql"
WITH_FIRST_TEXT = STORES / "version_3_tools.sql"
WITH_VERDICTS = STORES / "version_3_verdicts.sql"
WITH_STAMPS = STORES / "version_4_stamps.sql"
WITH_STAMPS_AND_HASH = STORES / "version_4_stamps_and_built_under.sql"
WITH_VERDICTS_AND_STAMPS = STORES / "version_5_verdicts_and_stamps.sql"
WITH_FIRST_TEXT_VERDICTS_AND_STAMPS = (
    STORES / "version_6_first_text_verdicts_and_stamps.sql"
)
WITH_VERDICTS_STAMPS_AND_HASH = STORES / "version_6_verdicts_stamps_and_built_under.sql"
WITH_SEEN = STORES / "version_5_seen_by_others.sql"
WITH_ALL = STORES / "version_6_first_text_verdicts_stamps_and_built_under.sql"
WITH_ALL_AND_SEEN = STORES / "version_6_seen_by_others.sql"
WITH_OWNER_LINK = STORES / "version_7_owner_link.sql"
WITH_FOOTER_APART = STORES / "version_9_footer_apart.sql"
# What the upcasters add to each event type, from each version it was saved at.
ADDED: dict[tuple[str, int], dict[str, object]] = {
    (RUN_STARTED, 1): {"private": False},
    (RUN_STARTED, 2): {"check": {"name": CLAIMS, "hash": CLAIMS_CHECK_HASH}},
    (RUN_STARTED, 3): {"attempt": 0},
    (MODEL_REQUEST, 1): {"model_name": None},
    (MODEL_REQUEST, 2): {"size_bytes": None, "estimate": None, "blobs": []},
    (MODEL_REQUEST, 3): {"built_under": None},
    (USER_MESSAGE, 1): {"outside": False, "job_id": None},
    (USER_MESSAGE, 2): {"repair": None},
    (REPLY_READY, 1): {"held": False, "repair": False, "own_text": None},
    (REPLY_READY, 2): {"differs": False},
    (CHECK_VERDICT, 1): {"tests": None},
    (SESSION_STARTED, 1): {"mode": None},
    (USER_MESSAGE, 3): {"channel": None, "skill": None},
    (APPROVAL_ANSWERED, 1): {"channel": None, "unexpected": False, "proof": None},
    (RUN_END, 1): {"second_look": []},
    (RUN_END, 2): {"job_ending": None},
}
# The replies of the frozen stores with verdicts end with a footer, which
# the upcaster gives apart; the first line of each starts like this.
OLD_FOOTER = "\n\n[Check: "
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


def _before_the_model_was_named(
    tools: tuple[ToolSpec, ...],
    spec: RunSpec,
    model: NamedModel,
    events: Sequence[Event],
) -> Front:
    return Front(tools, spec.system_texts)


def _before_one_was_singular(limit: LimitName, allowed: int) -> str:
    return limit_notice(limit, allowed).replace("limit of 1 step.", "limit of 1 steps.")


def _before_fields_kept_their_order(
    front: Front, context: ContextSettings, limit: int
) -> NamedText:
    shown = shown_under(front, context, limit)
    plain = canonical_json(json.loads(shown.text))
    data = plain.encode()
    handle = dataclasses.replace(
        shown.handle, sha256=hashlib.sha256(data).hexdigest(), size=len(data)
    )
    return NamedText(handle, plain)


@pytest.fixture
def as_the_stores_were_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the three texts that have changed since as the code wrote them then.

    A request did not say which model it is. That text counts in a request's
    size and its hash, so without this no request could be compared with one
    a store holds. A run that stopped at one step said "1 steps". The text a
    request is shown under had its fields sorted by name.
    """
    monkeypatch.setattr(
        "lamplighter.core.context_build.shown_under", _before_fields_kept_their_order
    )
    monkeypatch.setattr(
        "lamplighter.core.context_step.front_of", _before_the_model_was_named
    )
    monkeypatch.setattr(
        "lamplighter.core.next_move.limit_notice", _before_one_was_singular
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
        # Every store's three session_started are raised, since none holds
        # a mode, its four run_end, since none names a second look, and its
        # eight model_response, since none counts what was kept an hour.
        (FIRST, 5 + 8 + 5 + 4 + 3 + 4 + 8),
        (WITH_MODEL, 5 + 8 + 5 + 4 + 3 + 4 + 8),
        (WITH_REVISION, 5 + 8 + 5 + 4 + 3 + 4 + 8),
        # Every store's five run_started are raised, since none holds its
        # check, and its four reply_ready, since none says it was held.
        # From here on a store has five route_decided, which are raised since
        # they say `private` for `kept_here`.
        (WITH_ROUTES, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        # Every store before the hash has its eight model_request raised.
        (WITH_CONTEXT, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_FLAGS, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_DECISIONS, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_HASH, 5 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_DECISIONS_AND_HASH, 5 + 5 + 4 + 3 + 4 + 8 + 5),
        # A store with verdicts has its four check_verdict raised too.
        (WITH_VERDICTS, 5 + 8 + 5 + 4 + 4 + 3 + 4 + 8 + 5),
        (WITH_STAMPS, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_STAMPS_AND_HASH, 5 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_VERDICTS_AND_STAMPS, 5 + 8 + 5 + 4 + 4 + 3 + 4 + 8 + 5),
        (WITH_FIRST_TEXT, 5 + 8 + 5 + 4 + 3 + 4 + 8 + 5),
        (WITH_FIRST_TEXT_VERDICTS_AND_STAMPS, 5 + 8 + 5 + 4 + 4 + 3 + 4 + 8 + 5),
        (WITH_SEEN, 5 + 8 + 5 + 4 + 4 + 3 + 4 + 8 + 5),
        # Its four verdicts were saved before a verdict said what a
        # repository's tests found, its five messages before a message saved
        # its channel and skill, and its four replies before one saved its
        # footer apart. Its five run_started have the older name too.
        (WITH_VERDICTS_STAMPS_AND_HASH, 4 + 3 + 4 + 5 + 4 + 8 + 5 + 5),
    ],
    ids=[
        "first",
        "model",
        "revision",
        "routes",
        "sizes",
        "flags",
        "decisions",
        "hash",
        "decisions_and_hash",
        "verdicts",
        "stamps",
        "stamps_and_hash",
        "verdicts_and_stamps",
        "first_text",
        "first_text_verdicts_and_stamps",
        "seen",
        "verdicts_stamps_and_hash",
    ],
)
def test_an_older_store_reads_up_with_only_the_fields_each_upcaster_adds(
    tmp_path: Path, text: Path, raised: int
) -> None:
    # Before routes, each run was an ordinary one, on the one model of the
    # settings, which had no name. Before sizes, a request had no size, no
    # estimate and no blob of its own. Before the hash, a request named
    # nothing its history was shown under. Before the times of a message
    # were kept, each of its five messages was your own words, sent and seen
    # when saved. Before repairs, each run was a first attempt, no message
    # started a repair, and every reply was sent. Before a job's check ran
    # its repository's tests, no verdict said what they found. Before the
    # cache was kept for an hour, no reply's usage counted it. What is kept on
    # this Mac was called `private`. Nothing else of an event changes.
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
                extra.update(ADDED.get((row.type, version), {}))
                extra.update(
                    dict.fromkeys(FROM_AT.get((row.type, version), ()), row.at)
                )
            if row.type == REPLY_READY:
                extra["footer"] = old_footer(str(row.payload["text"]))
            if row.type == MODEL_RESPONSE:
                usage = cast(dict[str, object], row.payload["usage"])
                extra["usage"] = {**usage, "cache_write_hour": 0}
            saved = {**row.payload, **extra}
            if row.type in (RUN_STARTED, ROUTE_DECIDED):
                saved["kept_here"] = saved.pop("private")
            assert event.payload == saved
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


def test_the_frozen_tool_store_with_decisions_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_DECISIONS)
    log = SqliteEventLog(connection, {}, LIMIT)
    ended = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        # It was written before a run saved its check's verdict.
        assert "check_verdict" not in {event.type for event in read}
        ended += sum(event.type == "run_end" for event in read)
    assert ended == 4


def old_footer(text: str) -> str | None:
    """Give the footer in an older reply's text, or None when it has none."""
    _, found, rest = text.partition(OLD_FOOTER)
    return f"{found}{rest}".removeprefix("\n\n") if found else None


def without_footers(parts: Sequence[object]) -> list[object]:
    """Give what was read with each reply's own words, and no footer.

    The first four parts are the sessions' events and the tail, and the last
    is the outbox. A reply's footer reads otherwise since it was first saved
    apart, so the two are compared without it.
    """
    words: dict[str, str] = {}

    def bare(event: Event) -> Event:
        if event.type != REPLY_READY:
            return event
        text, footer = str(event.payload["text"]), event.payload["footer"]
        assert footer is None or isinstance(footer, str)
        words[text] = above_footer(text, footer)
        payload = {**event.payload, "text": words[text], "footer": None}
        return dataclasses.replace(event, payload=payload)

    events = [
        tuple(bare(event) for event in cast(tuple[Event, ...], part))
        for part in parts[:4]
    ]
    sent = tuple(
        dataclasses.replace(out, text=words[out.text])
        for out in cast(tuple[Outbound, ...], parts[-1])
    )
    return [*events, *parts[4:-1], sent]


def before_seen_by_others(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before intents said who sees a call.

    The first four parts are the sessions' events and the tail. An effect
    row of that time reads as this code would write it, since its action
    is read with `seen_by_others` equal to its `outward`.
    """
    events = [
        tuple(
            dataclasses.replace(
                event,
                payload={
                    k: v for k, v in event.payload.items() if k != "seen_by_others"
                },
            )
            if event.type == "tool_intent"
            else event
            for event in cast(tuple[Event, ...], part)
        )
        for part in expected[:4]
    ]
    return [*events, *expected[4:]]


def before_modes_saved(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a chat saved its first mode.

    The first four parts are the sessions' events and the tail. A first
    event of that time names no mode, which reads as `auto`, the mode
    these chats start in today. A message of that time names no channel,
    which the fold reads as the channel its session began on.
    """
    events = [
        tuple(_before_the_link(event) for event in cast(tuple[Event, ...], part))
        for part in expected[:4]
    ]
    return [*events, *expected[4:]]


def _before_the_link(event: Event) -> Event:
    # The fields a session's first event and a message gained with the
    # owner link, as code before it wrote them.
    if event.type == "session_started":
        return dataclasses.replace(event, payload={**event.payload, "mode": None})
    if event.type == "user_message":
        return dataclasses.replace(event, payload={**event.payload, "channel": None})
    return event


def before_shown_saved(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a request saved its shown text.

    The first four parts are the sessions' events and the tail. A request
    of that time listed only its named texts, and not the text it is shown
    under, which this code saves as a blob of its own media type.
    """
    events = [
        tuple(_before_shown(event) for event in cast(tuple[Event, ...], part))
        for part in expected[:4]
    ]
    return [*events, *expected[4:]]


def _before_shown(event: Event) -> Event:
    blobs = event.payload.get("blobs")
    if event.type not in ("model_request", "compaction_request") or not isinstance(
        blobs, list
    ):
        return event
    named = [
        blob
        for blob in blobs
        if not (isinstance(blob, dict) and blob.get("media_type") == SHOWN_UNDER)
    ]
    return dataclasses.replace(event, payload={**event.payload, "blobs": named})


# The sample runs' ends a check never judged, in today's words and in the
# saved codes the stores were written with.
_END_WORDS = {
    "the run ended because you stopped it.": "the run ended cancelled.",
    "the run ended because it took as many steps as one run may.": (
        "the run ended limit, steps."
    ),
}


def before_end_words(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a run's end was said in words.

    The first four parts are the sessions' events and the tail, and the last
    is the outbox. The verdict of a check that never ran, and the reply that
    carries it, said the end's saved codes then.
    """
    events = [
        tuple(_before_words(event) for event in cast(tuple[Event, ...], part))
        for part in expected[:4]
    ]
    *middle, due = expected[4:]
    sent = tuple(
        dataclasses.replace(row, text=_old_words(row.text))
        for row in cast(tuple[Outbound, ...], due)
    )
    return [*events, *middle, sent]


def _before_words(event: Event) -> Event:
    if event.type not in ("check_verdict", "reply_ready"):
        return event
    payload = json.loads(_old_words(json.dumps(event.payload)))
    return dataclasses.replace(event, payload=payload)


def _old_words(text: str) -> str:
    for new, old in _END_WORDS.items():
        text = text.replace(new, old)
    return text


def before_whole_requests(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a request saved all of itself.

    A request of that time saved neither its output allowance nor its cache
    marks, which this code saves so the request can be sent again exactly.
    """
    of_requests = ("model_request", "compaction_request")
    return _without(
        before_cost_with_no_cache(expected), of_requests, ("max_output", "cache_hints")
    )


def before_cost_with_no_cache(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a reply saved that cost.

    A reply saved before does not say what it would have cost with no cache,
    nor what the provider said it charged, and nobody can say either later.
    """
    of_replies = ("model_response", "compaction")
    bare = _without(expected, of_replies, ("cost_with_no_cache",))
    return [before_charges(part) for part in bare]


def _without(
    expected: Sequence[object], types: Sequence[str], fields: Sequence[str]
) -> list[object]:
    """Leave these fields out of the events of these types.

    The first four parts are the sessions' events and the tail.
    """

    def bare(event: Event) -> Event:
        if event.type not in types:
            return event
        kept = {key: value for key, value in event.payload.items() if key not in fields}
        return dataclasses.replace(event, payload=kept)

    events = [
        tuple(bare(event) for event in cast(tuple[Event, ...], part))
        for part in expected[:4]
    ]
    return [*events, *expected[4:]]


def before_read_targets(expected: Sequence[object]) -> list[object]:
    """Give what this code writes, as it was before a read's intent named its target.

    The first four parts are the sessions' events and the tail. A read's
    intent is the one with no `effect_id`; one of that time has no
    `target`, and the account of what left the Mac names its tool instead.
    """
    events = [
        tuple(
            dataclasses.replace(
                event,
                payload={k: v for k, v in event.payload.items() if k != "target"},
            )
            if event.type == "tool_intent" and "effect_id" not in event.payload
            else event
            for event in cast(tuple[Event, ...], part)
        )
        for part in expected[:4]
    ]
    return [*events, *expected[4:]]


def test_the_frozen_tool_store_with_the_hash_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_HASH)
    log = SqliteEventLog(connection, {}, LIMIT)
    intents = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            # It was written by code that had no flags and no decisions.
            assert "outside" not in event.payload and "outward" not in event.payload
            assert "decision" not in event.payload
            intents += event.type == "tool_intent"
    assert intents > 0


@pytest.mark.parametrize(
    "text",
    [WITH_DECISIONS_AND_HASH, WITH_STAMPS_AND_HASH],
    ids=["decisions_and_hash", "stamps_and_hash"],
)
def test_a_store_with_the_hash_but_no_verdicts_reads_back_what_its_rows_hold(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    log = SqliteEventLog(connection, {}, LIMIT)
    ended = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        # It was written before a run saved its check's verdict.
        assert "check_verdict" not in {event.type for event in read}
        ended += sum(event.type == "run_end" for event in read)
    assert ended == 4


@pytest.mark.parametrize(
    "text",
    [
        WITH_VERDICTS,
        WITH_VERDICTS_AND_STAMPS,
        WITH_FIRST_TEXT_VERDICTS_AND_STAMPS,
        WITH_SEEN,
    ],
    ids=["verdicts", "verdicts_and_stamps", "first_text_verdicts_and_stamps", "seen"],
)
def test_a_store_with_verdicts_but_no_hash_reads_back_what_its_rows_hold(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    log = SqliteEventLog(connection, {}, LIMIT)
    asked = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        for event in read:
            if event.type == MODEL_REQUEST:
                # It was written before a request saved the hash.
                asked += 1
                assert event.v == 3 and "built_under" not in event.payload
    assert asked == 8


def test_the_frozen_tool_store_with_first_text_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_FIRST_TEXT)
    log = SqliteEventLog(connection, {}, LIMIT)
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        # It was written before a run saved its check's verdict, and before
        # a request saved the hash.
        assert "check_verdict" not in {event.type for event in read}
        for event in read:
            assert "built_under" not in event.payload


def test_the_store_with_verdicts_stamps_and_hash_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_VERDICTS_STAMPS_AND_HASH)
    log = SqliteEventLog(connection, {}, LIMIT)
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        # It was written before a reply saved when its first text came.
        for event in read:
            assert "first_text_ms" not in event.payload


def test_the_frozen_tool_store_with_stamps_reads_back_what_its_rows_hold(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_STAMPS)
    log = SqliteEventLog(connection, {}, LIMIT)
    ended = 0
    for session in SESSIONS:
        read = run(log.read(session, 0))
        assert not isinstance(read, Failure), read
        assert list(read) == rows_as_events(connection, session)
        # It was written before a run saved its check's verdict.
        assert "check_verdict" not in {event.type for event in read}
        ended += sum(event.type == "run_end" for event in read)
    assert ended == 4


def read_through_this_code(
    connection: sqlite3.Connection, actions: Sequence[Action]
) -> tuple[object, ...]:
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
    return from_file


@pytest.mark.usefixtures("as_the_stores_were_written")
def test_the_frozen_tool_store_with_all_reads_as_this_code_would_write_it(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_ALL)
    written, actions = fakes()
    # Its intents were saved before they said who sees a call.
    expected = before_end_words(
        before_whole_requests(
            before_shown_saved(
                before_read_targets(before_seen_by_others(before_modes_saved(written)))
            )
        )
    )
    read = read_through_this_code(connection, actions)
    assert without_footers(read) == without_footers(expected)
    saved = [
        json.loads(action)
        for (action,) in connection.execute("SELECT action FROM effects")
    ]
    assert saved and all("seen_by_others" not in action for action in saved)


@pytest.mark.usefixtures("as_the_stores_were_written")
def test_the_frozen_tool_store_with_seen_by_others_reads_as_this_code_would_write_it(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_ALL_AND_SEEN)
    written, actions = fakes()
    expected = before_end_words(
        before_whole_requests(
            before_shown_saved(before_read_targets(before_modes_saved(written)))
        )
    )
    read = read_through_this_code(connection, actions)
    assert without_footers(read) == without_footers(expected)


@pytest.mark.usefixtures("as_the_stores_were_written")
def test_the_frozen_tool_store_of_layout_7_reads_as_this_code_writes_it(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_OWNER_LINK)
    written, actions = fakes()
    expected = before_end_words(
        before_whole_requests(
            before_shown_saved(before_read_targets(before_modes_saved(written)))
        )
    )
    read = read_through_this_code(connection, actions)
    assert without_footers(read) == without_footers(expected)


@pytest.mark.usefixtures("as_the_stores_were_written")
def test_the_newest_frozen_tool_store_reads_as_this_code_writes_it(
    tmp_path: Path,
) -> None:
    connection = frozen(tmp_path, WITH_FOOTER_APART)
    written, actions = fakes()
    expected = before_cost_with_no_cache(written)
    assert list(read_through_this_code(connection, actions)) == expected
    # Every event was saved at the version read today, so no upcaster runs, but
    # for a run's end, saved before a job's run said how the job went, and for
    # the two that say `private` for `kept_here`.
    saved_at = {**READ_VERSION, RUN_END: 2, RUN_STARTED: 4, ROUTE_DECIDED: 1}
    for session in SESSIONS:
        for event in rows_as_events(connection, session):
            assert event.v == saved_at[event.type], (event.type, event.v)


@pytest.mark.parametrize(
    "text",
    [WITH_SEEN, WITH_ALL_AND_SEEN, WITH_OWNER_LINK, WITH_FOOTER_APART],
    ids=["seen", "all_and_seen", "owner_link", "footer_apart"],
)
def test_a_store_with_seen_by_others_saves_it_on_each_intent_and_action(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    intents = [
        json.loads(payload)
        for (payload,) in connection.execute(
            "SELECT payload FROM events WHERE type = 'tool_intent'"
        )
    ]
    actions = [
        json.loads(action)
        for (action,) in connection.execute("SELECT action FROM effects")
    ]
    # Every made-up tool here keeps what it is sent on this machine.
    for saved in (intents, actions):
        assert saved and all(each["seen_by_others"] is False for each in saved)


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
        WITH_HASH,
        WITH_DECISIONS_AND_HASH,
        WITH_VERDICTS,
        WITH_STAMPS,
        WITH_STAMPS_AND_HASH,
        WITH_VERDICTS_AND_STAMPS,
        WITH_FIRST_TEXT,
        WITH_FIRST_TEXT_VERDICTS_AND_STAMPS,
        WITH_VERDICTS_STAMPS_AND_HASH,
        WITH_SEEN,
        WITH_ALL,
        WITH_ALL_AND_SEEN,
        WITH_OWNER_LINK,
        WITH_FOOTER_APART,
    ],
    ids=[
        "first",
        "with_model",
        "with_revision",
        "with_routes",
        "with_context",
        "with_flags",
        "with_decisions",
        "with_hash",
        "with_decisions_and_hash",
        "with_verdicts",
        "with_stamps",
        "with_stamps_and_hash",
        "with_verdicts_and_stamps",
        "with_first_text",
        "with_first_text_verdicts_and_stamps",
        "with_verdicts_stamps_and_hash",
        "with_seen",
        "with_all",
        "with_all_and_seen",
        "with_owner_link",
        "with_footer_apart",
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
    [
        WITH_VERDICTS,
        WITH_VERDICTS_AND_STAMPS,
        WITH_FIRST_TEXT_VERDICTS_AND_STAMPS,
        WITH_VERDICTS_STAMPS_AND_HASH,
        WITH_SEEN,
        WITH_ALL,
        WITH_ALL_AND_SEEN,
        WITH_OWNER_LINK,
        WITH_FOOTER_APART,
    ],
    ids=[
        "verdicts",
        "verdicts_and_stamps",
        "first_text_verdicts_and_stamps",
        "verdicts_stamps_and_hash",
        "seen",
        "all",
        "all_and_seen",
        "owner_link",
        "footer_apart",
    ],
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
            if event.type == "reply_ready" and "footer" not in event.payload:
                assert OLD_FOOTER in str(event.payload["text"])


@pytest.mark.parametrize(
    "text",
    [
        WITH_STAMPS,
        WITH_STAMPS_AND_HASH,
        WITH_VERDICTS_AND_STAMPS,
        WITH_FIRST_TEXT_VERDICTS_AND_STAMPS,
        WITH_VERDICTS_STAMPS_AND_HASH,
        WITH_SEEN,
        WITH_ALL,
        WITH_ALL_AND_SEEN,
        WITH_OWNER_LINK,
        WITH_FOOTER_APART,
    ],
    ids=[
        "stamps",
        "stamps_and_hash",
        "verdicts_and_stamps",
        "first_text_verdicts_and_stamps",
        "verdicts_stamps_and_hash",
        "seen",
        "all",
        "all_and_seen",
        "owner_link",
        "footer_apart",
    ],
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


def test_the_ninth_store_saves_the_decision_and_the_hash(tmp_path: Path) -> None:
    connection = frozen(tmp_path, WITH_DECISIONS_AND_HASH)
    rows = connection.execute(
        "SELECT type, v, payload FROM events"
        " WHERE type IN ('tool_intent', 'model_request')"
    )
    found = [(kind, v, json.loads(payload)) for kind, v, payload in rows]
    intents = [payload for kind, _, payload in found if kind == "tool_intent"]
    requests = [(v, payload) for kind, v, payload in found if kind == "model_request"]
    assert intents and all(intent["decision"] == "allow" for intent in intents)
    assert len(requests) == 8
    assert all(v == 4 and payload["built_under"] for v, payload in requests)


@pytest.mark.parametrize(
    "text",
    [
        WITH_STAMPS_AND_HASH,
        WITH_VERDICTS_STAMPS_AND_HASH,
        WITH_ALL,
        WITH_ALL_AND_SEEN,
        WITH_OWNER_LINK,
        WITH_FOOTER_APART,
    ],
    ids=[
        "stamps_and_hash",
        "verdicts_stamps_and_hash",
        "all",
        "all_and_seen",
        "owner_link",
        "footer_apart",
    ],
)
def test_a_store_with_the_hash_saves_it_on_each_request(
    tmp_path: Path, text: Path
) -> None:
    connection = frozen(tmp_path, text)
    requests = [
        (v, json.loads(payload))
        for v, payload in connection.execute(
            "SELECT v, payload FROM events WHERE type = 'model_request'"
        )
    ]
    assert len(requests) == 8
    assert all(v == 4 and payload["built_under"] for v, payload in requests)


@pytest.mark.parametrize(
    "text",
    [
        WITH_FIRST_TEXT,
        WITH_FIRST_TEXT_VERDICTS_AND_STAMPS,
        WITH_ALL,
        WITH_ALL_AND_SEEN,
        WITH_OWNER_LINK,
        WITH_FOOTER_APART,
    ],
    ids=[
        "first_text",
        "first_text_verdicts_and_stamps",
        "all",
        "all_and_seen",
        "owner_link",
        "footer_apart",
    ],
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
