"""One checker for every run of the service: the rules that hold wherever it was killed.

It reads only what was saved and what the outside saw, never what a
process held, so a run killed at any write is checked the same way as a
calm one. Each rule is a function that gives one line per break, and
`problems` gives them all, each line led by its rule's name.
"""

import json
from collections import Counter as Tally
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from lamplighter.adapters.redacting import Redaction
from lamplighter.core import MAX_REPAIRS
from lamplighter.core.from_step import from_step_of
from lamplighter.core.harness_texts import SUMMARIZER_SYSTEM, follow_up
from lamplighter.core.job_ending import END_JOB
from lamplighter.core.look_ending import look_said
from lamplighter.core.memory_tools import FORGET, REMEMBER
from lamplighter.core.mode_in_force import mode_in_force, strictest
from lamplighter.core.undo_plan import MAY_HAVE_RUN, UNDO_TOOL
from lamplighter.ports import (
    CLAIMS_CHECK_HASH,
    Effect,
    Event,
    Inbound,
    JsonValue,
    ModelRequest,
    OccurrenceRow,
    Outbound,
    SavedFinding,
    ScheduledJob,
    Secret,
    TextPart,
    canonical_json,
    check_id_of_tests,
    inbound_event_id,
    out_id_for,
    phone_copy_out_id,
    service_session_id,
    side_log_id,
    to_plain,
)
from lamplighter.ports.job_ledger import END_STATES
from lamplighter.ports.owner_records import PermissionMode, Place
from tests.job_oracle import due_times
from tests.kill_kit import calls_wrong, changes_wrong, runs_wrong

# The last horizon a ticker saved is at most this long before the service
# went quiet: two turns of its 15 second loop.
LAST_TICK_SLACK = timedelta(seconds=30)
# What starts the run that asks about what a job put aside, whatever the job.
_PUT_TO_YOU = follow_up("").partition(": ")[2]


@dataclass(frozen=True, slots=True)
class InboxRow:
    """One row of the inbox, with the session and seq that took it, if any."""

    inbound: Inbound
    routed: tuple[str, int] | None


@dataclass(frozen=True, slots=True)
class OutboxRow:
    """One row of the outbox, with its state: pending, sending or sent."""

    out: Outbound
    state: str


@dataclass(frozen=True, slots=True)
class Saved:
    """Everything the stores hold at the end, read whole.

    `events` holds each session's events in seq order, by session id.
    """

    events: Mapping[str, tuple[Event, ...]]
    inbox: tuple[InboxRow, ...] = ()
    outbox: tuple[OutboxRow, ...] = ()
    effects: tuple[Effect, ...] = ()
    occurrences: tuple[OccurrenceRow, ...] = ()
    findings: tuple[SavedFinding, ...] = ()

    def every_event(self) -> tuple[Event, ...]:
        """Give every session's events, sorted by session id, then seq."""
        return tuple(e for _, events in sorted(self.events.items()) for e in events)


@dataclass(frozen=True, slots=True)
class SeenRequest:
    """One request a model got, the session it was for, and where that model runs."""

    session_id: str
    stays_on_mac: bool
    request: ModelRequest


@dataclass(frozen=True, slots=True)
class SeenTick:
    """One scheduler write that returned: the horizons it saved, and the wall time.

    `wall` is the wall clock at the call, in the saved time form. `rows`
    are the rows it wrote, and `open_at_read` and `open_at_write` the jobs
    whose run was open by the store when the ticker read its unsettled
    rows before the write, and at the write, as `open_jobs` gives them.
    Only a tick's rows are judged by them, so a tick that wrote no row may
    leave them empty.
    """

    horizons: Mapping[str, str]
    wall: str
    rows: tuple[OccurrenceRow, ...] = ()
    open_at_read: frozenset[str] = frozenset()
    open_at_write: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class Seen:
    """What the outside saw, which outlives every process.

    `given` is each message the outside gave, as its channel and native id,
    leaving out any it dropped before the service took it. `shown` is each
    message a channel showed, in order, a second showing included.
    `starts` is each tool start and `changes` each change of the world, as
    the tool's name and its arguments in canonical JSON. `made_up` is each
    undo call that reached a connector, as `server/tool` and its arguments
    in canonical JSON. `texts` is every
    text a secret must never reach, by a name for it: each file of the
    store, each span, each request and each log line.
    """

    given: tuple[tuple[str, str], ...] = ()
    shown: tuple[Outbound, ...] = ()
    starts: tuple[tuple[str, str], ...] = ()
    changes: tuple[tuple[str, str], ...] = ()
    made_up: tuple[tuple[str, str], ...] = ()
    requests: tuple[SeenRequest, ...] = ()
    texts: Mapping[str, bytes] = field(default_factory=dict[str, bytes])
    ticks: tuple[SeenTick, ...] = ()
    quiet_at: str | None = None


def of(events: Sequence[Event], *kinds: str) -> list[Event]:
    """Give the events of these types, in their order."""
    return [event for event in events if event.type in kinds]


def _yes_for(events: Sequence[Event]) -> dict[str, int]:
    # The seq of the yes that answered each approval id.
    return {
        str(e.payload["approval_id"]): e.seq
        for e in of(events, "approval_answered")
        if e.payload.get("answer") == "yes"
    }


def actions_once(saved: Saved, seen: Seen) -> list[str]:
    """No change is made more times than calls were cleared to make it.

    A key is a tool and its arguments. A call the model named is cleared
    when its intent was saved and, if a question named the call, a yes
    answered it before the intent. Each cleared call of a key may change
    the world once. The ledger and the replies must also tell of each
    change as it happened.
    """
    wrong: list[str] = []
    may: Tally[tuple[str, str]] = Tally()
    for events in saved.events.values():
        for key in _cleared(events):
            may[key] += 1
    # Effect ids are unique across sessions, and the world's changes are
    # not told apart by session, so this runs once over all. An undo's own
    # row is no call the model made, so `undos_end` judges it instead.
    rows = {row.effect_id: row for row in saved.effects if row.action.tool != UNDO_TOOL}
    wrong += changes_wrong(saved.every_event(), rows, seen.changes)
    for key, count in Tally(seen.changes).items():
        if count > may[key]:
            wrong.append(f"{key[0]} {key[1]} changed {count} times, {may[key]} allowed")
    return wrong


