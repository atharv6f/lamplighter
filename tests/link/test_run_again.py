"""`run.again`: a chat's run done again, as its last message sent again."""

import dataclasses
from collections.abc import Sequence
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.adapters.sqlite import (
    SqliteChangeStore,
    SqliteFindingStore,
    SqliteJobLedger,
)
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.app.link.feed import Feed
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.run_again import (
    CAP_REACHED,
    LOCAL_MODEL_DOWN,
    NO_MESSAGE,
    NO_RUN,
    NOT_YOURS,
    REHEARSAL,
)
from lamplighter.app.link.sessions import ACTS
from lamplighter.core.event_types import CHAT_MODEL_SET
from lamplighter.core.link import Outside
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    AboutThing,
    Event,
    Failure,
    HowToAnswer,
    Inbound,
    OccurrenceRow,
    ScheduledJob,
    inbound_event_id,
    side_log_id,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.version_kit import put_in_use, version_stores
from tests.saved_jobs_kit import store_of
from tests.schedule_kit import NO_REPOS, job
from tests.settings_text import GOOD, with_paid_first
from tests.store_samples import PHOTO, REPORT

ABOUT = AboutThing("job", "notes")
DONE: JsonObject = {"reason": "done", "detail": "", "second_look": []}


def _said(log: Log, text: str, run_id: str, outside: bool = False) -> Event:
    payload: JsonObject = {
        "text": text,
        "outside": outside,
        "sent_at": "2026-11-26T09:00:00Z",
        "received_at": "2026-11-26T09:00:00Z",
        "job_id": None,
        "repair": None,
        "channel": "mac",
        "skill": "made-up-skill",
        "images": [to_plain(PHOTO)],
        "files": [to_plain(REPORT)],
        "about": to_plain(ABOUT),
    }
    return log.in_run(USER_MESSAGE, payload, run_id)


def _bench(
    tmp_path: Path, *, open_run: bool = False, kept_here: bool = False
) -> ChatBench:
    # Two runs of one chat. The first has two messages; the second asked
    # for the made-up skill and ends unless the test keeps it open.
    made = chat_bench(tmp_path)
    log = Log()
    events = [
        log.started("mac"),
        log.run("run-1", kept_here=kept_here),
        _said(log, "Plan the week.", "run-1"),
        _said(log, "And the weekend.", "run-1", outside=True),
        log.in_run(RUN_END, DONE, "run-1"),
        log.run("run-2", kept_here=kept_here),
        _said(log, "Hello.", "run-2"),
    ]
    if not open_run:
        events.append(log.in_run(RUN_END, DONE, "run-2"))
    run(save_made(made.log, *events))
    return made


def _again(
    bench: ChatBench,
    run_id: str = "run-1",
    on_this_mac: bool | None = None,
    request_id: str = "req-1",
) -> object:
    params = records.RunAgainParams(
        run=run_id, on_this_mac=on_this_mac, request_id=request_id
    )
    return run(bench.runner(ACTS).run("run.again", params, CLIENT))


