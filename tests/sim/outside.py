"""The world around the simulated service through one stretch, and you in it.

What it holds outlives every process: the store's folder, the made-up
Telegram, the made-up tools' world, what the model's stand-in and the
check answer, the loop's time and the clocks, and what the outside saw.
You are part of it. Each message of the stretch waits on Telegram from
its time, or at the terminal for your next chat there. You answer each question as the
stretch's call says: yes, no, nothing, a yes once it has closed, or a
code that is not its own. A message the stretch sends as an answer to an
older reply becomes one once that reply is shown, as you pick what to
answer when you send it.
"""

import dataclasses
import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from lamplighter.adapters import MadeUpWorld
from lamplighter.adapters.in_memory import InMemoryTraceCursor, InMemoryTraceSink
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.config import Config
from lamplighter.app.job_ticker import JOBS_FILE, run_limits
from lamplighter.app.owner import Owner, write_owner
from lamplighter.app.safe_mode import SAFE_NOTICE
from lamplighter.ports import (
    END_STATES,
    ApprovalAsk,
    Event,
    Failure,
    JobResult,
    JsonObject,
    ModelRequest,
    Outbound,
    approval_code,
    read_jobs_file,
    utc_text,
)
from tests.crash_table.world import nothing_left
from tests.fake_bot_api import OWNER_ID
from tests.faults.hook import Passed
from tests.faults.plan import Fault
from tests.hex_ids import HexIds
from tests.invariants import Expected, Jobs, Saved, Seen, SeenRequest, SeenTick, of
from tests.job_oracle import due_times
from tests.model_by_request import Choose
from tests.service_kit import service_config
from tests.service_table.counted_telegram import sending
from tests.service_table.scenarios import your_texts
from tests.service_table.scripted_terminal import Frame
from tests.service_table.world import is_new, native_id, sessions_by_text
from tests.sim.call_faults import CallFaults
from tests.sim.clock import START, SimClock, TrueClock
from tests.sim.loop import LoopTime
from tests.sim.stretch import (
    DAY_S,
    Answer,
    Call,
    Message,
    Stretch,
    jobs_file,
    tag_of,
)
from tests.sim.stretch_model import choose_for
from tests.sim.time_faults import TimeFaults
from tests.sim.you_at_terminal import Typed, YouAtTerminal
from tests.sim_bot_api import Asleep, Offline, Refusal, SimBotApi, Update
from tests.store_reading import read_saved

# How long each model call takes on the clock, so a run takes time.
MODEL_S = 2.0
# How long after a question closes you send a yes that is late. It is
# more than all the steps of the Mac's wall a plan may hold, three of at
# most two minutes each, so the yes is late on the Mac's clock too.
LATE_S = 10 * 60.0
# How long the service may work after the last message and the last
# question's close before the run is called stuck.
WORK_S = 6 * 3600.0
type Ending = Literal["killed", "stopped", "exited", "resumed", "quiet", "deadline"]
_CLOSING = ("approval_answered", "approval_expired", "approval_superseded")
# Telegram's error codes, by the plan's name for each.
_CODES: dict[str, Literal[409, 429, 500]] = {"409": 409, "429": 429, "500": 500}


