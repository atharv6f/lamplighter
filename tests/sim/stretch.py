"""A stretch: two simulated days of messages, jobs and model turns, drawn from a seed.

Everything in it is made up. A message and a job's brief each begin with a
tag such as `[m7]` or `[job-2]`, and the model's turn for a request is
found by that tag alone, so a request asked again after a kill gets the
same turn. A job runs many times on the same brief, so its turn is played
on every run: the model's stand-in makes each run's calls its own by the
time the run was due, which a kill does not change.
"""

import itertools
import random
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Literal

from lamplighter.ports import CLAIMS, AtTimes, Every, JsonObject, ScheduledJob, ToldLine
from tests.mail_start_kit import READ_MAIL
from tests.watch_kit import ANYONE, check_job

type Place = Literal["telegram", "terminal"]
type MessageKind = Literal["say", "stop", "new", "answer_older"]
type Answer = Literal["yes", "no", "none", "late", "wrong"]

DAYS = 2
DAY_S = 24 * 3600.0
# How long a chat's question and a job's stay open. The settings ship with
# three days, which is longer than a stretch, so none would ever close in one.
APPROVAL_MINUTES = 30
WAIT_HOURS = 12
ZONES = ("Pacific/Auckland", "America/New_York")
ANSWERS: tuple[Answer, ...] = ("yes", "no", "none", "late", "wrong")
# The made-up world's tools, one of each action class.
TOOLS = ("note", "put", "book", "launch", "post")
CHECK_ID = "the-lease"
# Each turn's replies with tool calls, before its text reply.
MOST_CALL_REPLIES = 3


@dataclass(frozen=True, slots=True)
class Message:
    """One message you send: where, when in true seconds from the start, and its text.

    `kind` is `say` for a tagged message, `stop` and `new` for those
    commands, and `answer_older` for a tagged message sent as an answer to
    a reply in a session before the last `/new`, which Telegram alone
    allows. `stop` is drawn at both places, `new` and `answer_older` only on
    Telegram.
    """

    place: Place
    at_s: float
    kind: MessageKind
    text: str


@dataclass(frozen=True, slots=True)
class StretchJob:
    """One job of the store.

    Exactly one of `every_minutes` and `daily_at` is set. `check` is the
    name of its check in the store's checks folder, or None for the
    default check of its claims.
    """

    job_id: str
    every_minutes: int | None
    daily_at: str | None
    catch_up_hours: int
    kept_here: bool
    check: str | None
    brief: str


@dataclass(frozen=True, slots=True)
class StretchCheck:
    """A check of your email, in a chat you had before the stretch.

    `mail_at_s` is when each message comes, in true seconds from the start, and
    `finds` how many things a look finds in each. The last of two is a question.
    """

    mail_at_s: tuple[float, ...]
    finds: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Call:
    """One tool call of the model, and your answer if it is asked about."""

    call_id: str
    tool: str
    arguments: JsonObject
    answer: Answer


@dataclass(frozen=True, slots=True)
class Turn:
    """The model's replies to one tagged message or job: calls, then a text."""

    tag: str
    steps: tuple[tuple[Call, ...], ...]
    text: str


@dataclass(frozen=True, slots=True)
class Stretch:
    """One seed's simulated days. A record of plain values, with no real message.

    `terminal_chats` says whether you chat at the terminal too. A terminal
    is there either way, to take a kept job's reply. `barrier` is the
    last message to each place you chat at. It is sent once everything
    else is past: at the stretch's end, or later when a fault ends later.
    Each of its messages has a turn too, with no calls.
    """

    seed: int
    days: int
    zone: str
    terminal_chats: bool
    messages: tuple[Message, ...]
    jobs: tuple[StretchJob, ...]
    turns: tuple[Turn, ...]
    barrier: tuple[Message, ...]
    check: StretchCheck | None = None


def draw_stretch(seed: int) -> Stretch:
    """Draw the stretch of `seed`. The same seed always gives the same stretch."""
    draw = random.Random(seed)
    zone = draw.choice(ZONES)
    terminal_chats = draw.random() < 0.5
    places: tuple[Place, ...] = (
        ("telegram", "terminal") if terminal_chats else ("telegram",)
    )
    messages = _messages(draw, places)
    jobs = _jobs(draw)
    tags = [tag_of(m.text) for m in messages if m.kind in ("say", "answer_older")]
    tags += [job.job_id for job in jobs]
    calls = itertools.count(1)
    turns = tuple(_turn(draw, tag, calls) for tag in tags)
    barrier = tuple(
        Message(place, DAYS * DAY_S, "say", f"[last-{place}] A made-up last word.")
        for place in places
    )
    turns += tuple(
        Turn(tag_of(m.text), (), _answer_text(tag_of(m.text))) for m in barrier
    )
    # Drawn apart from the rest, so a seed still gives the rest as it did before.
    check = _check(random.Random(f"{seed} check"))
    return Stretch(
        seed, DAYS, zone, terminal_chats, messages, jobs, turns, barrier, check
    )


def mail_id(number: int) -> str:
    """Give the id of the check's message of that place, from 0."""
    return f"mail-{number}-"