def undos_once(saved: Saved, seen: Seen) -> list[str]:
    """Each undo call reaches its connector at most once, and its row tells of it.

    An undo's row is begun before its call goes. The rows and the calls are
    matched by target, as `server/tool`: no more calls reached a target
    than its rows say may have sent, and no more rows say done than calls
    reached it. How each undo ends, and what it marks undone, `undos_end`
    judges.
    """
    rows = [
        row
        for row in saved.effects
        if row.action.tool == UNDO_TOOL and row.action.action_class == "compensable"
    ]
    return _made_up_calls_wrong(rows, seen)


def _made_up_calls_wrong(rows: Sequence[Effect], seen: Seen) -> list[str]:
    calls = Tally(target for target, _ in seen.made_up)
    done = Tally(row.action.target for row in rows if row.state == "done")
    may_have = Tally(row.action.target for row in rows if _may_have_sent(row))
    wrong: list[str] = []
    for target in set(calls) | set(done):
        if calls[target] > may_have[target]:
            wrong.append(
                f"{target} was called {calls[target]} times, and"
                f" {may_have[target]} rows say it may have been"
            )
        if done[target] > calls[target]:
            wrong.append(
                f"{done[target]} rows say {target} was done,"
                f" and it was called {calls[target]} times"
            )
    return wrong


def _may_have_sent(row: Effect) -> bool:
    # A row that is done sent its call, and one that failed says if it may have.
    if row.state == "done":
        return True
    return row.result is not None and row.result.output.get(MAY_HAVE_RUN) is True


def _cleared(events: Sequence[Event]) -> list[tuple[str, str]]:
    # The key of each call of one session that was cleared to run, once
    # per call however many intents a recovery saved for it.
    asked = {
        str(e.payload["call_id"]): str(e.payload["approval_id"])
        for e in of(events, "approval_asked")
    }
    yes = _yes_for(events)
    intents: dict[str, int] = {}
    for intent in of(events, "tool_intent"):
        intents.setdefault(str(intent.payload["call_id"]), intent.seq)
    return [
        key
        for call_id, key in _called(events).items()
        if call_id in intents
        and (
            call_id not in asked
            or yes.get(asked[call_id], intents[call_id]) < intents[call_id]
        )
    ]


def _called(events: Sequence[Event]) -> dict[str, tuple[str, str]]:
    # Every call the model named, by call id, with its tool and arguments.
    calls: dict[str, tuple[str, str]] = {}
    for event in of(events, "model_response"):
        message = event.payload.get("message")
        parts = message.get("parts") if isinstance(message, dict) else None
        for part in parts if isinstance(parts, list) else []:
            if isinstance(part, dict) and part.get("kind") == "tool_call":
                arguments = part.get("arguments")
                calls.setdefault(
                    str(part["id"]),
                    (
                        str(part["name"]),
                        canonical_json(arguments)
                        if isinstance(arguments, dict)
                        else "",
                    ),
                )
    return calls


def messages_once(saved: Saved, seen: Seen) -> list[str]:
    """Every message given is saved once, taken into a session once, and starts one run.

    A message or a stop the service has not taken by the end is lost, and
    so is a press that came while its question was open and was never
    saved as its answer.
    """
    wrong: list[str] = []
    rows = {(row.inbound.channel, row.inbound.native_id): row for row in saved.inbox}
    copies = Tally((row.inbound.channel, row.inbound.native_id) for row in saved.inbox)
    wrong += [
        f"message {key[1]} on {key[0]} is in the inbox {count} times"
        for key, count in sorted(copies.items())
        if count > 1
    ]
    every = saved.every_event()
    # A message you type is saved as what you said or, when it answers a
    # question, as the answer. A typed yes, no or code that a question with
    # buttons does not take is saved as an answer not taken. A message you
    # took back before any run read it is saved as taken back instead, in
    # its session's side log, so it counts as said once.
    saves = _Saves(
        said=Tally(e.event_id for e in of(every, "user_message", "approval_answered"))
        + _taken_back(every),
        not_taken=Tally(e.event_id for e in of(every, "answer_not_taken")),
        started=Tally(e.cause for e in of(every, "run_started")),
        expired=_expired(every),
    )
    for key in dict.fromkeys(seen.given):
        row = rows.get(key)
        if row is None:
            wrong.append(f"message {key[1]} on {key[0]} is not in the inbox")
        elif row.routed is None:
            wrong.append(f"message {key[1]} on {key[0]} was never taken")
        elif row.inbound.kind == "message":
            wrong += _message_wrong(row, saves)
        elif row.inbound.kind == "approval_answer":
            wrong += _press_wrong(row, saves)
        # A stop is taken by marking its row, and is never saved as an event.
    return wrong


@dataclass(frozen=True, slots=True)
class _Saves:
    """How often each message id is in the log, by how it was saved.

    `expired` gives the time each question that expired closed at.
    """

    said: Tally[str | None]
    not_taken: Tally[str | None]
    started: Tally[str | None]
    expired: Mapping[str, str]


def _taken_back(events: Sequence[Event]) -> Tally[str | None]:
    # A taken-back message is named by its channel and native id, from which
    # the event id its `user_message` would have had is worked out.
    return Tally(
        inbound_event_id(str(e.payload["channel"]), str(e.payload["native_id"]))
        for e in of(events, "message_taken_back")
    )


def _expired(events: Sequence[Event]) -> dict[str, str]:
    closes = {
        str(e.payload["approval_id"]): str(e.payload["expires_at"])
        for e in of(events, "approval_asked")
    }
    return {
        str(e.payload["approval_id"]): closes[str(e.payload["approval_id"])]
        for e in of(events, "approval_expired")
        if str(e.payload["approval_id"]) in closes
    }


def _message_wrong(row: InboxRow, saves: _Saves) -> list[str]:
    name = f"message {row.inbound.native_id} on {row.inbound.channel}"
    event_id = inbound_event_id(row.inbound.channel, row.inbound.native_id)
    not_taken = saves.not_taken[event_id]
    wrong: list[str] = []
    if not_taken and not _typed_answer(row.inbound.text):
        # Only an answer may be not taken: anything else would be lost.
        wrong.append(f"{name} is not a typed answer, but was used up as one")
        not_taken = 0
    count = saves.said[event_id] + not_taken
    if count != 1:
        wrong.append(f"{name} is in the log {count} times")
    if saves.started[event_id] > 1:
        wrong.append(f"{name} started {saves.started[event_id]} runs")
    return wrong


def _typed_answer(text: str) -> bool:
    # A typed yes or no, or four ASCII digits, as a question's code is.
    typed = text.strip(" \t")
    is_code = len(typed) == 4 and typed.isascii() and typed.isdigit()
    return is_code or typed.lower() in ("yes", "no")