@dataclass
class Outside:
    """What outlives every process of one stretch's run.

    `stays` names, for each request the model got, whether the model it
    went to stays on the Mac. `answered` holds each question you have
    answered or chosen not to. `waiting_answers` holds, by an older
    message's tag, your messages queued to answer its reply once it is
    shown. `quiet_at` is the time the world was last seen quiet. `wrong`
    holds each failure of the outside world's own code, yours or the
    watcher's, which no caller awaits.

    `clock` is the Mac's, which the service reads. `true_clock` is the
    world's, which Telegram and you keep, and which a step of the Mac's
    wall does not move.

    `faults` holds the plan's faults that a call meets, and which of them
    are used up, and `time_faults` its sleeps and steps still to play.
    `held` keeps, for each process in turn, the parts it was built with,
    so none is freed and a test can tell them apart. `endings` says how
    each process ended, and `kills_met` the kills that ended one. `safe`
    says the running process has shown the notice of safe mode. `down_s`
    is the time the service was down between processes, which moves the
    deadline on.
    """

    stretch: Stretch
    root: Path
    config: Config
    time: LoopTime
    clock: SimClock
    true_clock: TrueClock
    choose: Choose
    check_hashes: dict[str, str]
    occurrence: Callable[[JobResult], str]
    you: YouAtTerminal
    api: SimBotApi = field(default_factory=SimBotApi)
    made: MadeUpWorld = field(default_factory=MadeUpWorld)
    sink: InMemoryTraceSink = field(default_factory=InMemoryTraceSink)
    cursor: InMemoryTraceCursor = field(default_factory=InMemoryTraceCursor)
    ids: HexIds = field(default_factory=HexIds)
    shown: list[Outbound] = field(default_factory=list[Outbound])
    stays: list[tuple[ModelRequest, bool]] = field(
        default_factory=list[tuple[ModelRequest, bool]]
    )
    faults: CallFaults = field(default_factory=lambda: CallFaults(()))
    time_faults: TimeFaults = field(default_factory=lambda: TimeFaults(()))
    passed: list[Passed] = field(default_factory=list[Passed])
    ticks: list[SeenTick] = field(default_factory=list[SeenTick])
    answered: set[str] = field(default_factory=set[str])
    waiting_answers: dict[str, list[Update]] = field(
        default_factory=dict[str, list[Update]]
    )
    quiet_at: str | None = None
    held: list[list[object]] = field(default_factory=list[list[object]])
    endings: list[Ending] = field(default_factory=list[Ending])
    kills_met: list[Fault] = field(default_factory=list[Fault])
    safe: bool = False
    down_s: float = 0.0
    wrong: list[str] = field(default_factory=list[str])

    @property
    def store(self) -> Path:
        """Give the store's folder."""
        return Path(self.config.store.dir)

    def saved(self) -> Saved:
        """Give what the store holds."""
        return read_saved(self.store)

    def seen(self) -> Seen:
        """Give what the outside saw, but a `/new`, which the service never saves."""
        session_of = sessions_by_text(self.saved())
        return Seen(
            given=tuple(
                ("telegram", native_id(u))
                for u in self.api.updates
                if not is_new(u) and u.update_id not in self.api.dropped
            ),
            shown=tuple(self.shown),
            starts=tuple(self.made.started),
            changes=tuple(self.made.changed),
            requests=tuple(
                SeenRequest(session_of[your_texts(r)[0]], stays, r)
                for r, stays in self.stays
            ),
            ticks=tuple(self.ticks),
            quiet_at=self.quiet_at,
        )

    def expected(self) -> Expected:
        """Give the stretch's jobs, as the service reads them."""
        read = read_jobs_file(jobs_file(self.stretch).encode(), run_limits(self.config))
        assert not isinstance(read, Failure), read
        return Expected(jobs=Jobs(read.zone, read.jobs))


def new_outside(stretch: Stretch, root: Path) -> Outside:
    """Give the world of `stretch` in the empty folder `root`, your messages waiting."""
    config = service_config(root)
    store = Path(config.store.dir)
    store.mkdir(mode=0o700, parents=True)
    assert write_owner(store, Owner(OWNER_ID, stretch.zone)) is None
    (store / JOBS_FILE).write_text(jobs_file(stretch))
    time = LoopTime()
    clock = SimClock(time)
    hashes = _with_checks(store, stretch)
    outside = Outside(
        stretch=stretch,
        root=root,
        config=config,
        time=time,
        clock=clock,
        true_clock=TrueClock(clock),
        choose=choose_for(stretch),
        check_hashes=hashes,
        occurrence=lambda result: _occurrence_of(store, result),
        you=YouAtTerminal([], lambda session, frame: None, lambda s, f: []),
    )
    outside.you.shown = lambda session, frame: _shown(outside, session, frame)
    outside.you.asked = lambda session, frame: _asked_at_terminal(
        outside, session, frame
    )
    outside.api.on_sent = lambda body, message_id: _kept_wrong(
        outside, lambda: _taken(outside, body, message_id)
    )
    _send_all(outside, (*stretch.messages, *stretch.barrier))
    return outside


