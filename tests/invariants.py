"""One checker for every run of the service: the rules that hold wherever it was killed.

It reads only what was saved and what the outside saw, never what a
process held, so a run killed at any write is checked the same way as a
calm one. Each rule is a function that gives one line per break, and
`problems` gives them all, each line led by its rule's name.
"""

from collections import Counter as Tally
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from lamplighter.adapters.redacting import Redaction
from lamplighter.core.undo_plan import MAY_HAVE_RUN, UNDO_TOOL
from lamplighter.ports import (
    Effect,
    Event,
    Inbound,
    ModelRequest,
    OccurrenceRow,
    Outbound,
    ScheduledJob,
    Secret,
    canonical_json,
    inbound_event_id,
    out_id_for,
    to_plain,
)
from lamplighter.ports.job_ledger import END_STATES
from tests.job_oracle import due_times
from tests.kill_kit import calls_wrong, changes_wrong, runs_wrong

# The last horizon a ticker saved is at most this long before the service
# went quiet: two turns of its 15 second loop.
LAST_TICK_SLACK = timedelta(seconds=30)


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

    `wall` is the wall clock at the call, in the saved time form.
    """

    horizons: Mapping[str, str]
    wall: str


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


@dataclass(frozen=True, slots=True)
class Jobs:
    """The jobs in force through the run, in their file's zone."""

    zone: str
    jobs: tuple[ScheduledJob, ...]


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
    # not told apart by session, so this runs once over all.
    rows = {row.effect_id: row for row in saved.effects}
    wrong += changes_wrong(saved.every_event(), rows, seen.changes)
    for key, count in Tally(seen.changes).items():
        if count > may[key]:
            wrong.append(f"{key[0]} {key[1]} changed {count} times, {may[key]} allowed")
    return wrong


def undos_once(saved: Saved, seen: Seen) -> list[str]:
    """Each undo call reaches its connector at most once, and its row tells of it.

    An undo's row is begun before its call goes, and ends done or failed.
    The rows and the calls are matched by target, as `server/tool`: no
    more calls reached a target than its rows say may have sent, and no
    more rows say done than calls reached it. A change is undone exactly
    when an undo of it is done, and every undo you said yes to ends.
    """
    rows = [
        row
        for row in saved.effects
        if row.action.tool == UNDO_TOOL and row.action.action_class == "compensable"
    ]
    wrong = [
        f"undo row {row.effect_id} is {row.state}"
        for row in rows
        if row.state not in ("done", "failed")
    ]
    wrong += _made_up_calls_wrong(rows, seen)
    wrong += _undone_marks_wrong(rows, saved)
    return wrong + _undos_ended(saved)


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


def _undone_marks_wrong(rows: Sequence[Effect], saved: Saved) -> list[str]:
    # A connector's change is compensable. A file's undo marks other
    # changes undone, and its rows are not among `rows`.
    made_up_for = {
        str(row.action.args.get("effect_id")) for row in rows if row.state == "done"
    }
    changes = [row for row in saved.effects if row.action.tool != UNDO_TOOL]
    undone = {str(row.effect_id) for row in changes if row.state == "undone"}
    wrong = [
        f"row {row.effect_id} of {row.action.tool} is undone by no undo that is done"
        for row in changes
        if row.action.action_class == "compensable"
        and str(row.effect_id) in undone - made_up_for
    ]
    wrong += [
        f"row {row.effect_id} of {row.action.tool} was made up for and is not undone"
        for row in changes
        if str(row.effect_id) in made_up_for - undone
    ]
    return wrong


def _undos_ended(saved: Saved) -> list[str]:
    # Each undo you said yes to ends with one `effects_undone`.
    wrong: list[str] = []
    for session_id, events in saved.events.items():
        planned = len(of(events, "undo_planned"))
        ended = len(of(events, "effects_undone"))
        if planned != ended:
            wrong.append(f"{session_id} saved {planned} undos and ended {ended}")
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
    """Every message given is saved, taken into a session once, and starts one run.

    A message or a stop the service has not taken by the end is lost.
    """
    wrong: list[str] = []
    rows = {(row.inbound.channel, row.inbound.native_id): row for row in saved.inbox}
    every = saved.every_event()
    # A message you type is saved as what you said, or, when it answers a
    # question, as the answer.
    said = Tally(e.event_id for e in of(every, "user_message", "approval_answered"))
    started = Tally(e.cause for e in of(every, "run_started"))
    for key in dict.fromkeys(seen.given):
        row = rows.get(key)
        if row is None:
            wrong.append(f"message {key[1]} on {key[0]} is not in the inbox")
            continue
        if row.routed is None:
            wrong.append(f"message {key[1]} on {key[0]} was never taken")
            continue
        # A stop is taken by marking its row, and is never saved as an event.
        if row.inbound.kind != "message":
            continue
        event_id = inbound_event_id(*key)
        if said[event_id] != 1:
            wrong.append(
                f"message {key[1]} on {key[0]} is in the log {said[event_id]} times"
            )
        if started[event_id] > 1:
            wrong.append(
                f"message {key[1]} on {key[0]} started {started[event_id]} runs"
            )
    return wrong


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