def _press_wrong(row: InboxRow, saves: _Saves) -> list[str]:
    # A press is saved as its question's answer, or as an answer not taken,
    # or used up with no event when its question is not open. So a press
    # with no event whose question expired after it came was lost. A
    # question set aside by a later message is not judged here.
    name = f"press {row.inbound.native_id} on {row.inbound.channel}"
    event_id = inbound_event_id(row.inbound.channel, row.inbound.native_id)
    count = saves.said[event_id] + saves.not_taken[event_id]
    if count > 1:
        return [f"{name} is in the log {count} times"]
    closed_at = saves.expired.get(row.inbound.approval_id or "")
    if count == 0 and closed_at is not None and row.inbound.received_at < closed_at:
        return [f"{name} came while its question was open, and was never taken"]
    return []


def calls_answered(saved: Saved, seen: Seen) -> list[str]:
    """Every call that ran has one result, and no tool started more than intended."""
    return calls_wrong(saved.every_event(), seen.starts)


def runs_end_once(saved: Saved) -> list[str]:
    """In each session every run ends once, and no run starts inside another."""
    return [
        f"{session_id}: {line}"
        for session_id, events in sorted(saved.events.items())
        for line in runs_wrong(events)
    ]


def log_whole(saved: Saved) -> list[str]:
    """Each session's seq runs from 1 with no gap."""
    wrong: list[str] = []
    for session_id, events in sorted(saved.events.items()):
        seqs = [event.seq for event in events]
        if seqs != list(range(1, len(seqs) + 1)):
            wrong.append(f"{session_id}: the seqs are {_short(seqs)}")
    return wrong


def saves_once(saved: Saved) -> list[str]:
    """No save of a copy follows another at once: each is of new work.

    A check's save is kept in one batch with its verdict, so a kill before
    the batch leaves neither, and the next pass saves only once.
    """
    wrong: list[str] = []
    for session_id, events in sorted(saved.events.items()):
        kinds = [event.type for event in events]
        wrong.extend(
            f"{session_id}: seq {event.seq} saves the copy again"
            for before, event in zip(kinds, events[1:], strict=False)
            if before == event.type == "workspace_saved"
        )
    return wrong


def _short(seqs: Sequence[int]) -> str:
    return ", ".join(str(seq) for seq in seqs[:12]) + (" ..." if len(seqs) > 12 else "")


def jobs_once(saved: Saved, seen: Seen, jobs: Sequence[ScheduledJob]) -> list[str]:
    """Each time a job was due has one row in an end state, and no row another time.

    A row of a run asked for by hand, or that new email started, must end too,
    but is held to no time.

    The range of each job is read from the scheduler's own writes: from the
    first horizon it saved to the last. No saved horizon is later than the
    wall clock at its call, and the last is at most two ticks before the
    service went quiet.
    """
    wrong = _ticks_wrong(seen)
    by_job: dict[str, list[OccurrenceRow]] = {}
    for row in saved.occurrences:
        if row.state not in END_STATES:
            wrong.append(f"{row.key} is still {row.state}")
        # A run you asked for by hand, or that new email started, is at no time
        # of the job's schedule.
        if row.mode != "by_hand" and not row.mail:
            by_job.setdefault(row.job_id, []).append(row)
    for job in jobs:
        horizons = [
            tick.horizons[job.id] for tick in seen.ticks if job.id in tick.horizons
        ]
        rows = by_job.pop(job.id, [])
        if not horizons:
            wrong += [f"{row.key} has a row with no tick of its job" for row in rows]
            continue
        due = due_times(job, _instant(horizons[0]), _instant(horizons[-1]))
        wrong += _rows_wrong(job.id, due if job.paused_at is None else (), rows)
    wrong += [
        f"{row.key} is a row of no job there is"
        for rows in by_job.values()
        for row in rows
    ]
    return wrong


def _rows_wrong(
    job_id: str, due: Sequence[datetime], rows: Sequence[OccurrenceRow]
) -> list[str]:
    counted = Tally(_instant(row.due_at) for row in rows)
    wrong = [
        f"{job_id} was due at {_text(t)} and has {counted[t]} rows"
        for t in due
        if counted[t] != 1
    ]
    return wrong + [
        f"{job_id} has a row at {_text(t)}, which was no time of the job"
        for t in counted
        if t not in set(due)
    ]


def _ticks_wrong(seen: Seen) -> list[str]:
    wrong: list[str] = []
    last: dict[str, str] = {}
    for tick in seen.ticks:
        for job_id, horizon in tick.horizons.items():
            # A wall clock that stepped back leaves the horizon where it was.
            if horizon > tick.wall and horizon != last.get(job_id):
                wrong.append(
                    f"{job_id}'s horizon {horizon} is past the wall clock {tick.wall}"
                )
            last[job_id] = horizon
    if seen.quiet_at is not None:
        quiet = _instant(seen.quiet_at)
        for job_id, horizon in sorted(last.items()):
            if quiet - _instant(horizon) > LAST_TICK_SLACK:
                wrong.append(
                    f"{job_id}'s last horizon {horizon} is long before {seen.quiet_at}"
                )
    return wrong


def claims_true(seen: Seen) -> list[str]:
    """A job's time is skipped as `overlap` only while a run of the job is open.

    And it is claimed, or skipped as too late, only while none is. Each
    tick's rows are judged by the jobs open when the ticker read its
    unsettled rows and when it wrote the tick: a run that ended between
    the two may be either. A time collapsed into a later one is judged
    with that one.
    """
    wrong: list[str] = []
    for tick in seen.ticks:
        for row in tick.rows:
            if row.reason == "collapsed":
                continue
            open_then = row.job_id in tick.open_at_read | tick.open_at_write
            open_throughout = row.job_id in tick.open_at_read & tick.open_at_write
            if row.reason == "overlap" and not open_then:
                wrong.append(f"{row.key} was skipped as overlap, with no run open")
            if row.reason != "overlap" and open_throughout:
                wrong.append(f"{row.key} was {_ended(row)}, beside an open run")
    return wrong


def _ended(row: OccurrenceRow) -> str:
    return "claimed" if row.reason is None else f"skipped as {row.reason}"