def put_outside_faults(outside: Outside, faults: Sequence[Fault]) -> None:
    """Set the plan's faults of Telegram and of the Mac's network in the world.

    A message given twice, an error Telegram answers a call with, a while
    the network is down, and a while the Mac sleeps, which breaks a poll
    open across it. The faults a call of the service meets,
    the hosted model's side of the network down among them, are played
    through the run's `CallFaults` instead.
    """
    api = outside.api
    for fault in faults:
        at = START + timedelta(seconds=fault.at)
        if fault.kind == "twice":
            _give_twice(api, str(fault.target))
        elif fault.kind == "telegram":
            wait = None if fault.size is None else int(fault.size)
            api.refusals.append(Refusal(at, _CODES[str(fault.target)], wait))
        elif fault.kind == "offline":
            assert fault.size is not None and fault.target in ("refused", "silent")
            api.offline.append(Offline(at, fault.size, fault.target))
        elif fault.kind == "sleep":
            assert fault.size is not None
            api.asleep.append(Asleep(at, fault.size))


def _give_twice(api: SimBotApi, text: str) -> None:
    # Telegram gives your message of `text` once more after it is confirmed.
    found = [u for u in api.updates if u.body.get("message", {}).get("text") == text]
    assert len(found) == 1, f"{len(found)} messages say {text!r}"
    api.updates = [
        dataclasses.replace(u, twice=True) if u is found[0] else u for u in api.updates
    ]


def barrier_from(outside: Outside, at_s: float) -> None:
    """Send your last word at each place no sooner than `at_s` true seconds.

    The barrier proves every message before it was handled, so it comes
    once every fault of the world is past, which may be after the
    stretch's end.
    """
    stretch = outside.stretch
    moved = tuple(
        dataclasses.replace(m, at_s=max(m.at_s, at_s)) for m in stretch.barrier
    )
    outside.stretch = dataclasses.replace(stretch, barrier=moved)
    at = START + timedelta(seconds=at_s)
    for message in stretch.barrier:
        if message.place == "telegram":
            outside.api.updates = [
                _sent_at(u, at) if _says(u, message.text) else u
                for u in outside.api.updates
            ]
        else:
            outside.you.to_type = [
                dataclasses.replace(t, at=max(t.at, at))
                if t.frame.get("text") == message.text
                else t
                for t in outside.you.to_type
            ]


def _says(update: Update, text: str) -> bool:
    return update.body.get("message", {}).get("text") == text


def _sent_at(update: Update, at: datetime) -> Update:
    # Your message, sent no sooner than `at`. The barrier is your last
    # message, so it keeps its place among the updates.
    if update.available_at >= at:
        return update
    update.body["message"]["date"] = int(at.timestamp())
    return dataclasses.replace(update, available_at=at)


def _with_checks(store: Path, stretch: Stretch) -> dict[str, str]:
    # Each job's own check in the store's checks folder, and its hash, by
    # name, which the seeded check answers for as a script check would.
    folder = store / CHECKS_FOLDER
    folder.mkdir(mode=0o700)
    hashes: dict[str, str] = {}
    for job in stretch.jobs:
        if job.check is None:
            continue
        data = f"#!/bin/sh\n# A made-up check: {job.check}.\nexit 0\n".encode()
        (folder / f"{job.check}.sh").write_bytes(data)
        hashes[job.check] = hashlib.sha256(data).hexdigest()
    return hashes