def _waiting(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def _refused(found: object, reason: str, text: str) -> None:
    assert isinstance(found, Refusal), found
    assert (found.reason, found.message.text) == (reason, text)
    assert found.effect == "none"


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return _bench(tmp_path)


def test_the_run_s_newest_message_is_sent_again_in_its_session(
    bench: ChatBench,
) -> None:
    answer = _again(bench)
    assert isinstance(answer, dict), answer
    assert answer["session"] == Log().session
    (row,) = _waiting(bench)
    assert (row.channel, row.native_id, row.conversation) == (
        "mac",
        "req-1",
        Log().session,
    )
    assert (row.text, row.outside, row.skill) == (
        "And the weekend.",
        True,
        "made-up-skill",
    )
    assert (row.images, row.files, row.about) == ((PHOTO,), (REPORT,), ABOUT)
    assert not row.on_this_mac and not row.kept_here
    assert bench.hub.waiting_told == 1


def test_an_answer_you_pressed_is_sent_again_as_pressed(tmp_path: Path) -> None:
    made, log = chat_bench(tmp_path), Log()
    started = [log.started("mac"), log.run("run-1")]
    said = _said(log, "Sam Ortiz", "run-1")
    pressed = dataclasses.replace(
        said, payload={**said.payload, "answers": "s/1/0/asked"}
    )
    run(save_made(made.log, *started, pressed, log.in_run(RUN_END, DONE, "run-1")))
    assert isinstance(_again(made), dict)
    (row,) = _waiting(made)
    # Its words are the model's, so they never count as typed.
    assert row.answers == "s/1/0/asked"


def test_answers_you_marked_are_sent_again_apart_from_your_words(
    tmp_path: Path,
) -> None:
    made, log = chat_bench(tmp_path), Log()
    started = [log.started("mac"), log.run("run-1")]
    said = _said(log, "Two rooms.", "run-1")
    marks = {"answers": "s/1/0/asked", "picked": ["A lower rent", "An open day"]}
    marked = dataclasses.replace(said, payload={**said.payload, **marks})
    run(save_made(made.log, *started, marked, log.in_run(RUN_END, DONE, "run-1")))
    assert isinstance(_again(made), dict)
    (row,) = _waiting(made)
    assert row.picked == ("A lower rent", "An open day") and row.text == "Two rooms."


def test_it_is_answered_as_the_chat_is_set_now(bench: ChatBench) -> None:
    set_now = Log().answering("deep", "short")
    bench.save(set_now.session_id, set_now.type, set_now.payload)
    _again(bench)
    assert [row.how for row in _waiting(bench)] == [HowToAnswer("deep", "short")]


def test_a_repeat_saves_one_row(bench: ChatBench) -> None:
    first = _again(bench)
    assert _again(bench) == first
    assert len(_waiting(bench)) == 1
    assert inbound_event_id("mac", "req-1") in {
        inbound_event_id(row.channel, row.native_id) for row in _waiting(bench)
    }


def test_asked_to_stay_on_this_mac_the_row_says_so(bench: ChatBench) -> None:
    _again(bench, on_this_mac=True)
    assert [row.on_this_mac for row in _waiting(bench)] == [True]


def test_a_run_never_saved_or_with_no_message_is_no_such(
    tmp_path: Path, bench: ChatBench
) -> None:
    _refused(_again(bench, "run-none"), "no_such", NO_RUN)
    made = chat_bench(tmp_path / "bare")
    log = Log()
    bare = (log.started("mac"), log.run("run-1"), log.in_run(RUN_END, DONE, "run-1"))
    run(save_made(made.log, *bare))
    _refused(_again(made), "no_such", NO_MESSAGE)
    assert _waiting(bench) == [] and _waiting(made) == []


def test_while_the_chat_has_a_run_open_it_is_refused(tmp_path: Path) -> None:
    made = _bench(tmp_path, open_run=True)
    found = _again(made)
    assert isinstance(found, Refusal), found
    assert found.reason == "work_going_on"
    assert "this chat" in found.message.text
    assert _waiting(made) == []


def test_a_helper_s_run_is_not_yours_to_run_again(tmp_path: Path) -> None:
    made = chat_bench(tmp_path)
    log = Log()
    parent: JsonObject = {
        "session_id": "sess-parent",
        "run_id": "run-0",
        "intent_seq": 2,
        "kind": "explorer",
        "depth": 1,
    }
    started = log.started("sub_run", parent=parent)
    run(save_made(made.log, started, log.run("run-1"), _said(log, "Look.", "run-1")))
    _refused(_again(made), "bad_request", NOT_YOURS)


def test_at_the_dollars_cap_nothing_is_saved_unless_kept_on_this_mac(
    bench: ChatBench,
) -> None:
    bench.day.micro_dollars = 5_000_000
    _refused(_again(bench), "cap_reached", CAP_REACHED)
    assert _waiting(bench) == [] and bench.requests() == 0
    assert isinstance(_again(bench, on_this_mac=True, request_id="req-2"), dict)
    assert [row.on_this_mac for row in _waiting(bench)] == [True]


def test_at_the_runs_cap_even_a_run_kept_on_this_mac_is_refused(
    bench: ChatBench,
) -> None:
    bench.day.runs = 10
    _refused(_again(bench, on_this_mac=True), "cap_reached", CAP_REACHED)
    assert _waiting(bench) == []


def test_kept_on_this_mac_with_its_model_down_it_is_refused(bench: ChatBench) -> None:
    bench.service.local_model_up = False
    _refused(_again(bench, on_this_mac=True), "local_model_down", LOCAL_MODEL_DOWN)
    assert isinstance(_again(bench, request_id="req-2"), dict)


def test_a_chat_s_own_model_runs_again_whether_or_not_the_main_one_is_up(
    bench: ChatBench,
) -> None:
    own: JsonObject = {"session": Log().session, "to": "other", "client": "Made-up"}
    bench.save(side_log_id(Log().session), CHAT_MODEL_SET, own)
    bench.service.local_model_up = False
    assert isinstance(_again(bench, on_this_mac=True), dict)


def test_a_kept_chat_s_run_needs_its_model_and_stays_kept(
    tmp_path: Path,
) -> None:
    made = _bench(tmp_path, kept_here=True)
    made.service.local_model_up = False
    _refused(_again(made), "local_model_down", LOCAL_MODEL_DOWN)
    made.service.local_model_up = True
    _again(made, request_id="req-2")
    assert [row.kept_here for row in _waiting(made)] == [True]


def test_a_message_over_the_inbox_bound_now_is_too_large(bench: ChatBench) -> None:
    # The bound may have been lowered since the message was first saved.
    parts = dataclasses.replace(bench.parts, max_record_bytes=50)
    version = bench.context.own.get(VersionStores)
    context = dataclasses.replace(bench.context, own=OwnParts([parts, version]))
    found = _again(dataclasses.replace(bench, context=context))
    assert isinstance(found, Refusal) and found.reason == "too_large", found
    assert _waiting(bench) == []


# A job's run: a run by hand of the job in force now.

NOTES = job("notes", every_minutes=60)
KEPT_NOTES = dataclasses.replace(NOTES, kept_here=True, channel="terminal")


def _job_bench(
    tmp_path: Path,
    *jobs: ScheduledJob,
    rehearsal: bool = False,
    settings: str | None = None,
) -> ChatBench:
    # A job's session with the job's run and your reply's, both ended, its
    # job found by the ledger's lookup, and the jobs saved in a store of its own.
    made = chat_bench(tmp_path)
    log = Log()
    events = (
        log.started("jobs"),
        log.run("run-1", trigger="job"),
        log.in_run(RUN_END, DONE, "run-1"),
        log.run("run-2"),
        _said(log, "And the one before?", "run-2"),
        log.in_run(RUN_END, DONE, "run-2"),
    )
    run(save_made(made.log, *events))
    digest = records.JobName(job="notes", kept_here=False, rehearsal=rehearsal)

    async def outside(session_id: str, own: Sequence[Event]) -> Outside:
        del session_id, own
        return Outside(job=digest)

    parts_of_jobs = JobsParts(
        SqliteJobLedger(made.connection),
        store_of(*jobs),
        tmp_path,
        NO_REPOS,
        InMemoryRolloutLedger(),
        SqliteChangeStore(made.connection),
        SqliteFindingStore(made.connection),
    )
    parts = dataclasses.replace(made.context.feed.parts, outside=outside)
    version = version_stores(tmp_path / "version", settings or GOOD)
    if settings is not None:
        put_in_use(version)
    context = dataclasses.replace(
        made.context,
        feed=Feed(parts, 0),
        own=OwnParts([made.parts, parts_of_jobs, version]),
    )
    return dataclasses.replace(made, context=context)


def _rows(bench: ChatBench) -> tuple[OccurrenceRow, ...]:
    found = run(SqliteJobLedger(bench.connection).unsettled())
    assert not isinstance(found, Failure), found
    return found


def test_a_job_s_run_is_run_again_by_hand_in_a_session_of_its_own(
    tmp_path: Path,
) -> None:
    bench = _job_bench(tmp_path, NOTES)
    answer = _again(bench)
    assert isinstance(answer, dict), answer
    (row,) = _rows(bench)
    assert (row.job_id, row.mode, row.state) == ("notes", "by_hand", "running")
    assert answer["session"] == row.session_id != Log().session
    assert not row.on_this_mac
    # A second one in the same second takes the next second: no clash.
    assert isinstance(_again(bench, request_id="req-2"), dict)
    assert len({one.key for one in _rows(bench)}) == 2
    assert _waiting(bench) == []


def test_your_reply_s_run_in_a_job_s_session_is_your_message_sent_again(
    tmp_path: Path,
) -> None:
    bench = _job_bench(tmp_path, NOTES)
    answer = _again(bench, "run-2")
    assert isinstance(answer, dict), answer
    assert [row.text for row in _waiting(bench)] == ["And the one before?"]
    assert answer["session"] == Log().session
    # The job itself isn't run.
    assert _rows(bench) == ()


def test_a_job_s_run_kept_on_this_mac_says_so_in_its_row(tmp_path: Path) -> None:
    bench = _job_bench(tmp_path, NOTES)
    bench.day.micro_dollars = 5_000_000
    _refused(_again(bench), "cap_reached", CAP_REACHED)
    assert _rows(bench) == ()
    assert isinstance(_again(bench, on_this_mac=True, request_id="req-2"), dict)
    assert [row.on_this_mac for row in _rows(bench)] == [True]


def test_a_job_s_own_model_says_whether_its_run_by_hand_costs_money(
    tmp_path: Path,
) -> None:
    here = dataclasses.replace(NOTES, model="local")
    bench = _job_bench(tmp_path, here, settings=with_paid_first())
    bench.day.micro_dollars = 5_000_000
    assert isinstance(_again(bench), dict)
    assert len(_rows(bench)) == 1


def test_a_job_that_was_removed_is_no_such(tmp_path: Path) -> None:
    bench = _job_bench(tmp_path)
    found = _again(bench)
    assert isinstance(found, Refusal) and found.reason == "no_such", found
    assert _rows(bench) == ()


def test_a_kept_job_needs_the_model_on_this_mac(tmp_path: Path) -> None:
    bench = _job_bench(tmp_path, KEPT_NOTES)
    bench.service.local_model_up = False
    _refused(_again(bench), "local_model_down", LOCAL_MODEL_DOWN)
    assert _rows(bench) == ()


def test_a_rehearsal_s_run_is_not_run_again(tmp_path: Path) -> None:
    bench = _job_bench(tmp_path, NOTES, rehearsal=True)
    _refused(_again(bench), "bad_request", REHEARSAL)
    assert _rows(bench) == ()
