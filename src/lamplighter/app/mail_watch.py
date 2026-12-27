"""Looks for new email in the accounts whose mail starts a job.

It runs beside the ticks, so a slow network holds none of them up. What it
finds stays in memory until a tick starts the run and moves the job's mark in
one write. A kill before that loses nothing: the mark has not moved, so the next
look finds the same mail.
"""

from collections.abc import Awaitable, Callable, Mapping, Set
from dataclasses import dataclass, field
from datetime import timedelta

from lamplighter.app.chat import Connectors
from lamplighter.app.link.tell import Telling, Told
from lamplighter.app.saved_jobs import set_up_jobs
from lamplighter.core import MailLook, MailPlace, mail_starts, named_account
from lamplighter.core.job_state import job_state
from lamplighter.ports import (
    SIGN_IN_NEEDED,
    Clock,
    Failure,
    JobLedger,
    JobStore,
    MailMark,
    NewMail,
    OnEmail,
    ScheduledJob,
    utc_text,
)

# How often an account is asked. A run costs money, so mail that comes close
# together starts one.
LOOK_S = 300.0
# How soon it is asked again after trouble, which may be over in a moment.
RETRY_S = 60.0
# How often the watch wakes to see whether a look is due.
_WAKE_S = 15.0
# How long trouble that may pass by itself lasts before you are told. A Mac is
# often offline, and its own model may be starting.
_PASSES = {
    "unavailable": timedelta(days=1).total_seconds(),
    "throttled": timedelta(days=1).total_seconds(),
    # The cap says so itself, and it is over at midnight.
    "daily_cap": timedelta(days=1).total_seconds(),
    "local_model_down": timedelta(minutes=10).total_seconds(),
}
_ON_YOUR_MAC = "The reason is on your Mac."
_NOT_GMAIL = (
    "Its account {account} is not Google's own Gmail, so it can't be asked for new"
    " email."
)


@dataclass(frozen=True)
class MailWatchParts:
    """What the watch reads, asks and tells with.

    `connectors()` gives your connectors as they are now. `why_not_now(job)`
    says why a run of the job could not start now, as a reason and its words:
    its mail then waits, unread. `paused()` says whether you have all work
    paused.
    """

    saved: JobStore
    ledger: JobLedger
    clock: Clock
    connectors: Callable[[], Connectors]
    why_not_now: Callable[[ScheduledJob], Awaitable[tuple[str, str] | None | Failure]]
    paused: Callable[[], bool]
    teller: Telling


@dataclass
class _Watched:
    # One start by new email: when to look next, and the trouble there is.
    start: OnEmail
    next_at: float = 0.0
    found: MailLook | None = None
    trouble: str | None = None
    trouble_from: float = 0.0
    # The account to sign in to again, and when that was found.
    signed_out: tuple[str, str] | None = None