def _occurrence_of(store: Path, result: JobResult) -> str:
    # The occurrence a run's result is of, by its job and due time, which
    # outlast a kill, as the session's id does not when the tick runs again.
    rows = [
        r for r in read_saved(store).occurrences if r.session_id == result.session_id
    ]
    assert len(rows) == 1, f"{result.session_id} is not one occurrence's session"
    return f"{rows[0].job_id}@{rows[0].due_at}"


def _send_all(outside: Outside, messages: Sequence[Message]) -> None:
    # Your messages: each on Telegram from its time, or for the terminal.
    older: str | None = None
    since_new: str | None = None
    for message in messages:
        at = START + timedelta(seconds=message.at_s)
        if message.place == "terminal":
            outside.you.add([_terminal_typed(outside.you, at, message)])
            continue
        sent = outside.api.message(message.text, at)
        if message.kind == "answer_older":
            assert older is not None, "an answer to an older reply has an older one"
            outside.waiting_answers.setdefault(older, []).append(sent)
        if message.kind == "new":
            older = since_new or older
            since_new = None
        elif message.kind in ("say", "answer_older"):
            since_new = tag_of(message.text)


def _terminal_typed(you: YouAtTerminal, at: datetime, message: Message) -> Typed:
    if message.kind == "stop":
        return Typed(at, None, {"type": "stop"})
    return you.line(at, None, message.text)


def _kept_wrong(outside: Outside, act: Callable[[], None]) -> None:
    # A failure of yours raised inside Telegram's answer would reach the
    # service as Telegram's own error, which it rides out, so it is kept.
    try:
        act()
    except Exception as error:
        outside.wrong.append(f"you failed at Telegram: {error!r}")


def _taken(outside: Outside, body: dict[str, Any], message_id: int) -> None:
    # Telegram has taken a message the bot sent: you see it, answer the
    # question it asks, and may pick it as the reply your message answers.
    # Safe mode's notice is the one that asks something of you. The safe
    # intake's answer with it has no outbox row; the notice saved at the
    # start is seen as the Mac app shows it (`simulate._safe_mode_shown`).
    # The simulated service is the main one, whose notice `SAFE_NOTICE` is.
    row = sending()
    if row is None:
        outside.safe = outside.safe or body.get("text") == SAFE_NOTICE
        return
    outside.shown.append(row)
    if row.kind == "reply" and row.text.startswith("["):
        _answer_older(outside, tag_of(row.text), message_id)
    if row.approval is not None:
        _answer_on_telegram(outside, row.approval, body, message_id)


def _answer_older(outside: Outside, tag: str, message_id: int) -> None:
    now = outside.true_clock.now()
    for sent in outside.waiting_answers.pop(tag, []):
        if sent.available_at > now:
            outside.api.answer_to(sent, message_id, now)


def _answer_on_telegram(
    outside: Outside, ask: ApprovalAsk, body: dict[str, Any], message_id: int
) -> None:
    # You answer a question the first time it shows: a question shown again
    # after a kill gets no second answer.
    if ask.approval_id in outside.answered:
        return
    outside.answered.add(ask.approval_id)
    answer = _answer_of(outside.saved(), outside.stretch, ask.approval_id)
    at = _when(answer, ask, outside.true_clock.now())
    if answer == "none" or at is None:
        return
    api = outside.api
    if answer == "wrong":
        api.message(_wrong_code(ask.approval_id), at)
        return
    if answer in ("yes", "late") and ask.needs_code:
        api.message(approval_code(ask.approval_id), at)
        return
    word = "no" if answer == "no" else "yes"
    api.press(_buttons(body)[word], message_id, at)


def _when(answer: Answer, ask: ApprovalAsk, now: datetime) -> datetime | None:
    # When you answer, on the true time `now`: at once, or a while after
    # the question closed. It closes on the Mac's wall clock, which the
    # plan's steps keep within LATE_S of the true time.
    if answer == "none":
        return None
    if answer != "late":
        return now
    return datetime.fromisoformat(ask.expires_at) + timedelta(seconds=LATE_S)


