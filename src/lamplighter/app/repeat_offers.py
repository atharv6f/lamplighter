"""The chat's offer to keep going, made while the service runs.

After a reply to something you asked for on the same day of three weeks, a
model on this Mac is asked what next week's request would be. When it needs
nothing new from you, the chat shows one line that offers to do it every week.
The offer saves nothing else and runs nothing: your yes is a message like any
other, and the job it sets up has a question of its own.

No chat shows an offer before the silent try has worked: `lamplighter offers`
shows you what your chats would have offered, and counts how often you'd have
wanted it.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import tzinfo

from lamplighter.app.link.folding import OutsideLookup, built_fold
from lamplighter.app.offer_marks import OfferBook, silent_try_worked
from lamplighter.app.offers import AskModel, known_jobs
from lamplighter.core import (
    Around,
    KeepGoing,
    OffersMade,
    Replied,
    Replies,
    RightOfWay,
    WeeklyHabit,
    next_request,
    offered_payload,
    read_next,
    weekly_habit,
)
from lamplighter.core.event_types import READ_VERSION, REPEAT_OFFERED
from lamplighter.core.interruptible import CutShort, NotStarted, interruptible
from lamplighter.core.link import SessionFold
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    ActChange,
    ActStore,
    Clock,
    DeletedStore,
    EventLog,
    Failure,
    JobStore,
    LogUnchanged,
    NewEvent,
    SideLogEvents,
    ThingName,
    utc_text,
)

LOOK_EVERY_S = 5.0
_ASK_BOUND_S = 180.0
_CANCEL_BOUND_S = 5.0
_BATCH = 1_000
_NOTHING_AROUND = Around(jobs=(), facts=(), connected=())
_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RepeatParts:
    """What the offers are made from.

    `model` gives the way to ask a model on this Mac, or why none answers.
    `lock` is the act lock, since an offer writes the store as an act does,
    and `saved` is called after, to wake the parts that show it.
    """

    log: EventLog
    acts: ActStore
    jobs: JobStore
    deleted: DeletedStore
    outside: OutsideLookup
    book: OfferBook
    model: Callable[[], Awaitable[AskModel | Failure]]
    way: RightOfWay
    clock: Clock
    zone: Callable[[], tzinfo]
    lock: asyncio.Lock
    saved: Callable[[], None]


@dataclass(slots=True)
class _Followed:
    """What was gathered from the log so far, with days as in `zone`."""

    zone: tzinfo
    replies: Replies
    made: OffersMade = field(default_factory=OffersMade)
    after: int = 0


class RepeatOffers:
    """Follows the chats, and saves an offer beside one that keeps asking the same."""

    def __init__(self, parts: RepeatParts) -> None:
        """Follow the chats from these parts."""
        self._parts = parts
        self._followed: _Followed | None = None
        # The newest reply that may get an offer, until it was looked at.
        self._waiting: Replied | None = None
        # The chats looked at already, each with its day.
        self._looked: set[tuple[str, str]] = set()

    async def run(self) -> None:
        """Look again and again. A failure is told in the log once in a row."""
        told: Failure | None = None
        while True:
            await self._parts.clock.sleep(LOOK_EVERY_S)
            failed = await self.look()
            if failed is not None and told is None:
                _log.warning("No chat can offer to keep going: %s", failed.message)
            told = failed

    async def look(self) -> Failure | None:
        """Take up what the chats did since, and make the one offer that fits."""
        rows = self._parts.book.rows()
        if isinstance(rows, Failure):
            return rows
        if not silent_try_worked(rows):
            return None
        followed = await self._follow()
        if isinstance(followed, Failure):
            return followed
        waiting = self._waiting
        if waiting is None or self._parts.way.called.known():
            # A chat has the model now, or you paused all other work. A look
            # would stop at the model anyway, after reading the store for nothing.
            return None
        done = await self._look_at(waiting, followed.made)
        if done is False:
            return None
        # One that failed is let go too: the next week brings it back.
        self._looked.add(_chat_day(waiting))
        self._waiting = None
        return done if isinstance(done, Failure) else None

    async def _follow(self) -> _Followed | Failure:
        parts, zone = self._parts, self._parts.zone()
        if self._followed is None or self._followed.zone != zone:
            since = utc_text(parts.clock.now())
            self._followed = _Followed(zone, Replies(since, zone, _NOTHING_AROUND))
        followed = self._followed
        while True:
            events = await parts.log.tail(followed.after, _BATCH)
            if isinstance(events, Failure):
                return events
            if not events:
                break
            for event in events:
                followed.replies.count(event)
                followed.made.count(event)
            followed.after = events[-1].pos
        for replied in followed.replies.found:
            if _may_wait(replied) and _chat_day(replied) not in self._looked:
                self._waiting = replied
        followed.replies.found.clear()
        return followed

    async def _look_at(self, replied: Replied, made: OffersMade) -> bool | Failure:
        """Make the offer or find that none fits. False when it was cut short."""
        habit = await self._habit(replied)
        if not isinstance(habit, WeeklyHabit):
            return True if habit is None else habit
        asked = habit.requests[-1]
        if not made.allow(asked, self._parts.clock.now()):
            return True
        if not await self._still_newest(replied):
            return True
        going = await self._keeps_going(habit)
        if not isinstance(going, KeepGoing):
            return going
        return await self._offer(replied, habit, going)

    async def _habit(self, replied: Replied) -> WeeklyHabit | None | Failure:
        # As it is now: a job may do it by now, and what you typed in a chat
        # you deleted since is not used.
        jobs = await known_jobs(self._parts.jobs)
        if isinstance(jobs, Failure):
            return jobs
        gone: set[str] = set()
        for chat in {typed.chat for typed in replied.moment.past}:
            deleted = await self._parts.deleted.get(ThingName("chat", chat))
            if isinstance(deleted, Failure):
                return deleted
            if deleted is not None:
                gone.add(chat)
        past = tuple(t for t in replied.moment.past if t.chat not in gone)
        return weekly_habit(replace(replied.moment, jobs=jobs, past=past))

    async def _keeps_going(self, habit: WeeklyHabit) -> KeepGoing | bool | Failure:
        # True when it can't go on by itself, and False when it was cut short.
        parts = self._parts
        ask = await parts.model()
        if isinstance(ask, Failure):
            return ask

        async def answer() -> Reply:
            return await ask(next_request(habit.weekday, habit.requests))

        raced = await interruptible(
            answer(), parts.way.called, parts.clock, _ASK_BOUND_S, _CANCEL_BOUND_S
        )
        if isinstance(raced, NotStarted):
            return False
        if isinstance(raced, CutShort):
            # A model that takes too long would do so again.
            return raced.reason == "time"
        going = read_next(raced.value)
        return True if going is None else going

    async def _still_newest(self, replied: Replied) -> int | None | Failure:
        """Give the chat's newest seq while nothing came after the reply, else None."""
        head = await self._parts.log.head()
        if isinstance(head, Failure):
            return head
        fold = await built_fold(
            self._parts.log, self._parts.outside, replied.session_id, head + 1
        )
        if isinstance(fold, Failure):
            return fold
        if not _rests_after(fold, replied.run_id):
            return None
        events = await self._parts.log.read(replied.session_id, 0)
        if isinstance(events, Failure):
            return events
        return max(event.seq for event in events if event.pos <= head)

    async def _offer(
        self, replied: Replied, habit: WeeklyHabit, going: KeepGoing
    ) -> bool | Failure:
        parts, chat = self._parts, replied.session_id
        async with parts.lock:
            seq = await self._still_newest(replied)
            if not isinstance(seq, int):
                return True if seq is None else seq
            payload = offered_payload(chat, replied.run_id, habit, going.until)
            at = utc_text(parts.clock.now())
            event = NewEvent(REPEAT_OFFERED, READ_VERSION[REPEAT_OFFERED], payload, at)
            saved = await parts.acts.save(
                None,
                ActChange(
                    side_logs=(SideLogEvents(chat, (event,)),),
                    holds=(LogUnchanged(chat, seq),),
                ),
            )
        if isinstance(saved, Failure):
            # You typed in the chat meanwhile, so the offer comes too late.
            return True if saved.kind == "conflict" else saved
        parts.saved()
        return True


def _may_wait(replied: Replied) -> bool:
    # A chat about a job's result is about that job, which has a page of its own.
    moment = replied.moment
    return (
        moment.job is None
        and "repeat" not in moment.done
        and weekly_habit(moment) is not None
    )


def _chat_day(replied: Replied) -> tuple[str, str]:
    return replied.session_id, replied.moment.day.isoformat()


def _rests_after(fold: SessionFold, run_id: str) -> bool:
    """Say whether the chat ended this run well, and nothing in it waits for you."""
    session, run = fold.session, fold.run
    return (
        session is not None
        and session.session_kind == "chat"
        and session.offer is None
        and fold.choice is None
        and fold.question is None
        and run is not None
        and (run.id, run.state, run.reason) == (run_id, "ended", "done")
    )
