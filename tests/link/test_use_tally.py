"""Where each run belongs, and what a chat is called, as the log is read."""

import asyncio
from dataclasses import replace

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.core.event_types import READ_VERSION
from lamplighter.core.link.use_tally import (
    COMMENT,
    DELETED,
    OTHER,
    ChatFacts,
    OwnUse,
    Place,
    UseTally,
)
from lamplighter.ports import (
    COMMENT_CHANNEL,
    Failure,
    JsonObject,
    NewEvent,
    side_log_id,
)
from tests.span_kit import MadeUpLog


def tallied(log: MadeUpLog) -> UseTally:
    tally = UseTally()
    tally.add([replace(event, v=READ_VERSION[event.type]) for event in log.events])
    return tally


def begins(
    log: MadeUpLog, session: str, run_id: str, parent: tuple[str, str] | None = None
) -> None:
    started: dict[str, object] = {"channel": "terminal", "mode": None}
    if parent is not None:
        started["parent"] = {"session_id": parent[0], "run_id": parent[1]}
    log.add(session, None, "session_started", started)
    run = log.run(session, run_id)
    run.start()
    run.answered()
    run.end()


def message(log: MadeUpLog, session: str, text: str, **more: object) -> None:
    payload = {"text": text, "outside": False, "job_id": None, **more}
    log.add(session, "run-1", "user_message", payload)


def places(tally: UseTally) -> list[tuple[str, Place, bool]]:
    return [(each.run.run_id, each.place, each.helper) for each in tally.runs()]


def test_a_helper_s_run_belongs_to_the_chat_at_the_top() -> None:
    log = MadeUpLog()
    begins(log, "chat", "run-1")
    begins(log, "helper", "run-2", ("chat", "run-1"))
    begins(log, "deeper", "run-3", ("helper", "run-2"))
    tally = tallied(log)
    chat = Place("chat", "chat")
    assert places(tally) == [
        ("run-1", chat, False),
        ("run-2", chat, True),
        ("run-3", chat, True),
    ]
    assert [tally.parent_run(each.run) for each in tally.runs()] == ["run-1"] * 3


def test_work_on_a_comment_belongs_to_no_chat() -> None:
    log = MadeUpLog()
    log.add(
        "about-a-comment",
        None,
        "session_started",
        {"channel": COMMENT_CHANNEL, "mode": None},
    )
    message(log, "about-a-comment", "Shorter")
    run = log.run("about-a-comment", "run-1")
    run.start()
    run.answered()
    assert places(tallied(log)) == [("run-1", COMMENT, False)]


def test_an_answer_has_the_runs_of_its_helpers_and_no_other_answer_s() -> None:
    log = MadeUpLog()
    begins(log, "chat", "run-1")
    begins(log, "chat", "run-2")
    begins(log, "helper", "run-3", ("chat", "run-1"))
    begins(log, "deeper", "run-4", ("helper", "run-3"))
    begins(log, "other", "run-5")
    answers = tallied(log).answers("chat")
    assert {key: [run.run_id for run in runs] for key, runs in answers.items()} == {
        "run-1": ["run-1", "run-3", "run-4"],
        "run-2": ["run-2"],
    }
    assert tallied(log).answers("no-such") == {}


def test_a_job_s_run_belongs_to_the_job_its_first_message_names() -> None:
    log = MadeUpLog()
    log.add("sess-a", None, "session_started", {"channel": "jobs", "mode": None})
    message(log, "sess-a", "Go.", job_id="morning-brief")
    run = log.run("sess-a", "run-1")
    run.start()
    # Your own reply to a job's run stays with the job.
    message(log, "sess-a", "Thanks.")
    assert places(tallied(log)) == [("run-1", Place("job", "morning-brief"), False)]


def test_a_chat_is_called_by_its_name_or_else_its_first_words() -> None:
    log = MadeUpLog()
    log.add("sess-a", None, "session_started", {"channel": "terminal", "mode": None})
    message(log, "sess-a", "Which tea is best?")
    message(log, "sess-a", "And coffee?")
    assert tallied(log).chat("sess-a") == ChatFacts(
        "Which tea is best?", None, kept_here=False, outside=False
    )
    side = side_log_id("sess-a")
    named = {"session": "sess-a", "name": "Tea", "folder": "f1"}
    log.add(side, None, "session_named", named)
    assert tallied(log).chat("sess-a") == ChatFacts(
        "Tea", "f1", kept_here=False, outside=False
    )
    assert tallied(log).chat("sess-b") is None


def test_a_deleted_chat_leaves_only_what_it_had_spent() -> None:
    log = MadeUpLog()
    begins(log, "chat", "run-1")
    begins(log, "helper", "run-2", ("chat", "run-1"))
    row: JsonObject = {
        "at": 1_795_678_200_000,
        "model": "m",
        "label": "M",
        "micro_dollars": 5,
        "unpriced": 0,
        "runs": 1,
        "ms": 9,
    }
    gone: JsonObject = {"session": "chat", "events": 6, "spent": [row]}
    log.add("service", None, "session_deleted", gone)
    tally = tallied(log)
    # The helper's own events stay in the log, and name nothing any more.
    assert places(tally) == [("run-2", DELETED, True)]
    assert [(each.place, each.spent.micro_dollars) for each in tally.spends()] == [
        (DELETED, 5)
    ]
    assert tally.chat("chat") is None


def test_what_the_service_spent_outside_a_run_is_other_work() -> None:
    log = MadeUpLog()
    log.add("service", None, "spend_noted", {"micro_dollars": 40, "runs": 2})
    log.add("service", None, "spend_noted", {"micro_dollars": None, "runs": 1})
    found = [
        (each.place, each.spent.micro_dollars, each.spent.unpriced, each.spent.runs)
        for each in tallied(log).spends()
    ]
    assert found == [(OTHER, 40, 0, 2), (OTHER, 0, 1, 1)]


def test_a_chat_brought_back_is_counted_again_as_itself() -> None:
    async def scene() -> None:
        made = MadeUpLog()
        begins(made, "chat", "run-1")
        log = InMemoryEventLog({}, 200_000)
        saved = [
            NewEvent(e.type, READ_VERSION[e.type], e.payload, e.at, e.run_id, e.step)
            for e in made.events
            # The log takes a message only from its channel, and none is needed.
            if e.type != "user_message"
        ]
        assert not isinstance(await log.append("chat", saved, 0), Failure)
        use = OwnUse(log)
        gone: JsonObject = {"session": "chat", "events": 6, "spent": []}
        back = {"session": "chat"}
        at = made.events[0].at
        told = [
            NewEvent("session_deleted", 3, gone, at),
            NewEvent("session_brought_back", 1, back, at),
        ]
        assert not isinstance(await log.append("service", told[:1], 0), Failure)
        tally = await use.caught_up()
        assert not isinstance(tally, Failure)
        assert places(tally) == []
        assert not isinstance(await log.append("service", told[1:], 1), Failure)
        tally = await use.caught_up()
        assert not isinstance(tally, Failure)
        assert places(tally) == [("run-1", Place("chat", "chat"), False)]

    asyncio.run(scene())
