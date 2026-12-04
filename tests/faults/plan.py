"""A fault plan: every fault one seeded run meets, drawn from a seed or read back.

The plan is drawn as swarm testing does it: first which kinds of fault are
on for this seed, each with even odds, then how many of each kind that is
on, then each fault. A seed with only kills and a seed with only sleeps
each test something a seed with every kind would bury.
"""

import json
import random
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Literal, TypeGuard, cast

from lamplighter.core import MAX_REPAIRS
from tests.sim.stretch import DAY_S, Stretch

type FaultKind = Literal[
    "kill",
    "stop",
    "failure",
    "lie",
    "twice",
    "break",
    "sleep",
    "step",
    "telegram",
    "offline",
    "model_down",
    "long_outage",
    "check",
]
type Side = Literal["before", "after"]

# The order the kinds are drawn in. A new kind goes at the end, so every
# saved seed keeps drawing the same faults of the kinds before it.
KINDS: tuple[FaultKind, ...] = (
    "kill",
    "stop",
    "failure",
    "lie",
    "twice",
    "break",
    "sleep",
    "step",
    "telegram",
    "offline",
    "model_down",
    "long_outage",
    "check",
)
MOST_KILLS = 6
MOST_OF_A_KIND = 3
# The stores a `failure` can make answer unavailable, by their crash point names.
STORES = ("blobs", "conversations", "effects", "inbox", "jobs", "log", "outbox")
TELEGRAM_CODES = ("429", "409", "500")
# The stretch's tools that change nothing, which a lie cannot hit.
READ_TOOLS = ("note",)
LONG_OUTAGE_S = 25 * 3600.0


@dataclass(frozen=True, slots=True)
class Fault:
    """One fault. What each field holds depends on the kind.

    `at` is the true seconds from the stretch's start, except for a kill,
    where it is the number of the write the process dies at, counted over
    the whole run as the hook counts them. A kill's `target` is the call
    the calm run made at that write, such as a batch append of the event
    log, which is one write with several crash points. A later process
    may reach another call there, which the run reports as a stale plan.

    Other targets: a store, a call id, a message's text, a turn's reply as
    `tag#step`, a Telegram error code, `refused` or `silent`, or a job and
    how its check fails as `job/crash` or `job/timeout`. A lie, a break and
    a check hit the first play of their call, reply or job at or after
    `at`, and nothing when there is none, since a job's turn is played on
    each of its runs.

    `size` is a length in seconds, a step of the clock, a `retry_after`, a
    check's attempt, counted from 0 for the job's own run, or a share of a
    reply's pieces: the stream fails after `floor(share * (pieces + 1))`
    of them, so it may fail after every piece has come.
    """

    kind: FaultKind
    at: float
    side: Side | None = None
    target: str | None = None
    size: float | None = None


@dataclass(frozen=True, slots=True)
class FaultPlan:
    """Every fault of one run, sorted by `at`, and the seed they were drawn from.

    The order means something within a kind only: a kill's `at` counts
    writes, and every other kind's counts seconds.
    """

    seed: int
    faults: tuple[Fault, ...]


def draw_plan(seed: int, stretch: Stretch, points: Sequence[str]) -> FaultPlan:
    """Draw the plan of `seed`. `points` names the call of each write of the calm run.

    A kind with nothing to hit in this stretch, such as a lie with no
    call that changes anything, draws no fault.
    """
    draw = random.Random(seed)
    on: list[FaultKind] = [kind for kind in KINDS if draw.random() < 0.5]
    counts = {kind: draw.randint(1, _most(kind)) for kind in on}
    faults: list[Fault] = []
    for kind in on:
        for _ in range(counts[kind]):
            fault = _DRAWERS[kind](draw, stretch, points)
            if fault is not None:
                faults.append(fault)
    return FaultPlan(seed, tuple(sorted(faults, key=lambda fault: fault.at)))


def _most(kind: FaultKind) -> int:
    if kind == "kill":
        return MOST_KILLS
    if kind == "long_outage":
        return 1
    return MOST_OF_A_KIND


type _Drawer = Callable[[random.Random, Stretch, Sequence[str]], Fault | None]


def _time(draw: random.Random, stretch: Stretch) -> float:
    return draw.uniform(0.0, stretch.days * DAY_S)