def _short(seqs: Sequence[int]) -> str:
    return ", ".join(str(seq) for seq in seqs[:12]) + (" ..." if len(seqs) > 12 else "")


def jobs_once(saved: Saved, seen: Seen, jobs: Jobs) -> list[str]:
    """Each time a job was due has one row in an end state, and no row another time.

    The range of each job is read from the scheduler's own writes: from the
    first horizon it saved to the last. No saved horizon is later than the
    wall clock at its call, and the last is at most two ticks before the
    service went quiet.
    """
    wrong = _ticks_wrong(seen)
    by_job: dict[str, list[OccurrenceRow]] = {}
    for row in saved.occurrences:
        by_job.setdefault(row.job_id, []).append(row)
        if row.state not in END_STATES:
            wrong.append(f"{row.key} is still {row.state}")
    for job in jobs.jobs:
        horizons = [
            tick.horizons[job.id] for tick in seen.ticks if job.id in tick.horizons
        ]
        rows = by_job.pop(job.id, [])
        if not horizons:
            wrong += [f"{row.key} has a row with no tick of its job" for row in rows]
            continue
        due = due_times(job, jobs.zone, _instant(horizons[0]), _instant(horizons[-1]))
        wrong += _rows_wrong(job.id, due if job.enabled else (), rows)
    wrong += [
        f"{row.key} is a row of no job in force"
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


def stable_prompt_front(seen: Seen) -> list[str]:
    """In each session every request starts with the same system texts and tools."""
    fronts: dict[str, set[str]] = {}
    for seen_request in seen.requests:
        request = seen_request.request
        front = canonical_json(to_plain((request.system, request.tools)))
        fronts.setdefault(seen_request.session_id, set()).add(front)
    return [
        f"{session_id} had {len(found)} fronts"
        for session_id, found in sorted(fronts.items())
        if len(found) > 1
    ]


def outward_asked(saved: Saved) -> list[str]:
    """No call whose sending others can see runs, once tainted, without a yes.

    An intent saved before `seen_by_others` existed is read as its `outward`.
    A read in a page reader's child is spared: the reader's relief.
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
            if str(intent.payload.get("approval_id")) not in yes:
                wrong.append(
                    f"{session_id}: {intent.payload['name']} at {intent.seq} had no yes"
                )
    return wrong


def _reader_child(events: Sequence[Event]) -> bool:
    # A child's first event names its parent's call, with the kind.
    parent = events[0].payload.get("parent") if events else None
    return isinstance(parent, dict) and parent.get("kind") == "read_pages"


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
    """Every reply has one outbox row and was shown. A second showing says so."""
    wrong: list[str] = []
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
        for ready in of(events, "reply_ready"):
            out_id = out_id_for(session_id, ready.seq)
            if out_id not in rows:
                wrong.append(
                    f"{session_id}: the reply at {ready.seq} has no outbox row"
                )
            elif times[out_id] == 0:
                wrong.append(f"{session_id}: the reply at {ready.seq} was never shown")
    return wrong


def questions_close(saved: Saved) -> list[str]:
    """Each question closes once, and a yes is used once at most, after it came.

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
        used = Tally(
            str(e.payload["approval_id"])
            for e in of(events, "tool_intent")
            if "approval_id" in e.payload
        )
        for asked in of(events, "approval_asked"):
            approval_id = str(asked.payload["approval_id"])
            if closed[approval_id] != 1:
                wrong.append(
                    f"{session_id}: {approval_id} closed {closed[approval_id]} times"
                )
            if used[approval_id] > 1:
                wrong.append(
                    f"{session_id}: {approval_id} yes used {used[approval_id]} times"
                )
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


@dataclass(frozen=True, slots=True)
class Expected:
    """What the run was given that the checker needs: its jobs and its secret."""

    jobs: Jobs | None = None
    secret: Secret | None = None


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
        ("stable_prompt_front", lambda: stable_prompt_front(seen)),
        ("outward_asked", lambda: outward_asked(saved)),
        ("config_named", lambda: config_named(saved)),
        ("private_stays_local", lambda: private_stays_local(saved, seen)),
        ("shown", lambda: shown(saved, seen)),
        ("questions_close", lambda: questions_close(saved)),
    ]
    jobs, secret = expected.jobs, expected.secret
    if jobs is not None:
        rules.append(("jobs_once", lambda: jobs_once(saved, seen, jobs)))
    if secret is not None:
        rules.append(("no_secret_leaked", lambda: no_secret_leaked(seen, secret)))
    return [f"{name}: {line}" for name, rule in rules for line in rule()]
