"""The sessions that count make the same attention entries as every session would."""

import dataclasses
import random
from collections.abc import Sequence
from datetime import timedelta

import pytest

from lamplighter.core.link import (
    CountedSessions,
    SessionFold,
    attention_of,
    is_open,
    job_app_entries,
    run_entries,
)
from lamplighter.core.link.session_fold import AppWanted
from lamplighter.ports import ScheduledJob, Until, utc_text
from lamplighter.ports import owner_records as records
from tests.owner_link.samples import sample_record
from tests.schedule_kit import job as saved_job
from tests.test_run_attention import NOW, fold, job

UNTIL = "The venue is booked."
JOBS = tuple(
    dataclasses.replace(saved_job(name), until=Until(words=UNTIL))
    for name in ("digest", "venue")
)
DRAWN_CHANGES = 200
# A failed run goes after 30 days.
LATER = (timedelta(0), timedelta(days=20), timedelta(days=45))


def entries(
    folds: Sequence[SessionFold], jobs: Sequence[ScheduledJob], after: timedelta
) -> tuple[records.AttentionEntry, ...]:
    on = {each.id: each for each in jobs}
    lists = (run_entries(folds, NOW + after, jobs), job_app_entries(folds, on))
    return attention_of(lists)


class Drawn:
    """Draws folds of chats and of jobs' runs, no two runs from the same moment."""

    def __init__(self, seed: int) -> None:
        self.random = random.Random(seed)
        self.second = 0

    def at(self) -> str:
        self.second += 1
        # Runs come in any order, up to 40 days back.
        back = timedelta(days=self.random.randrange(40), seconds=self.second)
        return utc_text(NOW - back)

    def maybe[T](self, *given: T) -> T | None:
        return self.random.choice((None, *given))

    def run_fold(self, session_id: str) -> SessionFold:
        pick = self.random.choice
        named = self.maybe("digest", "venue", "gone")
        started = self.at()
        return fold(
            session_id,
            job=None if named is None else job(named, rehearsal=pick((0, 0, 1)) == 1),
            kind=pick(("chat", "coding", "helper")),
            reason=pick(("done", "done", "failed", "stopped")),
            outcome=self.maybe("pass", "fail", "unknown"),
            started_at=started,
            ended_at=self.maybe(started, started, started),
            seen=pick((False, False, True)),
            said=self.maybe("could_not_finish", "done"),
            must=self.maybe("Book the room."),
        )

    def fold(self, session_id: str) -> SessionFold:
        """Give a session at some point of its life."""
        made = self.run_fold(session_id)
        assert made.run is not None and made.session is not None
        run = dataclasses.replace(
            made.run,
            trigger=self.random.choice(("job", "message", "follow_up", "found")),
        )
        asked = self.maybe(self.at())
        choice = dataclasses.replace(
            sample_record(records.ChoiceItem),
            id=f"ask-{self.second}",
            session=session_id,
            run=run.id,
            at=asked or "",
            app=None,
        )
        app = AppWanted(
            self.random.choice(("slack", "gmail")), choice.question, run.id, self.at()
        )
        return dataclasses.replace(
            made,
            run=run,
            job_run=self.maybe(self.job_run(session_id)),
            own_run=self.maybe(self.run_fold(session_id).run),
            found_runs=self.found_runs(session_id),
            job_asked_at=asked,
            choice=None if asked is None else self.maybe(choice),
            wanted=self.random.choice(((), (), (app,))),
        )

    def found_runs(self, session_id: str) -> tuple[records.Run, ...]:
        """Give what a check told in the session and left you to do."""
        run = self.run_fold(session_id).run
        assert run is not None
        ended = run.ended_at or run.started_at
        told = dataclasses.replace(
            run, trigger="found", id=f"{run.id}-found-{self.second}", ended_at=ended
        )
        return self.random.choice(((), (), (told,)))

    def job_run(self, session_id: str) -> records.Run:
        """Give a job's ended run, which may say that the job is over."""
        run = self.run_fold(session_id).run
        assert run is not None
        ending = dataclasses.replace(
            sample_record(records.JobEnding), over=self.maybe(UNTIL), user_must=None
        )
        ended = run.ended_at or run.started_at
        return dataclasses.replace(
            run, trigger="job", id=f"{run.id}-job", ended_at=ended, job_ending=ending
        )


@pytest.mark.parametrize("seed", range(6))
def test_after_any_change_the_entries_are_those_of_every_session(seed: int) -> None:
    drawn = Drawn(seed)
    counted = CountedSessions()
    every: dict[str, SessionFold] = {}
    for _ in range(DRAWN_CHANGES):
        session_id = f"s{drawn.random.randrange(25):03d}"
        every.pop(session_id, None)
        if drawn.random.random() < 0.2:
            counted.drop(session_id)
        else:
            every[session_id] = drawn.fold(session_id)
            counted.put(every[session_id])
        jobs = drawn.random.choice((JOBS, JOBS[:1], ()))
        for after in LATER:
            expected = entries(tuple(every.values()), jobs, after)
            assert entries(counted.folds(), jobs, after) == expected
        at_work = {each.session_id for each in every.values() if is_open(each)}
        assert {e.session_id for e in counted.folds() if is_open(e)} == at_work


def test_what_says_nothing_is_left_out_however_many_there_are() -> None:
    counted = CountedSessions()
    for count in range(50):
        counted.put(fold(f"c{count:03d}"))
        started = utc_text(NOW - timedelta(days=count))
        counted.put(fold(f"j{count:03d}", job=job("digest"), started_at=started))
    # The job's newest run stays, which its others are held against.
    assert [each.session_id for each in counted.folds()] == ["j000"]


def test_an_open_question_counts_until_it_is_answered() -> None:
    counted = CountedSessions()
    asks = dataclasses.replace(fold("chat"), question=sample_record(records.Question))
    asks = dataclasses.replace(asks, run=fold("chat", ended_at=None).run)
    counted.put(asks)
    assert counted.folds() == (asks,)
    counted.put(fold("chat"))
    assert counted.folds() == ()