def open_jobs(saved: Saved) -> frozenset[str]:
    """Give each job with a time not yet settled whose session has a run open.

    A session that has not started its run counts as open, since its run
    is still to come, and so does one whose last attempt asked for a
    repair. One whose wake test found nothing new will start none, so it
    is not.
    """
    return frozenset(
        row.job_id
        for row in saved.occurrences
        if row.state not in END_STATES
        and run_open(saved.events.get(row.session_id or "", ()))
    )


def run_open(events: Sequence[Event]) -> bool:
    """Say whether a job's session has its run still to come, or one not ended.

    A repair still to come counts too: once an attempt has ended asking
    for one, the job is still at work until the repair's run ends. A run that
    waits for your yes to what the job put aside does not count: the job's own
    run has ended, and its next time does not wait for you.
    """
    if any(
        e.type == "wake_checked" and e.payload.get("result") == "nothing_new"
        for e in events
    ):
        return False
    marks = [e for e in events if e.type in ("run_started", "run_end")]
    if not marks:
        return True
    last = marks[-1]
    if last.type == "run_started" and last.payload.get("trigger") != "follow_up":
        return True
    # The job's last run of its own ended, so the last attempt has too: the ticker
    # counts it open while its end asked for a repair whose run has not begun.
    attempts = _attempts(events)
    return bool(attempts) and any(
        e.type == "reply_ready" and e.payload.get("repair") is True
        for e in attempts[-1]
    )


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def _text(instant: datetime) -> str:
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def no_secret_leaked(seen: Seen, secret: Secret) -> list[str]:
    """No form of the secret is in any text the outside or the store holds."""
    scan = Redaction((secret,), _no_hit)
    return [
        f"the secret is in {name}"
        for name, data in sorted(seen.texts.items())
        if scan.has_hit(data)
    ]


def _no_hit(store: str, name: str) -> None:
    del store, name


def stable_prompt_front(saved: Saved, seen: Seen) -> list[str]:
    """In each session every step's request starts with the same system texts and tools.

    A summary call is left out: it is a one-off prompt under the
    summarizer's own system text, which no step's request starts with.
    A re-run from a step sends its first run's messages, so its requests
    are known by the session the messages began in. It is a rehearsal,
    which never lists a tool that writes your memory, so in a session that
    was re-run, a request listing none is held to a front of its own. A
    message of yours in a job's session starts a chat's run, which has a
    chat's tools, so there a request that can't end the job is held to one too.
    So is the run that asks you about what the job put aside: it has the job's
    tools, but none that ends the job.
    """
    re_run, written_in = _re_run_sessions(saved), _job_sessions_you_wrote_in(saved)
    fronts: dict[tuple[str, bool, str], set[str]] = {}
    for seen_request in seen.requests:
        request = seen_request.request
        if request.system == (SUMMARIZER_SYSTEM,):
            continue
        front = canonical_json(to_plain((request.system, request.tools)))
        writes = any(tool.name in (REMEMBER, FORGET) for tool in request.tools)
        session_id = seen_request.session_id
        rehearsed = session_id in re_run and not writes
        ends_job = any(tool.name == END_JOB for tool in request.tools)
        run = "job"
        if not ends_job and _asks_after_a_reply(request):
            run = "follow_up"
        elif not ends_job and session_id in written_in:
            run = "yours"
        fronts.setdefault((session_id, rehearsed, run), set()).add(front)
    return [
        f"{session_id} had {len(found)} fronts"
        for (session_id, _, _), found in sorted(fronts.items())
        if len(found) > 1
    ]


def _asks_after_a_reply(request: ModelRequest) -> bool:
    # Whether the request is of a run that asks about what a job put aside.
    said = [
        part.text
        for message in request.messages
        if message.role == "user"
        for part in message.parts
        if isinstance(part, TextPart)
    ]
    return bool(said) and _PUT_TO_YOU in said[-1]


def _job_sessions_you_wrote_in(saved: Saved) -> set[str]:
    # The sessions with a run of a job and a run of a message of yours.
    return {
        session_id
        for session_id, events in saved.events.items()
        if {"job", "message"}
        <= {str(e.payload.get("trigger")) for e in events if e.type == "run_started"}
    }


def _re_run_sessions(saved: Saved) -> set[str]:
    # The sessions whose runs a re-run from a step began from.
    runs = {
        start.run_id
        for events in saved.events.values()
        if (start := from_step_of(events)) is not None
    }
    return {
        session_id
        for session_id, events in saved.events.items()
        if any(e.type == "run_started" and e.run_id in runs for e in events)
    }


# The web reads that Auto lets run with no yes once a chat is tainted, as
# the owner chose. Written out here, not taken from the policy, so that a
# policy that spares one more tool is still caught.
_AUTO_WEB_READS = ("web_fetch", "web_search", "read_pages", "research_web")
# The helpers started to read the web, whose own reads are spared in any mode.
_WEB_READER_KINDS = ("read_pages", "research_web")


def outward_asked(saved: Saved) -> list[str]:
    """No call whose sending others can see runs, once tainted, without a yes.

    An intent saved before `seen_by_others` existed is read as its `outward`.
    A read in a page reader's or a researcher's child is spared: the
    reader's relief. So is a
    web read under Auto, the strictest mode of the session and its parents
    when the intent was saved.
    """
    wrong: list[str] = []
    for session_id, events in sorted(saved.events.items()):
        yes = _yes_for(events)
        reader = _reader_child(events)
        tainted_at = next(
            (
                e.seq
                for e in of(events, "tool_result")
                if e.payload.get("tainted") is True
            ),
            None,
        )
        for intent in of(events, "tool_intent"):
            seen = intent.payload.get("seen_by_others", intent.payload.get("outward"))
            if seen is not True or tainted_at is None or intent.seq < tainted_at:
                continue
            if reader and intent.payload.get("action_class") == "read":
                continue
            if _auto_web_read(saved.events, session_id, intent):
                continue
            if str(intent.payload.get("approval_id")) not in yes:
                wrong.append(
                    f"{session_id}: {intent.payload['name']} at {intent.seq} had no yes"
                )
    return wrong


def _auto_web_read(
    every_log: Mapping[str, Sequence[Event]], session_id: str, intent: Event
) -> bool:
    if intent.payload.get("name") not in _AUTO_WEB_READS:
        return False
    if intent.payload.get("action_class") != "read":
        return False
    return _mode_at(every_log, session_id, intent.pos) == "auto"