def _buttons(body: dict[str, Any]) -> dict[str, str]:
    return {
        button["text"].lower(): button["callback_data"]
        for row in body["reply_markup"]["inline_keyboard"]
        for button in row
    }


def _wrong_code(approval_id: str) -> str:
    # Four digits that are not the question's own code.
    right = int(approval_code(approval_id))
    return f"{(right + 1) % 10_000:04d}"


def _asked_at_terminal(outside: Outside, session_id: str, frame: Frame) -> list[Typed]:
    # A question shown at the terminal is the session's one open question.
    # You type your answer in its session: your own, or a job's.
    saved = outside.saved()
    open_ones = _open_questions(saved, session_id)
    assert len(open_ones) <= 1, f"{session_id} has {len(open_ones)} open questions"
    if not open_ones or open_ones[0].approval_id in outside.answered:
        return []
    ask = open_ones[0]
    outside.answered.add(ask.approval_id)
    answer = _answer_of(saved, outside.stretch, ask.approval_id)
    at = _when(answer, ask, outside.true_clock.now())
    if at is None:
        return []
    session = None if session_id == outside.you.session_id else session_id
    # The terminal is on the Mac, so a yes typed there answers a question
    # that would need its code on Telegram.
    text = {
        "yes": "yes",
        "late": "yes",
        "no": "no",
        "wrong": _wrong_code(ask.approval_id),
    }[answer]
    return [outside.you.line(at, session, text)]


def _open_questions(saved: Saved, session_id: str) -> list[ApprovalAsk]:
    events = saved.events.get(session_id, ())
    closed = {str(e.payload["approval_id"]) for e in of(events, *_CLOSING)}
    return [
        _ask_of(e.payload)
        for e in of(events, "approval_asked")
        if str(e.payload["approval_id"]) not in closed
    ]


def _ask_of(payload: JsonObject) -> ApprovalAsk:
    code_reason = payload.get("code_reason")
    return ApprovalAsk(
        approval_id=str(payload["approval_id"]),
        summary=str(payload["summary"]),
        code_reason=code_reason,  # pyright: ignore[reportArgumentType]
        expires_at=str(payload["expires_at"]),
    )


def _answer_of(saved: Saved, stretch: Stretch, approval_id: str) -> Answer:
    # The stretch's answer for the call the question is about. A job's run
    # makes its call ids its own by a suffix on the stretch's.
    asked = [
        e
        for e in of(saved.every_event(), "approval_asked")
        if e.payload["approval_id"] == approval_id
    ]
    assert len(asked) == 1, f"{approval_id} is asked {len(asked)} times"
    if _a_job_s_after_the_end(asked[0], stretch):
        return "no"
    call_id = str(asked[0].payload["call_id"])
    stretch_id = "-".join(call_id.split("-")[:2])
    return _calls(stretch)[stretch_id].answer


def _a_job_s_after_the_end(asked: Event, stretch: Stretch) -> bool:
    # A job's question asked after the stretch's end you say no to at once:
    # jobs that ask on every run, with an answer you never give, can hold a
    # question open at every moment, and the world would never go quiet.
    # Your own questions keep their answers, whenever a restart has them
    # asked. The time asked is on the Mac's wall, which the plan's steps
    # keep within minutes of the true time: a job's question near the end
    # may fall on either side, and the deadline judges it the same way.
    stretch_id = "-".join(str(asked.payload["call_id"]).split("-")[:2])
    by_jobs = {job.job_id for job in stretch.jobs}
    return datetime.fromisoformat(asked.at) > stretch_end(stretch) and any(
        turn.tag in by_jobs
        and any(c.call_id == stretch_id for s in turn.steps for c in s)
        for turn in stretch.turns
    )