@dataclass
class MailWatch:
    """What each job's new email is, looked for every few minutes.

    Callers can rely on this:

    - A look starts from the job's saved mark, and only while the job is on
      and could run. Otherwise its mail waits, however long.
    - What was found stays until its mark has moved, so a job with an open run
      gets its new mail after it.
    - Why no look can be made is told to you once for each stretch.
    """

    parts: MailWatchParts
    _watched: dict[MailPlace, _Watched] = field(
        default_factory=dict[MailPlace, _Watched]
    )

    async def ready(
        self, could_start: Set[str]
    ) -> Mapping[MailPlace, MailLook] | Failure:
        """Give what the newest look at each start found, for a tick to use up.

        Mail can wait for hours behind an open run. So whether a run of a job among
        `could_start` would start is asked again before its mail is given, and
        the mail is let go when it would not: a later look finds it again.
        """
        jobs = await set_up_jobs(self.parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        for job in jobs:
            if job.id not in could_start or not self._has_mail(job):
                continue
            problem = await self.parts.why_not_now(job)
            if isinstance(problem, Failure):
                return problem
            if problem is not None:
                self._let_go(job)
        return self.found()

    def _has_mail(self, job: ScheduledJob) -> bool:
        return any(
            place[0] == job.id and look.found.ids
            for place, look in self.found().items()
        )

    def _let_go(self, job: ScheduledJob) -> None:
        # The next look asks again why the job can't run, and tells you.
        for place, each in self._watched.items():
            if place[0] == job.id:
                each.found, each.next_at = None, 0.0

    def found(self) -> Mapping[MailPlace, MailLook]:
        """Give what the newest look at each start found."""
        return {
            place: each.found
            for place, each in self._watched.items()
            if each.found is not None
        }

    def awaited_accounts(self) -> frozenset[tuple[str, str]]:
        """Give each account whose sign-in ended, and when that was found."""
        return frozenset(
            each.signed_out
            for each in self._watched.values()
            if each.signed_out is not None
        )

    async def run(self) -> Failure:
        """Look whenever one is due, until a store fails."""
        while True:
            failed = await self.look()
            if failed is not None:
                return failed
            await self.parts.clock.sleep(_WAKE_S)

    async def look(self) -> Failure | None:
        """Look at each account that is due, one after the other."""
        if self.parts.paused():
            return None
        jobs = await set_up_jobs(self.parts.saved)
        if isinstance(jobs, Failure):
            return jobs
        marks = await self.parts.ledger.mail_marks()
        if isinstance(marks, Failure):
            return marks
        now = self.parts.clock.now()
        on = {job.id: job for job in jobs if job_state(job, now) == "on"}
        self._keep_to(mail_starts(tuple(on.values())))
        for place, each in sorted(self._watched.items()):
            mark = marks.get(place)
            # The next tick gives a new start its mark.
            if mark is None or not self._is_due(each, mark):
                continue
            failed = await self._look_at(on[place[0]], each, mark)
            if failed is not None:
                return failed
        return None

    def _keep_to(self, starts: Mapping[MailPlace, OnEmail]) -> None:
        # A start that you changed is looked at afresh.
        kept = {p: w for p, w in self._watched.items() if starts.get(p) == w.start}
        self._watched = {p: kept.get(p) or _Watched(s) for p, s in starts.items()}

    def _is_due(self, each: _Watched, mark: MailMark) -> bool:
        waits = each.found is not None and each.found.before == mark
        if waits and each.found is not None and each.found.found.ids:
            # It waits for the job's open run. The next look is after it.
            return False
        return self.parts.clock.monotonic() >= each.next_at

    async def _look_at(
        self, job: ScheduledJob, each: _Watched, mark: MailMark
    ) -> Failure | None:
        problem = await self.parts.why_not_now(job)
        if isinstance(problem, Failure):
            return problem
        if problem is not None:
            reason, why = problem
            wrong, _, account = reason.partition(":")
            if wrong == SIGN_IN_NEEDED:
                self._signed_out(each, account)
                return None
            return await self._troubled(job, each, mark, reason, f"{_sentence(why)}.")
        found = await self._asked(each.start, mark)
        if isinstance(found, Failure):
            if found.kind == "needs_user":
                self._signed_out(each, each.start.account)
                return None
            return await self._troubled(job, each, mark, found.kind, found.message)
        each.next_at = self.parts.clock.monotonic() + LOOK_S
        each.found = MailLook(mark, each.start.senders, found)
        each.trouble = each.signed_out = None
        return None

    async def _asked(self, start: OnEmail, mark: MailMark) -> NewMail | Failure:
        connectors = self.parts.connectors()
        if connectors.mailbox is None or start.account not in connectors.mail_accounts:
            message = _NOT_GMAIL.format(
                account=named_account(connectors.sets, start.account)
            )
            return Failure("denied", "none", message, "MailWatch")
        return await connectors.mailbox.since(start.account, mark, start.senders)

    def _signed_out(self, each: _Watched, account: str) -> None:
        # The notice of an ended sign-in tells you, once for all that waits.
        clock = self.parts.clock
        each.next_at = clock.monotonic() + RETRY_S
        each.signed_out = (account, utc_text(clock.now()))
        each.trouble = None

    async def _troubled(
        self, job: ScheduledJob, each: _Watched, mark: MailMark, reason: str, why: str
    ) -> Failure | None:
        at = self.parts.clock.monotonic()
        each.next_at = at + RETRY_S
        each.signed_out = None
        if each.trouble != reason:
            each.trouble, each.trouble_from = reason, at
        if at - each.trouble_from < _PASSES.get(reason, 0.0):
            return None
        # The words may name the job's own check or account, and what is private
        # stays on this Mac.
        on_phone = _cannot_look(job, _ON_YOUR_MAC) if job.private else None
        return await self.parts.teller.tell(
            Told(
                "connector",
                _cannot_look(job, why),
                on_phone=on_phone,
                needs_you=True,
                about={"job": job.id, "connector": each.start.account},
                # The mark moves at each look that works, so it names this
                # stretch, after a restart too.
                episode=f"{reason} since {mark.at}",
            )
        )


def _cannot_look(job: ScheduledJob, why: str) -> str:
    # The notice may be copied to your phone, and a private job's id stays here.
    who = "A private job" if job.private else f"Job {job.id}"
    return (
        f"{who} can't start on new email now. {why} The email that comes meanwhile"
        " waits, and the job gets it after that."
    )


def _sentence(why: str) -> str:
    return why[:1].upper() + why[1:]