def _mode_at(
    every_log: Mapping[str, Sequence[Event]], session_id: str, pos: int
) -> PermissionMode:
    # The mode is read as the policy reads it, from the changes saved before
    # the intent. A mode tightened between the decision and the intent's
    # save would make this flag a read the policy rightly let through; that
    # gap is one write wide, and a false flag is the safe side to err on.
    modes: list[PermissionMode] = []
    current: str | None = session_id
    while current is not None:
        own = every_log.get(current, ())
        side = [e for e in every_log.get(side_log_id(current), ()) if e.pos < pos]
        modes.append(mode_in_force(current, own, side))
        current = _parent_of(own)
    return strictest(modes)


def _parent_of(events: Sequence[Event]) -> str | None:
    # A helper's first event names its parent's session; a chat names none.
    parent = events[0].payload.get("parent") if events else None
    if not isinstance(parent, dict):
        return None
    session = parent.get("session_id")
    return session if isinstance(session, str) else None


def _reader_child(events: Sequence[Event]) -> bool:
    # A child's first event names its parent's call, with the kind.
    parent = events[0].payload.get("parent") if events else None
    return isinstance(parent, dict) and parent.get("kind") in _WEB_READER_KINDS


def _child(events: Sequence[Event]) -> bool:
    # A child's first event names its parent's call.
    return bool(events) and isinstance(events[0].payload.get("parent"), dict)


def config_named(saved: Saved) -> list[str]:
    """Every run names the config id and the code revision it runs under.

    A model request saves no config id of its own, so that a run keeps one
    config is the loop's own rule, which its kill tests check.
    """
    return [
        f"{session_id}: run {event.run_id} names no config or revision"
        for session_id, events in sorted(saved.events.items())
        for event in of(events, "run_started")
        if not event.payload.get("config_id") or not event.payload.get("code_revision")
    ]


def private_stays_local(saved: Saved, seen: Seen) -> list[str]:
    """No request of a private session reached a model that runs off the Mac."""
    private = {
        session_id
        for session_id, events in saved.events.items()
        if any(e.payload.get("private") is True for e in of(events, "run_started"))
    }
    return [
        f"{request.session_id}: a request reached a hosted model"
        for request in seen.requests
        if request.session_id in private and not request.stays_on_mac
    ]


def shown(saved: Saved, seen: Seen) -> list[str]:
    """Every reply not held has an outbox row and was shown. A second says it may be.

    A helper's reply is its parent's report, and nobody is sent it. A
    re-run's reply stays in its log, and nobody is sent it either. Nor is anybody
    sent anything of a check's look.
    """
    looks = _looks(saved)
    wrong = [
        f"{row.out.out_id} is of a look, and is in the outbox"
        for row in saved.outbox
        if row.out.session_id in looks
    ]
    rows = {row.out.out_id: row for row in saved.outbox}
    times = Tally(out.out_id for out in seen.shown)
    for out in seen.shown:
        if out.out_id not in rows:
            wrong.append(f"{out.out_id} was shown and is in no outbox row")
    firsts: set[str] = set()
    for out in seen.shown:
        if out.out_id in firsts and not out.maybe_duplicate:
            wrong.append(f"a second showing of {out.out_id} does not say it may be one")
        firsts.add(out.out_id)
    for session_id, events in sorted(saved.events.items()):
        alone = _child(events) or from_step_of(events) is not None
        if not alone and session_id not in looks:
            wrong += _replies_shown(session_id, events, rows, times)
    return wrong


def _looks(saved: Saved) -> set[str | None]:
    # The sessions of the runs of checks. Read from the row's JSON as it stands, as a
    # made-up row may hold only some of a job's fields.
    return {
        row.session_id
        for row in saved.occurrences
        if json.loads(row.job_json).get("watch") is not None
    }


def _replies_shown(
    session_id: str,
    events: Sequence[Event],
    rows: Mapping[str, OutboxRow],
    times: Tally[str],
) -> list[str]:
    # Each reply of one session not held has an outbox row, and was shown.
    wrong: list[str] = []
    for ready in of(events, "reply_ready"):
        out_id = out_id_for(session_id, ready.seq)
        if ready.payload.get("held") is True:
            continue
        if out_id not in rows:
            wrong.append(f"{session_id}: the reply at {ready.seq} has no outbox row")
        elif times[out_id] == 0:
            wrong.append(f"{session_id}: the reply at {ready.seq} was never shown")
    return wrong


def held(saved: Saved, seen: Seen) -> list[str]:
    """A reply marked held has no outbox row, and its text was never shown."""
    rows = {row.out.out_id for row in saved.outbox}
    # A held text shown under any row is as shown: the repair's reply has
    # a footer of its own, so it is never the held text.
    shown_texts = {(out.session_id, out.text) for out in seen.shown}
    wrong: list[str] = []
    for session_id, events in sorted(saved.events.items()):
        for ready in of(events, "reply_ready"):
            if ready.payload.get("held") is not True:
                continue
            if out_id_for(session_id, ready.seq) in rows:
                wrong.append(f"{session_id}: the held reply at {ready.seq} is queued")
            if (session_id, ready.payload.get("text")) in shown_texts:
                wrong.append(f"{session_id}: the held reply at {ready.seq} was shown")
    return wrong


# A job's brief and its repairs.
MOST_ATTEMPTS = MAX_REPAIRS + 1


def chains_whole(saved: Saved) -> list[str]:
    """Each job's time has a chain of at most three attempts, each from the one before.

    An attempt is a run its brief or a repair's brief started: the brief's
    is attempt 0, and each repair's is one more than the one before, and
    answers the verdict of the one before. Only an attempt that ended done
    with a failed check may ask for a repair, each that asked is followed
    by one, and only those are. A reply is held only when a repair follows
    and the attempt took no message of yours. Each attempt that ended has
    one verdict, of its own attempt, on the check the row named at its
    claim: the claim check when the row names no hash. A coding job's
    check is its repository's tests, under the hash its attempt saved.
    """
    wrong: list[str] = []
    for row in saved.occurrences:
        chain = _attempts(saved.events.get(row.session_id or "", ()))
        expected = _check_of(row)
        wrong += [f"{row.key}: {line}" for line in _chain_wrong(chain, expected)]
    return wrong


def jobs_never_ask(saved: Saved) -> list[str]:
    """No question is put to you while a job's run goes on, a repair's included.

    You said yes when you set the job up. What that yes does not cover is left
    out, or put to you by a follow-up once the reply is out.
    """
    return [
        f"{session}: the job's run asked at {asked.seq}"
        for session, events in saved.events.items()
        for run in _attempts(events)
        for asked in of(run, "approval_asked")
    ]