def _kill(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault | None:
    if not points:
        return None
    number = draw.randint(1, len(points))
    side: Side = draw.choice(("before", "after"))
    delay = draw.uniform(10.0, 2 * 3600.0)
    return Fault("kill", number, side, points[number - 1], delay)


def _stop(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    return Fault("stop", _time(draw, stretch))


def _failure(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    at, store = _time(draw, stretch), draw.choice(STORES)
    return Fault("failure", at, target=store, size=draw.uniform(1.0, 120.0))


def _lie(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault | None:
    changes = [
        (turn.tag, call.call_id)
        for turn in stretch.turns
        for step in turn.steps
        for call in step
        if call.tool not in READ_TOOLS
    ]
    if not changes:
        return None
    tag, call_id = draw.choice(changes)
    return Fault("lie", _played_from(draw, stretch, tag), target=call_id)


def _played_from(draw: random.Random, stretch: Stretch, tag: str) -> float:
    # A message's turn plays once, at its message's time. A job's turn plays
    # on every run, so a time is drawn and the fault hits the first play
    # after it.
    sent = [
        m.at_s
        for m in (*stretch.messages, *stretch.barrier)
        if m.text.startswith(f"[{tag}] ")
    ]
    return sent[0] if sent else _time(draw, stretch)


def _twice(
    draw: random.Random, stretch: Stretch, points: Sequence[str]
) -> Fault | None:
    # Only a tagged message, so the target names one update.
    sent = [
        message
        for message in stretch.messages
        if message.place == "telegram" and message.kind in ("say", "answer_older")
    ]
    if not sent:
        return None
    message = draw.choice(sent)
    return Fault("twice", message.at_s, target=message.text)


def _break(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    # A step past the last call reply is the text reply. The reply's pieces
    # are known only once it is played, so the break is drawn as a share of
    # them.
    turn = draw.choice(stretch.turns)
    step = draw.randint(0, len(turn.steps))
    at = _played_from(draw, stretch, turn.tag)
    return Fault("break", at, target=f"{turn.tag}#{step}", size=draw.random())


def _sleep(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    return Fault("sleep", _time(draw, stretch), size=draw.uniform(60.0, 10 * 3600.0))


def _step(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    return Fault("step", _time(draw, stretch), size=draw.uniform(-120.0, 120.0))


def _telegram(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    at, code = _time(draw, stretch), draw.choice(TELEGRAM_CODES)
    retry_after = float(draw.randint(1, 30)) if code == "429" else None
    return Fault("telegram", at, target=code, size=retry_after)


def _offline(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    at, how = _time(draw, stretch), draw.choice(("refused", "silent"))
    return Fault("offline", at, target=how, size=draw.uniform(10.0, 3 * 3600.0))


def _model_down(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    return Fault(
        "model_down", _time(draw, stretch), size=draw.uniform(60.0, 3 * 3600.0)
    )


def _long_outage(draw: random.Random, stretch: Stretch, points: Sequence[str]) -> Fault:
    return Fault("long_outage", _time(draw, stretch), size=LONG_OUTAGE_S)


def _check(
    draw: random.Random, stretch: Stretch, points: Sequence[str]
) -> Fault | None:
    # The job's first run due at or after `at`, on the attempt drawn: 0 is
    # the job's own run, and each repair after a failed check is one more.
    # Only a check that is a file runs through the check port; a job with
    # none is judged on its claims, in the service itself.
    checked = [job for job in stretch.jobs if job.check is not None]
    if not checked:
        return None
    job = draw.choice(checked)
    how = draw.choice(("crash", "timeout"))
    attempt = float(draw.randint(0, MAX_REPAIRS))
    return Fault(
        "check", _time(draw, stretch), target=f"{job.job_id}/{how}", size=attempt
    )


_DRAWERS: dict[FaultKind, _Drawer] = {
    "kill": _kill,
    "stop": _stop,
    "failure": _failure,
    "lie": _lie,
    "twice": _twice,
    "break": _break,
    "sleep": _sleep,
    "step": _step,
    "telegram": _telegram,
    "offline": _offline,
    "model_down": _model_down,
    "long_outage": _long_outage,
    "check": _check,
}


def plan_json(plan: FaultPlan) -> str:
    """Give the plan as JSON text, which `read_plan` reads back to the same plan."""
    return json.dumps(asdict(plan), indent=1, sort_keys=True)


def read_plan(text: str) -> FaultPlan:
    """Read a plan from its JSON text, or raise ValueError when it does not fit.

    A saved plan must fail loudly when the code has moved on from it, such
    as a field or a kind renamed, so every field is checked.
    """
    data = json.loads(text)
    _require(isinstance(data, dict), f"a plan is no object: {data!r}")
    _require(set(data) == {"seed", "faults"}, f"a plan's fields: {sorted(data)}")
    seed, items = data["seed"], data["faults"]
    # JSON's true and false are no numbers here, though Python's are.
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError(f"no seed: {seed!r}")
    _require(isinstance(items, list), f"the faults are no list: {items!r}")
    faults = tuple(_read_fault(item) for item in items)
    ats = [fault.at for fault in faults]
    _require(ats == sorted(ats), "the faults are not in order")
    return FaultPlan(seed, faults)


def _read_fault(item: object) -> Fault:
    if not isinstance(item, dict):
        raise ValueError(f"a fault is no object: {item!r}")
    item = cast(dict[str, object], item)
    _require(set(item) == set(Fault.__slots__), f"a fault's fields: {sorted(item)}")
    kinds: list[FaultKind] = [kind for kind in KINDS if kind == item["kind"]]
    sides: list[Side | None] = [side for side in _SIDES if side == item["side"]]
    at, target, size = item["at"], item["target"], item["size"]
    _require(len(kinds) == 1, f"no fault kind {item['kind']!r}")
    _require(len(sides) == 1, f"no side {item['side']!r}")
    if not _is_number(at):
        raise ValueError(f"`at` is no number: {at!r}")
    if not (size is None or _is_number(size)):
        raise ValueError(f"`size` is no number: {size!r}")
    if not (target is None or isinstance(target, str)):
        raise ValueError(f"`target` is no text: {target!r}")
    return Fault(kinds[0], at, sides[0], target, size)


_SIDES: tuple[Side | None, ...] = ("before", "after", None)


def _is_number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _require(holds: bool, problem: str) -> None:
    if not holds:
        raise ValueError(problem)