def tag_of(text: str) -> str:
    """Give the tag a message or a reply begins with, such as `m7`."""
    return text[1 : text.index("]")]


def _messages(draw: random.Random, places: tuple[Place, ...]) -> tuple[Message, ...]:
    times = sorted(draw.uniform(60.0, DAYS * DAY_S) for _ in range(draw.randint(3, 12)))
    made: list[Message] = []
    for number, at_s in enumerate(times, start=1):
        place = draw.choice(places)
        kind = _kind(draw, place, made)
        text = {"stop": "/stop", "new": "/new"}.get(
            kind, f"[m{number}] A made-up message, number {number}."
        )
        made.append(Message(place, at_s, kind, text))
    return tuple(made)


def _kind(draw: random.Random, place: Place, before: list[Message]) -> MessageKind:
    # One in seven is a command or an answer to an older reply. Only
    # Telegram has `/new` and answers to a reply, and an older session to
    # answer exists only once a tagged message came before a `/new`.
    if draw.random() >= 1 / 7:
        return "say"
    if place == "terminal":
        return "stop"
    kinds: list[MessageKind] = ["stop", "new"]
    if _older_session(before):
        kinds.append("answer_older")
    return draw.choice(kinds)


def _older_session(before: list[Message]) -> bool:
    telegram = [m.kind for m in before if m.place == "telegram"]
    if "new" not in telegram:
        return False
    last_new = len(telegram) - 1 - telegram[::-1].index("new")
    return any(kind in ("say", "answer_older") for kind in telegram[:last_new])


def _jobs(draw: random.Random) -> tuple[StretchJob, ...]:
    count = draw.randint(1, 3)
    kept_one = draw.choice((None, *range(count)))
    checked = set(draw.sample(range(count), k=draw.randint(0, min(2, count))))
    jobs: list[StretchJob] = []
    for index in range(count):
        number = index + 1
        form = draw.choice(("15", "60", "daily"))
        every = None if form == "daily" else int(form)
        daily_at = (
            f"{draw.randint(0, 23):02d}:{draw.randint(0, 59):02d}"
            if every is None
            else None
        )
        jobs.append(
            StretchJob(
                job_id=f"job-{number}",
                every_minutes=every,
                daily_at=daily_at,
                catch_up_hours=draw.choice((0, 12)),
                kept_here=index == kept_one,
                check=f"check-{number}" if index in checked else None,
                brief=f"[job-{number}] A made-up chore, number {number}.",
            )
        )
    return tuple(jobs)


def _check(draw: random.Random) -> StretchCheck | None:
    if draw.random() < 0.5:
        return None
    count = draw.randint(3, 12)
    # Some come close together, so one look is given more than one.
    times = [draw.uniform(60.0, DAYS * DAY_S) for _ in range(count)]
    times += [at_s + draw.uniform(1.0, 60.0) for at_s in times[: count // 3]]
    finds = tuple(draw.choice((0, 0, 1, 2)) for _ in times)
    return StretchCheck(tuple(sorted(times)), finds)


def _turn(draw: random.Random, tag: str, calls: Iterator[int]) -> Turn:
    steps = tuple(
        tuple(_call(draw, next(calls)) for _ in range(draw.randint(1, 2)))
        for _ in range(draw.randint(0, MOST_CALL_REPLIES))
    )
    return Turn(tag, steps, _answer_text(tag))


def _answer_text(tag: str) -> str:
    return f"[{tag}] A made-up answer."


def _call(draw: random.Random, number: int) -> Call:
    # Every argument holds the call's number, so no two calls of a stretch
    # ask for the same change.
    tool = draw.choice(TOOLS)
    arguments: JsonObject = {
        "note": {"n": number},
        "put": {"name": f"file-{number}", "text": f"Made-up text {number}."},
        "book": {"slot": f"slot-{number}"},
        "launch": {"what": f"thing-{number}"},
        "post": {"to": f"friend-{number}", "text": f"Made-up post {number}."},
    }[tool]
    return Call(f"call-{number}", tool, arguments, draw.choice(ANSWERS))


def scheduled(stretch: Stretch) -> tuple[ScheduledJob, ...]:
    """Give the stretch's jobs as they are saved in the store, the check's last."""
    jobs = tuple(_scheduled(job, stretch.zone) for job in stretch.jobs)
    if stretch.check is None:
        return jobs
    check = check_job(ANYONE, CHECK_ID, stretch.zone)
    return (*jobs, replace(check, connector_tools=(READ_MAIL,)))


def _scheduled(job: StretchJob, zone: str) -> ScheduledJob:
    every = job.every_minutes
    start = AtTimes((job.daily_at or "",)) if every is None else Every(every)
    return ScheduledJob(
        id=job.job_id,
        name=job.job_id,
        zone=zone,
        starts=(start,),
        told=(ToldLine(job.brief),),
        channel="terminal" if job.kept_here else "telegram",
        catch_up_hours=job.catch_up_hours,
        wait_hours=WAIT_HOURS,
        kept_here=job.kept_here,
        check=job.check or CLAIMS,
    )