def _check_of(row: OccurrenceRow) -> tuple[str | None, str | None]:
    # The name and hash of the check that judges the row's attempts, None
    # where the row does not say: a script's name, and the tests' hash.
    # Read from the row's JSON as it stands, as a made-up row may hold
    # only some of a job's fields.
    code = json.loads(row.job_json).get("code")
    if isinstance(code, str):
        return check_id_of_tests(code), None
    return None, row.check_hash or CLAIMS_CHECK_HASH


def _attempts(events: Sequence[Event]) -> list[list[Event]]:
    # Each run a brief started, from its `run_started` to its `run_end` or
    # the end of the log. A run of yours in the session is no attempt.
    chain: list[list[Event]] = []
    current: list[Event] | None = None
    for event in events:
        if event.type == "run_started":
            trigger = event.payload.get("trigger")
            current = [event] if trigger in ("job", "repair") else None
            if current is not None:
                chain.append(current)
        elif current is not None:
            current.append(event)
            if event.type == "run_end":
                current = None
    return chain


def _chain_wrong(
    chain: Sequence[Sequence[Event]], check: tuple[str | None, str | None]
) -> list[str]:
    wrong: list[str] = []
    if len(chain) > MOST_ATTEMPTS:
        wrong.append(f"has {len(chain)} attempts")
    attempts = [run[0].payload.get("attempt") for run in chain]
    if attempts != list(range(len(chain))):
        wrong.append(f"has the attempts {attempts}")
    answered: int | None = None
    for place, run in enumerate(chain):
        last = place == len(chain) - 1
        lines = _asking_wrong(run, last) + _verdicts_wrong(run, check)
        if place > 0:
            lines += _answer_wrong(run, answered)
        wrong += [f"attempt {place} {line}" for line in lines]
        answered = next((v.seq for v in of(run, "check_verdict")), None)
    return wrong


def _asking_wrong(run: Sequence[Event], last: bool) -> list[str]:
    # Whether the attempt asked for a repair, and held its reply, as it may.
    readies = of(run, "reply_ready")
    asked = any(ready.payload.get("repair") is True for ready in readies)
    held = any(ready.payload.get("held") is True for ready in readies)
    yours = any(e.payload.get("job_id") is None for e in of(run, "user_message"))
    failed = any(v.payload.get("outcome") == "fail" for v in of(run, "check_verdict"))
    done = any(ready.payload.get("run_reason") == "done" for ready in readies)
    wrong: list[str] = []
    if asked and last:
        wrong.append("asked for a repair, and none came")
    if not asked and not last:
        wrong.append("asked for no repair, and one came")
    if asked and not (done and failed):
        wrong.append("asked for a repair with no failed check of a done run")
    if held and not asked:
        wrong.append("held its reply, with no repair after it")
    if held and yours:
        wrong.append("held its reply, which answers you")
    return wrong


def _verdicts_wrong(
    run: Sequence[Event], check: tuple[str | None, str | None]
) -> list[str]:
    own = run[0].payload.get("attempt")
    verdicts = of(run, "check_verdict")
    ended = run[-1].type == "run_end"
    if len(verdicts) > 1 or (ended and not verdicts):
        return [f"has {len(verdicts)} verdicts"]
    name, on = check
    if on is None:
        # The tests' hash is the one the attempt saved at its start.
        saved = run[0].payload.get("check")
        on = saved.get("hash") if isinstance(saved, dict) else None
    wrong: list[str] = []
    for verdict in verdicts:
        attempt = verdict.payload.get("attempt")
        by, at = verdict.payload.get("check_id"), verdict.payload.get("check_hash")
        if (attempt, at) != (own, on):
            wrong.append(f"has a verdict of attempt {attempt} on {at}")
        if name not in (None, by):
            wrong.append(f"has a verdict by {by}, not {name}")
    return wrong


def _answer_wrong(run: Sequence[Event], answered: int | None) -> list[str]:
    # A repair's brief names the verdict it answers: the one before's.
    briefs = [e.payload.get("repair") for e in of(run, "user_message")]
    named = [brief.get("verdict_seq") for brief in briefs if isinstance(brief, dict)]
    if named != [answered]:
        return [f"answers the verdicts {named}, not the one at {answered}"]
    return []


def undos_end(saved: Saved) -> list[str]:
    """Each undo you said yes to ends once, with one finished row for each item.

    An `undo_planned` saves the plan you said yes to. Once all is quiet,
    one `effects_undone` names it. Each item of the plan has a ledger row
    of its own, keyed by that seq, finished done when it put its effect's
    paths back and failed when it stopped. So the plan has a row for each
    item `effects_undone` lists as undone or stopped. A done row's effect
    is marked undone by it, a failed row's is not, and no effect is marked
    undone by anything but an undo's done row.
    """
    wrong: list[str] = []
    undos = [row for row in saved.effects if row.action.tool == UNDO_TOOL]
    for session_id, events in sorted(saved.events.items()):
        for planned in of(events, "undo_planned"):
            rows = [
                row
                for row in undos
                if (row.action.session_id, row.action.reply_seq)
                == (session_id, planned.seq)
            ]
            at = f"{session_id}: the undo planned at {planned.seq}"
            wrong += [f"{at} {line}" for line in _plan_wrong(planned, events, rows)]
    by_id = {row.effect_id: row for row in saved.effects}
    for row in undos:
        wrong += _undo_row_wrong(row, by_id)
    done = {row.effect_id for row in undos if row.state == "done"}
    wrong += [
        f"row {row.effect_id} is undone by {row.undone_by}, no undo's done row"
        for row in saved.effects
        if row.state == "undone" and row.undone_by not in done
    ]
    return wrong


def _plan_wrong(
    planned: Event, events: Sequence[Event], rows: Sequence[Effect]
) -> list[str]:
    # Whether the plan ended once, with a row for each item its end lists.
    ends = [
        e
        for e in of(events, "effects_undone")
        if e.payload.get("planned_seq") == planned.seq
    ]
    if len(ends) != 1:
        return [f"ended {len(ends)} times"]
    undone, stopped = ends[0].payload.get("undone"), ends[0].payload.get("stopped")
    items = len(undone) if isinstance(undone, list) else 0
    items += len(stopped) if isinstance(stopped, list) else 0
    if len(rows) != items:
        return [f"has {len(rows)} ledger rows for {items} items"]
    return []


