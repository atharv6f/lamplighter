"""`lamplighter offers`: what your chats would have offered by themselves, to mark.

No chat offers anything by itself yet. This command reads your saved chats
back, finds what one would have offered after each reply, and asks whether
you'd have wanted it. So the idea is judged on your own chats before a chat
ever shows an offer.

It runs beside the service: it reads the store only, and writes only the
book of marks. The model that looks at a chat is always one on this Mac.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta, tzinfo
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import shown
from lamplighter.app.check_drafting import first_up
from lamplighter.app.check_hashes import file_bytes
from lamplighter.app.config import Config
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.model_set import ModelSet
from lamplighter.app.offer_marks import LookedAt, OfferBook, mark_lines
from lamplighter.core import (
    Around,
    Chosen,
    KnownJob,
    OfferKind,
    Reason,
    Replied,
    Replies,
    allowed,
    fold_reply,
    look_at,
    look_request,
    read_look,
    reasons_of,
    route_for,
)
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    Clock,
    ErrorEvent,
    EventLog,
    Failure,
    JobLimits,
    ModelRequest,
    read_jobs_file,
    utc_text,
)

# Two weeks of chats are marked at a time, and a week or two late loses none.
WINDOW = timedelta(days=28)
_BATCH = 1_000
_MOST_SHOWN_CHARS = 300
# The start of a brief says what a job does, and a look has to stay short.
_MOST_BRIEF_CHARS = 300
_QUESTION = "Would you have wanted that? [y/n/s to skip]"
# A failure of one request, which says nothing of the next.
_OF_ONE_LOOK = frozenset({"timeout", "too_large", "invalid_input"})
_ANSWERS: dict[str, bool | None] = {"y": True, "n": False, "s": None}


@dataclass(frozen=True, slots=True)
class OfferParts:
    """What the command is built from. A test gives its own.

    `model` sends one request to a model on this Mac, and gives its whole
    reply. `ask` reads your answer, one line, or "" once your input ends.
    """

    log: EventLog
    book: OfferBook
    around: Around
    zone: tzinfo
    clock: Clock
    model: Callable[[ModelRequest], Awaitable[Reply]]
    ask: Callable[[], str]
    out: TextIO
    errors: TextIO

    def refuse(self, failure: Failure) -> int:
        """Print why the command stops, and give its exit code."""
        print(failure.message, file=self.errors)
        return 1


@dataclass(frozen=True, slots=True)
class _Found:
    replied: Replied
    chosen: Chosen


async def mark_offers(parts: OfferParts) -> int:
    """Look at each reply not looked at yet, and ask you about each offer found.

    Every look comes first, since each takes some seconds, and your part
    comes after in one go. An offer is saved with your mark, so one you had
    not come to is found again next time.
    """
    since = utc_text(parts.clock.now() - WINDOW)
    replies = await replies_since(parts, since)
    if isinstance(replies, Failure):
        return parts.refuse(replies)
    rows = parts.book.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows)
    with_reason = _to_look_at(replies, rows)
    print(
        f"{len(replies)} replies in the last {WINDOW.days} days. The model on this Mac"
        f" looks at up to {len(with_reason)} of them, some seconds each.",
        file=parts.out,
    )
    found, stopped = await _look_at_each(parts, with_reason)
    failed = _ask_about_each(parts, found) or stopped
    if failed is not None:
        return parts.refuse(failed)
    rows = parts.book.rows()
    if isinstance(rows, Failure):
        return parts.refuse(rows)
    for line in mark_lines(rows) or ["Nothing would have been offered so far."]:
        print(line, file=parts.out)
    return 0


async def replies_since(parts: OfferParts, since: str) -> list[Replied] | Failure:
    """Give each reply to what you typed that ended at `since` or later."""
    replies = Replies(since, parts.zone, parts.around)
    after = 0
    while True:
        events = await parts.log.tail(after, _BATCH)
        if isinstance(events, Failure):
            return events
        if not events:
            return replies.found
        for event in events:
            replies.count(event)
        after = events[-1].pos


def _to_look_at(replies: Sequence[Replied], rows: Sequence[LookedAt]) -> list[Replied]:
    """Give the replies with a reason that no look has seen yet."""
    seen = {(row.session_id, row.run_id) for row in rows}
    offered = {(row.session_id, row.day) for row in rows if row.kind is not None}
    return [
        replied
        for replied in replies
        if (replied.session_id, replied.run_id) not in seen
        and (replied.session_id, replied.moment.day.isoformat()) not in offered
        and reasons_of(replied.moment)
    ]


async def _look_at_each(
    parts: OfferParts, replies: Sequence[Replied]
) -> tuple[list[_Found], Failure | None]:
    """Have the model look at each reply, and save each it chose nothing for.

    Gives the offers found, and what stopped the looks before the last.
    """
    found: dict[tuple[str, str], _Found] = {}
    unread = 0
    stopped: Failure | None = None
    for replied in replies:
        # A chat offers one thing a day at most, so its first offer counts.
        chat_day = (replied.session_id, replied.moment.day.isoformat())
        if chat_day in found:
            continue
        look = look_at(replied.moment, reasons_of(replied.moment))
        reply = await parts.model(look_request(look))
        stopped = _failure_of_the_model(reply)
        if stopped is not None:
            break
        print(".", end="", file=parts.out, flush=True)
        chosen = read_look(look, reply)
        if isinstance(chosen, Chosen):
            found[chat_day] = _Found(replied, chosen)
            continue
        unread += isinstance(chosen, Failure)
        stopped = parts.book.append(_row(parts, replied))
        if stopped is not None:
            break
    print(file=parts.out)
    if unread:
        print(
            f"{unread} looks gave no choice that could be read, and count as no offer.",
            file=parts.out,
        )
    return list(found.values()), stopped


def _failure_of_the_model(reply: Reply) -> Failure | None:
    """Give why no other look would work either, or None when one may.

    A look that took too long, or was too large, fails for its own chat
    alone. It would fail again next time, so it counts as one that chose
    nothing.
    """
    if not isinstance(reply.end, ErrorEvent):
        return None
    failure = reply.end.failure
    return None if failure.kind in _OF_ONE_LOOK else failure


def _ask_about_each(parts: OfferParts, found: Sequence[_Found]) -> Failure | None:
    """Show each offer and save your mark of it, until your input ends."""
    for number, one in enumerate(found, 1):
        print(f"\n{number} of {len(found)}", file=parts.out)
        for line in _offer_lines(one):
            print(shown(line), file=parts.out)
        answer = _answer(parts)
        if answer is None:
            return None
        kind, wanted = one.chosen.reason.kind, _ANSWERS[answer]
        saved = parts.book.append(_row(parts, one.replied, kind, wanted))
        if saved is not None:
            return saved
    return None


def _row(
    parts: OfferParts,
    replied: Replied,
    kind: OfferKind | None = None,
    wanted: bool | None = None,
) -> LookedAt:
    return LookedAt(
        at=utc_text(parts.clock.now()),
        session_id=replied.session_id,
        run_id=replied.run_id,
        day=replied.moment.day.isoformat(),
        kind=kind,
        wanted=wanted,
    )


def _offer_lines(found: _Found) -> list[str]:
    """Give what you typed, the offer, and the line of yours it rests on."""
    moment, line = found.replied.moment, found.chosen.line
    day = line.day or moment.day
    return [
        f"{_day(moment.day)}, you typed: {_cut(moment.said[-1])}",
        f"It would have offered: {offer_words(found.chosen.reason)}",
        f"Because you typed on {_day(day)}: {_cut(line.text)}",
    ]


def offer_words(reason: Reason) -> str:
    """Give an offer as you read it. The model's own words for it speak of "them"."""
    match reason.kind:
        case "watch":
            return f"Tell you when {reason.about} changes"
        case "remember":
            return "Remember this about you"
        case "skill":
            return "Save how you want this done as a skill"
        case _:
            return reason.text