def _calls(stretch: Stretch) -> dict[str, Call]:
    return {
        call.call_id: call
        for turn in stretch.turns
        for step in turn.steps
        for call in step
    }


def _shown(outside: Outside, session_id: str, frame: Frame) -> None:
    # The terminal shows only a message's text, so its row is found by
    # that text in the session it came in: the first such row not shown
    # yet, or for one shown again, the last one shown.
    rows = [
        row.out
        for row in outside.saved().outbox
        if row.out.session_id == session_id
        and (row.out.kind, row.out.text) == (frame.get("kind"), frame.get("text"))
    ]
    assert rows, f"{frame} is no row of {session_id}'s outbox"
    ids = {out.out_id for out in outside.shown}
    fresh = [row for row in rows if row.out_id not in ids]
    row = fresh[0] if fresh else rows[-1]
    again = frame.get("maybe_duplicate") is True
    outside.shown.append(dataclasses.replace(row, maybe_duplicate=again))


def is_quiet(outside: Outside) -> bool:
    """Say whether nothing is left to do, for the service or for you.

    Every update is taken and confirmed, every job's time due by now has
    a row and every row has ended, nothing waits in the inbox or the
    outbox, no run is open, and you have nothing left to type. A question
    open holds its run open, since a run waits for its answer and
    supersedes it at its end.
    """
    api = outside.api
    now = outside.true_clock.now()
    # What needs no read of the store first: on most looks of a stretch, a
    # message of yours is still to come.
    if outside.you.to_type or any(u.available_at > now for u in api.updates):
        return False
    saved = outside.saved()
    taken = {row.inbound.native_id for row in saved.inbox}
    kept = [u for u in api.updates if u.update_id not in api.dropped]
    given = all(native_id(u) in taken for u in kept if not is_new(u))
    confirmed = all(u.update_id < api.confirmed_below for u in kept)
    settled = all(row.state in END_STATES for row in saved.occurrences)
    done = given and confirmed and settled and nothing_left(saved)
    return done and _ticked_to_now(outside)


def _ticked_to_now(outside: Outside) -> bool:
    # A job's time that is due but that no tick has written yet is work to
    # come: the ticker writes it, and starts its run, at its next tick,
    # which may come at this very moment of the clock.
    horizons: dict[str, str] = {}
    for tick in outside.ticks:
        horizons.update(tick.horizons)
    jobs = outside.expected().jobs
    assert jobs is not None
    now = outside.clock.now()
    return all(
        job.id in horizons
        and not due_times(job, jobs.zone, datetime.fromisoformat(horizons[job.id]), now)
        for job in jobs.jobs
    )


def stretch_end(stretch: Stretch) -> datetime:
    """Give the true time the stretch ends: its last day's end, or your last word."""
    last = START + timedelta(seconds=stretch.days * DAY_S)
    for message in stretch.barrier:
        last = max(last, START + timedelta(seconds=message.at_s))
    return last


def deadline(outside: Outside) -> datetime:
    """Give the true time past which a run still working is stuck.

    It is six hours after the stretch's end and the closes of the questions,
    so it moves on while questions are open, and later by every time the
    service was down. A job's question asked after the end is answered at
    once, so it does not move the deadline, which a job asking on each of
    its runs would move for ever.
    """
    stretch = outside.stretch
    last = stretch_end(stretch)
    if outside.true_clock.now() < last:
        # The deadline is at least six hours away whatever the questions
        # say, so the store is not read.
        return last + timedelta(seconds=WORK_S + outside.down_s)
    for event in of(outside.saved().every_event(), "approval_asked"):
        if not _a_job_s_after_the_end(event, stretch):
            closes = datetime.fromisoformat(str(event.payload["expires_at"]))
            last = max(last, closes)
    return last + timedelta(seconds=WORK_S + outside.down_s)


def quiet_now(outside: Outside) -> None:
    """Note that the world is quiet at this moment of the clock."""
    outside.quiet_at = utc_text(outside.clock.now())