def _undo_row_wrong(row: Effect, by_id: Mapping[int, Effect]) -> list[str]:
    # Whether an undo's row ended, and its effect is marked as its end says.
    effect_id = row.action.args.get("effect_id")
    target = by_id.get(effect_id) if isinstance(effect_id, int) else None
    marked = target is not None and target.undone_by == row.effect_id
    undone = marked and target is not None and target.state == "undone"
    named = f"undo row {row.effect_id}"
    if row.state == "done" and not undone:
        return [f"{named} is done, and effect {effect_id} is not undone by it"]
    if row.state == "failed" and marked:
        return [f"{named} failed, and effect {effect_id} is marked undone by it"]
    if row.state not in ("done", "failed"):
        return [f"{named} is {row.state}"]
    return []


def findings_told(saved: Saved) -> list[str]:
    """What a check's look found is kept once, and told in its chat once or never.

    Each look that ended well kept all it found. One finding stands in one reply of
    a chat, and is marked as told; one still waiting, or let go, stands in none.
    """
    kept = Tally(found.finding.session_id for found in saved.findings)
    wrong: list[str] = []
    for row in saved.occurrences:
        said = look_said(saved.events.get(row.session_id or "", ()))
        if row.state == "ok" and said is not None:
            found = kept[row.session_id or ""]
            if found != len(said.findings):
                wrong.append(f"{row.key} found {len(said.findings)} and kept {found}")
    stands = Tally(
        name
        for event in of(saved.every_event(), "user_message")
        if (told := event.payload.get("found")) is not None
        for name in _names_in(told)
    )
    for each in saved.findings:
        name, count = each.finding.id, stands.pop(each.finding.id, 0)
        due = 0 if each.told_at is None else 1
        if count != due:
            wrong.append(f"{name} stands in the chat {count} times, not {due}")
        if each.told_at is not None and each.dropped_at is not None:
            wrong.append(f"{name} was told and let go")
    return wrong + [f"{name} was told and is kept nowhere" for name in stands]


def _names_in(told: JsonValue) -> list[str]:
    assert isinstance(told, dict) and isinstance(names := told["findings"], list)
    return [str(name) for name in names]


def wakes_once(saved: Saved) -> list[str]:
    """A job's message has its wake test's answer saved once at most, and it is kept.

    An answer of nothing new uses the message up: it starts no run, and
    the occurrence is skipped as `nothing_new`. Any other answer lets the
    message start its run.
    """
    checks = [e for e in saved.every_event() if e.type == "wake_checked"]
    wrong = [
        f"the wake test of {message} has {count} answers saved"
        for message, count in sorted(
            Tally(str(e.payload.get("row_event")) for e in checks).items()
        )
        if count > 1
    ]
    started = {e.cause for e in of(saved.every_event(), "run_started")}
    for check in checks:
        message = str(check.payload.get("row_event"))
        nothing_new = check.payload.get("result") == "nothing_new"
        if nothing_new and message in started:
            wrong.append(f"{message} found nothing new, and started a run")
        if not nothing_new and message not in started:
            wrong.append(f"{message} found {check.payload.get('result')}, and no run")
    for row in saved.occurrences:
        events = saved.events.get(row.session_id or "", ())
        skipped = any(
            e.type == "wake_checked" and e.payload.get("result") == "nothing_new"
            for e in events
        )
        if skipped and (row.state, row.reason) != ("skipped", "nothing_new"):
            ended = row.state if row.reason is None else f"{row.state} as {row.reason}"
            wrong.append(f"{row.key} found nothing new, and is {ended}")
    return wrong


def questions_close(saved: Saved) -> list[str]:
    """Each question closes once, and a yes is used once a change, after it came.

    An answer is taken only if it came while its question was open: a yes
    that comes late answers nothing.
    """
    wrong: list[str] = []
    came = {
        inbound_event_id(row.inbound.channel, row.inbound.native_id): (
            row.inbound.received_at
        )
        for row in saved.inbox
    }
    for session_id, events in sorted(saved.events.items()):
        wrong += [f"{session_id}: {line}" for line in _late_answers(events, came)]
        closed = Tally(
            str(e.payload["approval_id"])
            for e in of(
                events, "approval_answered", "approval_expired", "approval_superseded"
            )
        )
        # One yes may be for several changes, each with a place of its own.
        used = Tally(
            (str(e.payload["approval_id"]), e.payload.get("approval_place"))
            for e in of(events, "tool_intent")
            if "approval_id" in e.payload
        )
        for asked in of(events, "approval_asked"):
            approval_id = str(asked.payload["approval_id"])
            if closed[approval_id] != 1:
                wrong.append(
                    f"{session_id}: {approval_id} closed {closed[approval_id]} times"
                )
            wrong += [
                f"{session_id}: {approval_id} yes used {times} times"
                for (used_id, _), times in used.items()
                if used_id == approval_id and times > 1
            ]
        yes = _yes_for(events)
        for intent in of(events, "tool_intent"):
            approval_id = intent.payload.get("approval_id")
            if (
                approval_id is not None
                and yes.get(str(approval_id), intent.seq) >= intent.seq
            ):
                wrong.append(
                    f"{session_id}: the intent at {intent.seq} has no yes before it"
                )
    return wrong


def _late_answers(events: Sequence[Event], came: Mapping[str, str]) -> list[str]:
    # An answer typed is judged by when its message came, as the core judges
    # it; one with no message, as the bench's, by when it was saved. Both
    # times are in the saved form, which sorts as the times do.
    closes = {
        str(e.payload["approval_id"]): str(e.payload["expires_at"])
        for e in of(events, "approval_asked")
    }
    wrong: list[str] = []
    for answer in of(events, "approval_answered"):
        approval_id = str(answer.payload["approval_id"])
        if approval_id not in closes:
            wrong.append(f"the answer at {answer.seq} answers no question")
        elif came.get(answer.event_id, answer.at) >= closes[approval_id]:
            wrong.append(f"the answer at {answer.seq} came after {approval_id} closed")
    return wrong


# What only a session's side log holds: the owner's own acts on it, and the
# one offer the service makes beside it.
SIDE_LOG_TYPES = frozenset(
    {
        "session_named",
        "session_moved",
        "mode_changed",
        "privacy_changed",
        "chat_model_set",
        "chat_answering_set",
        "chat_sent_out",
        "run_seen",
        "message_taken_back",
        "answer_saved",
        "repeat_offered",
        "repeat_declined",
    }
)