def _day(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B}"


def _cut(text: str) -> str:
    one_line = " ".join(text.split())
    if len(one_line) <= _MOST_SHOWN_CHARS:
        return one_line
    return f"{one_line[:_MOST_SHOWN_CHARS]}..."


def _answer(parts: OfferParts) -> str | None:
    """Ask until you answer y, n or s. None when your input ends first."""
    while True:
        print(_QUESTION, file=parts.out)
        line = parts.ask()
        if not line:
            return None
        answer = line.strip().lower()
        if answer in _ANSWERS:
            return answer


def known_jobs(folder: Path, limits: JobLimits) -> tuple[KnownJob, ...] | Failure:
    """Give the jobs in force now, by name, each with the start of its brief."""
    data = file_bytes(folder / JOBS_FILE)
    if data is None:
        return ()
    if isinstance(data, OSError):
        return _refused(f"jobs.toml could not be read: {data.strerror}.")
    read = read_jobs_file(data, limits)
    if isinstance(read, Failure):
        return read
    return tuple(KnownJob(job.id, job.brief[:_MOST_BRIEF_CHARS]) for job in read.jobs)


async def model_on_this_mac(
    config: Config, models: ModelSet, service_runs: bool
) -> Callable[[ModelRequest], Awaitable[Reply]] | Failure:
    """Give the way to ask the first model on this Mac that answers.

    It is one a private chat may use, so nothing it is sent leaves this Mac.
    """
    profiles = {entry.name: entry.profile for entry in config.models}
    ladder = allowed(route_for(config.routes, True), profiles, True)
    name = await first_up(models, [name for _, name in ladder])
    if name is None:
        return _refused("No model on this Mac answers. Start one, then try again.")
    entry = next(entry for entry in config.models if entry.name == name)
    if service_runs and entry.yours is not None and entry.yours.kind == "lamplighter":
        # Lamplighter loads a model file in the process that asks, so this
        # would hold a second copy beside the service's.
        return _refused(
            "The model is in use by Lamplighter, and a second copy could fill this"
            " Mac's memory. Quit Lamplighter, then try again."
        )
    client = models.clients[name]

    async def ask(request: ModelRequest) -> Reply:
        return fold_reply([event async for event in client.stream(request)])

    return ask


def _refused(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source="offers")
