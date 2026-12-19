"""`machinery.get`: how the machinery ran over some days, its sizes and its programs."""

import dataclasses
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryMemoryStore
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.app.launch_agents import LaunchAgents
from lamplighter.app.launchd import Ran, plist_path
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.machinery_get import BAD_DAYS, machinery_get
from lamplighter.app.link.wire_developer import DeveloperParts, MachineryParts
from lamplighter.core.event_types import (
    COMPACTION,
    COMPACTION_REQUEST,
    CONTEXT_TRIMMED,
    MODEL_REQUEST,
    MODEL_RESPONSE,
)
from lamplighter.ports import (
    RUN_END,
    Event,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    StopReason,
    TextPart,
    ToolCallPart,
    Usage,
    event_id_for,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.made_events import Log
from tests.link.test_notices import context_of
from tests.link.test_session_reads import run
from tests.run_history import reply_payload
from tests.sqlite.helpers import opened

# The service's clock reads this day; the days asked for end on it.
TODAY = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
LOCAL = "made-up-local-model"
PAID = "made-up-paid-model"
_REPEATED: JsonObject = {"reason": "failed", "detail": "repeated_call"}
_DONE: JsonObject = {"reason": "done", "detail": ""}


def _on(event: Event, day: str) -> Event:
    return dataclasses.replace(event, at=f"{day}{event.at[10:]}")


def _asked(log: Log, model: str) -> Event:
    # The counts read the model from the request, whatever run it is in.
    payload: JsonObject = {"model_name": model, "model": model}
    return log.in_run(MODEL_REQUEST, payload)


def _replied(log: Log, first_ms: int | None, read: int = 0) -> Event:
    usage = Usage(input_uncached=100 - read, cache_read=read, cache_write=0, output=5)
    payload = reply_payload((TextPart(text="Made-up answer."),), "end", usage, 40, None)
    if first_ms is not None:
        payload = {**payload, "first_text_ms": first_ms}
    return log.in_run(MODEL_RESPONSE, payload)


def _summary_asked(log: Log) -> Event:
    payload: JsonObject = {"model_name": LOCAL, "model": LOCAL, "cut": 3}
    return log.in_run(COMPACTION_REQUEST, payload, run_id="run-3")


def _compaction(log: Log, summary: bool) -> Event:
    # A summary in force stops by itself with its text; a failed one is cut.
    reason: StopReason = "end" if summary else "max_output"
    usage = Usage(input_uncached=10, cache_read=0, cache_write=0, output=5)
    reply = reply_payload((TextPart(text="Made-up summary."),), reason, usage, 1, None)
    return log.in_run(COMPACTION, {**reply, "cut": 3}, run_id="run-3")


def _days() -> list[Event]:
    # The local model's first replies are on a day past the period; in it,
    # it answers slower. The paid model is read from its cache.
    log = Log()
    old = "2026-11-20"
    early = [log.started(), log.run("run-1")]
    for first in (400, 600) * 5:
        early += [_asked(log, LOCAL), _replied(log, first)]
    early.append(log.in_run(RUN_END, _DONE))
    out_of_reach = [
        _on(event, "2026-12-02")
        for event in [
            log.run("run-2"),
            _asked(log, PAID),
            _replied(log, None, read=50),
            log.in_run(RUN_END, _REPEATED, run_id="run-2"),
        ]
    ]
    within = [
        _on(event, "2026-12-03")
        for event in [
            log.run("run-3"),
            _asked(log, LOCAL),
            _replied(log, 2_000),
            _asked(log, LOCAL),
            _replied(log, 3_000),
            _asked(log, LOCAL),
            _replied(log, 10_000),
            _asked(log, PAID),
            _replied(log, None, read=60),
            log.in_run(CONTEXT_TRIMMED, {"upto": 3, "blobs": []}, run_id="run-3"),
            _summary_asked(log),
            _compaction(log, summary=True),
            _summary_asked(log),
            _compaction(log, summary=False),
            log.in_run(RUN_END, _REPEATED, run_id="run-3"),
        ]
    ]
    return [*(_on(e, old) for e in early), *out_of_reach, *within]


async def _save(log: EventLog, events: Sequence[Event]) -> None:
    # A reply names the request it answers, as the loop saves it.
    asked = 0
    for event in events:
        if event.type in (MODEL_REQUEST, COMPACTION_REQUEST):
            asked = event.seq
        replying = event.type in (MODEL_RESPONSE, COMPACTION)
        new = NewEvent(
            type=event.type,
            v=event.v,
            payload=event.payload,
            at=event.at,
            run_id=event.run_id,
            cause=event_id_for(event.session_id, asked) if replying else None,
        )
        saved = await log.append(event.session_id, [new], event.seq - 1)
        assert saved == event.seq, saved


def _context(
    tmp_path: Path, agents: LaunchAgents | None = None, local: str | None = LOCAL
) -> LinkContext:
    folder = tmp_path / "store"
    folder.mkdir(parents=True)
    connection = opened(folder / "state.db")
    log = SqliteEventLog(connection, {}, 1_000_000)
    run(_save(log, _days()))
    clock = FakeClock()
    clock.wall = TODAY
    blobs = FileBlobStore(folder / "blobs", clock, 1_000_000)
    assert not isinstance(run(blobs.put(b"made-up body", "text/plain")), Failure)
    machinery = MachineryParts(
        connection=connection,
        folder=folder,
        blobs=blobs,
        agents=agents,
        local_model=local,
    )
    parts = DeveloperParts(
        memory=InMemoryMemoryStore(),
        jobs=InMemoryJobLedger(),
        bench=None,
        machinery=machinery,
    )
    context = dataclasses.replace(context_of(log), own=OwnParts([parts]))
    return dataclasses.replace(context, clock=clock)


def _got(
    context: LinkContext, days: int | None = None
) -> records.MachineryGetReturns | Refusal | Failure:
    return run(machinery_get(context, records.MachineryGetParams(days=days)))


def _found(
    context: LinkContext, days: int | None = None
) -> records.MachineryGetReturns:
    found = _got(context, days)
    assert isinstance(found, records.MachineryGetReturns), found
    return found


def test_the_last_seven_days_are_counted_by_default(tmp_path: Path) -> None:
    found = _found(_context(tmp_path))
    # The days from 3 to 9 December: the run on the 2nd is out of reach.
    models = {day.model: day for day in found.models}
    assert set(models) == {LOCAL, PAID}
    # Three steps and two summary calls on the model on this Mac.
    assert models[LOCAL].calls == 5 and models[PAID].calls == 1
    assert models[PAID].tokens_cached == 60 and models[PAID].tokens_in == 100
    assert models[LOCAL].tokens_in == 320 and models[LOCAL].cost == 122
    assert found.repeats == 1
    # A trim and the summary in force; the failed summary cut nothing.
    assert found.cuts == 2
    # 60 tokens of 420 sent came from the cache.
    assert found.cache_ppm == 60 * 1_000_000 // 420


def test_more_days_reach_further_back(tmp_path: Path) -> None:
    found = _found(_context(tmp_path), days=8)
    models = {day.model: day for day in found.models}
    assert models[PAID].calls == 2
    assert found.repeats == 2
    assert found.cache_ppm == 110 * 1_000_000 // 520
    old = _found(_context(tmp_path / "again"), days=30)
    assert {day.model: day.calls for day in old.models} == {LOCAL: 15, PAID: 2}


def test_the_first_word_wait_of_the_model_on_this_mac_now_and_at_first(
    tmp_path: Path,
) -> None:
    found = _found(_context(tmp_path))
    # The middle of 2, 3 and 10 seconds now, so one slow reply moves it
    # little; of its first ten, half 0.4 and half 0.6, at first. Its later
    # replies are not among its first.
    assert found.first_word_seconds == 3.0
    assert found.first_word_seconds_at_first == 0.5
    none = _found(_context(tmp_path / "none", local=None))
    assert none.first_word_seconds is None
    assert none.first_word_seconds_at_first is None


def test_the_store_s_sizes_name_its_file_tables_and_blobs(tmp_path: Path) -> None:
    found = _found(_context(tmp_path))
    sizes = {size.name: size for size in found.sizes}
    assert sizes["file"].bytes > 0 and sizes["file"].rows is None
    assert "write-ahead log" in sizes
    assert sizes["events"].rows == len(_days())
    assert sizes["blobs"].rows == 1 and sizes["blobs"].bytes == len(b"made-up body")


def test_days_out_of_range_are_refused(tmp_path: Path) -> None:
    context = _context(tmp_path)
    for days in (0, -1, 367):
        refused = _got(context, days)
        assert isinstance(refused, Refusal), refused
        assert (refused.reason, refused.message.text) == ("bad_request", BAD_DAYS)
    assert isinstance(_got(context, 366), records.MachineryGetReturns)


class _Launchctl:
    """A made-up `launchctl print` that knows some agents and their states."""

    def __init__(self, states: dict[str, str]) -> None:
        self.states = states
        self.asked: list[str] = []

    def __call__(self, line: Sequence[str], folder: Path | None, seconds: float) -> Ran:
        target = line[-1]
        self.asked.append(target)
        label = target.rsplit("/", 1)[-1]
        if label not in self.states:
            return Ran(113, "Could not find service.")
        return Ran(0, f"{label} = {{\n\tstate = {self.states[label]}\n}}")


def _installed(home: Path, *units: str) -> None:
    for unit in units:
        path = plist_path(home, unit)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("made-up plist")


def test_the_programs_launchd_runs_are_listed_with_whether_they_run(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    _installed(home, "service", "phoenix", "model", "screen")
    launchctl = _Launchctl(
        {
            "local.lamplighter.service": "running",
            "local.lamplighter.phoenix": "running",
            "local.lamplighter.screen": "not running",
        }
    )
    agents = LaunchAgents(home, 501, "main", launchctl)
    found = _found(_context(tmp_path, agents))
    assert [(a.label, a.what, a.running) for a in found.agents] == [
        ("local.lamplighter.service", "service", True),
        ("local.lamplighter.phoenix", "trace_viewer", True),
        ("local.lamplighter.model", "model", False),
        ("local.lamplighter.screen", "detector", False),
    ]
    # An agent with no plist written is not asked about.
    assert "gui/501/local.lamplighter.screen-candidate" not in launchctl.asked


def test_the_trial_lists_its_own_service_alone(tmp_path: Path) -> None:
    home = tmp_path / "home"
    _installed(home, "service", "trial")
    launchctl = _Launchctl({"local.lamplighter.trial": "running"})
    agents = LaunchAgents(home, 501, "trial", launchctl)
    found = _found(_context(tmp_path, agents))
    assert [(a.label, a.what, a.running) for a in found.agents] == [
        ("local.lamplighter.trial", "service", True)
    ]


def test_no_tool_call_reply_is_needed_for_the_counts(tmp_path: Path) -> None:
    # A reply of only a call has no first text, and counts every other way.
    log = Log()
    call = ToolCallPart(id="c1", name="made_up", arguments={})
    usage = Usage(input_uncached=10, cache_read=0, cache_write=0, output=5)
    payload = reply_payload((call,), "tool_calls", usage, 1, None)
    events = [
        log.started(),
        log.run("run-1"),
        _asked(log, LOCAL),
        log.in_run(MODEL_RESPONSE, payload),
    ]
    folder = tmp_path / "s"
    folder.mkdir(parents=True)
    connection = opened(folder / "state.db")
    sqlite_log = SqliteEventLog(connection, {}, 1_000_000)
    run(_save(sqlite_log, [_on(e, "2026-12-09") for e in events]))
    context = _context(tmp_path)
    context = dataclasses.replace(context, log=sqlite_log)
    found = _found(context)
    assert {day.model: day.calls for day in found.models} == {LOCAL: 1}
    assert found.first_word_seconds is None


class _EarlyHead(SqliteEventLog):
    """A log whose head is held at a place, as a read that raced a write sees it."""

    held = 0

    async def head(self) -> int | Failure:
        return self.held


def test_events_saved_after_the_place_read_at_are_not_counted(tmp_path: Path) -> None:
    context = _context(tmp_path)
    connection = opened(tmp_path / "store" / "state.db")
    early = _EarlyHead(connection, {}, 1_000_000)
    # The place of the last event of the 3rd but the run's end.
    early.held = len(_days()) - 1
    found = _found(dataclasses.replace(context, log=early))
    assert found.repeats == 0 and found.at_pos == early.held


def test_a_store_that_does_not_read_gives_its_failure(tmp_path: Path) -> None:
    context = _context(tmp_path)
    parts = context.own.get(DeveloperParts)
    assert parts.machinery is not None
    # A file that is no database: SQLite says so at the first read.
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"made-up bytes that are no database" * 200)
    broken = dataclasses.replace(parts.machinery, connection=sqlite3.connect(garbage))
    own = OwnParts([dataclasses.replace(parts, machinery=broken)])
    found = _got(dataclasses.replace(context, own=own))
    assert isinstance(found, Failure) and found.kind == "fatal", found