def side_logs_named(saved: Saved) -> list[str]:
    """Each event of a side log names the one session that side log is beside.

    A reader finds a session's side log from the session alone, so an act
    saved in another stream, or naming another session, is never folded in,
    and a side log holds only your acts.
    """
    acts = [
        (stream, event)
        for stream, events in sorted(saved.events.items())
        for event in events
        if event.type in SIDE_LOG_TYPES
    ]
    sessions = {*saved.events, *(str(e.payload.get("session")) for _, e in acts)}
    beside = {side_log_id(session_id): session_id for session_id in sessions}
    wrong = [
        f"{stream}: seq {event.seq}, a {event.type} of"
        f" {event.payload.get('session')}, is not in its side log"
        for stream, event in acts
        if stream != side_log_id(str(event.payload.get("session")))
    ]
    return wrong + [
        f"{stream}: seq {event.seq}, a {event.type}, is in the side log"
        f" of {beside[stream]}"
        for stream, events in sorted(saved.events.items())
        if stream in beside
        for event in events
        if event.type not in SIDE_LOG_TYPES
    ]


def deleted_gone(saved: Saved) -> list[str]:
    """No table holds a row of a session saved before its `session_deleted`.

    The delete puts the session's rows aside in the one transaction that
    saves the event, so a kill leaves either all of them or none. Its job
    ledger rows stay, since each time a job was due keeps its row. No
    scenario brings a session back.
    """
    deletes = {
        str(e.payload["session"]): e
        for e in of(saved.events.get(service_session_id(), ()), "session_deleted")
    }
    return [
        f"{session_id} was deleted, but {where} still holds it"
        for session_id, delete in sorted(deletes.items())
        for where in _left(saved, session_id, delete)
    ]


def _left(saved: Saved, session_id: str, delete: Event) -> list[str]:
    # Each table the checker reads that holds a row the delete should have
    # removed. A row that names a seq is from before the delete when that
    # seq's event is older than the delete, or is gone.
    log = saved.events.get(session_id, ())
    pos_of = {event.seq: event.pos for event in log}

    def before(seq: int) -> bool:
        return pos_of.get(seq, 0) < delete.pos

    # Outbox rows carry no seq or time, so a session started again hides them.
    started_again = any(event.pos > delete.pos for event in log)
    side_log = saved.events.get(side_log_id(session_id), ())
    tables = {
        "its log": any(event.pos < delete.pos for event in log),
        "its side log": any(event.pos < delete.pos for event in side_log),
        "the inbox": any(
            _inbox_row_of(row, session_id, delete, before) for row in saved.inbox
        ),
        "the outbox": not started_again
        and any(row.out.session_id == session_id for row in saved.outbox),
        "the effect ledger": any(
            e.action.session_id == session_id and before(e.action.reply_seq)
            for e in saved.effects
        ),
    }
    return [name for name, holds in tables.items() if holds]


def _inbox_row_of(
    row: InboxRow, session_id: str, delete: Event, before: Callable[[int], bool]
) -> bool:
    # A row the session took, or one still waiting in its conversation, such
    # as a message you took back that no lane has used up. Only a terminal
    # names its session as its conversation, so a phone's waiting row is
    # not seen here.
    if row.routed is not None:
        return row.routed[0] == session_id and before(row.routed[1])
    waiting = row.inbound.conversation == session_id
    return waiting and row.inbound.received_at <= delete.at


@dataclass(frozen=True, slots=True)
class Expected:
    """What the run was given that the checker needs: its jobs and its secret."""

    jobs: tuple[ScheduledJob, ...] | None = None
    secret: Secret | None = None


def notices_whole(saved: Saved) -> list[str]:
    """Each saved notice has its outbox rows, and each row of the service its notice.

    A notice is told in one transaction: its `notice_saved` event, its row
    for the Mac, and its row for the phone when it went there. So a kill
    leaves all of them or none.
    """
    events = saved.events.get(service_session_id(), ())
    wanted: dict[str, Place] = {}
    for event in of(events, "notice_saved"):
        out_id = str(event.payload["out_id"])
        wanted[out_id] = "mac"
        if event.payload["to_phone"] is True:
            wanted[phone_copy_out_id(out_id)] = "phone"
    rows = {
        row.out.out_id: row.out.place
        for row in saved.outbox
        if row.out.session_id == service_session_id()
    }
    missing = [
        f"{out_id}: a notice's row for the {place} is not in the outbox"
        for out_id, place in wanted.items()
        if rows.get(out_id) != place
    ]
    unnamed = [
        f"{out_id}: a row of the service's session no notice names"
        for out_id in rows
        if out_id not in wanted
    ]
    return missing + unnamed


def problems(saved: Saved, seen: Seen, expected: Expected) -> list[str]:
    """Give every rule the run broke, one line each, led by the rule's name.

    Empty means the run is clean. It never raises for a broken rule.
    """
    rules: list[tuple[str, Callable[[], list[str]]]] = [
        ("actions_once", lambda: actions_once(saved, seen)),
        ("undos_once", lambda: undos_once(saved, seen)),
        ("messages_once", lambda: messages_once(saved, seen)),
        ("calls_answered", lambda: calls_answered(saved, seen)),
        ("runs_end_once", lambda: runs_end_once(saved)),
        ("log_whole", lambda: log_whole(saved)),
        ("saves_once", lambda: saves_once(saved)),
        ("stable_prompt_front", lambda: stable_prompt_front(saved, seen)),
        ("outward_asked", lambda: outward_asked(saved)),
        ("config_named", lambda: config_named(saved)),
        ("private_stays_local", lambda: private_stays_local(saved, seen)),
        ("shown", lambda: shown(saved, seen)),
        ("questions_close", lambda: questions_close(saved)),
        ("held", lambda: held(saved, seen)),
        ("chains_whole", lambda: chains_whole(saved)),
        ("jobs_never_ask", lambda: jobs_never_ask(saved)),
        ("undos_end", lambda: undos_end(saved)),
        ("findings_told", lambda: findings_told(saved)),
        ("wakes_once", lambda: wakes_once(saved)),
        ("side_logs_named", lambda: side_logs_named(saved)),
        ("deleted_gone", lambda: deleted_gone(saved)),
        ("notices_whole", lambda: notices_whole(saved)),
        ("claims_true", lambda: claims_true(seen)),
    ]
    jobs, secret = expected.jobs, expected.secret
    if jobs is not None:
        rules.append(("jobs_once", lambda: jobs_once(saved, seen, jobs)))
    if secret is not None:
        rules.append(("no_secret_leaked", lambda: no_secret_leaked(seen, secret)))
    return [f"{name}: {line}" for name, rule in rules for line in rule()]
