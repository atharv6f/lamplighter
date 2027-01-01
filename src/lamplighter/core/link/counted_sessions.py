"""The sessions the attention list has something to say of, kept as their folds change.

Nearly every session is an ended chat or an old run of a job, which the list has
nothing to say of. Keeping those that count aside lets one change cost the work for
its own session, or for its own job's, however many there are. Pure.
"""

from collections.abc import Sequence

from lamplighter.core.link.job_apps import runs_that_say_what_is_needed
from lamplighter.core.link.run_attention import may_need_you, runs_that_tell_the_rest
from lamplighter.core.link.session_fold import SessionFold


class CountedSessions:
    """Every session's fold that an entry of the attention list can depend on.

    What `folds` gives makes the same entries as every session's fold would, at
    any time and whatever jobs you have. So a fold is left out only for what it
    holds, never for how old it is or for what its job is now.
    """

    __slots__ = ("_counted_of_job", "_job_of", "_of_job", "_on_their_own")

    def __init__(self) -> None:
        """Start with no session."""
        self._on_their_own: dict[str, SessionFold] = {}
        self._of_job: dict[str, dict[str, SessionFold]] = {}
        self._job_of: dict[str, str] = {}
        # Which of a job's sessions count depends on its others. Worked out when
        # asked for, so that filling a job with many sessions does it once.
        self._counted_of_job: dict[str, Sequence[SessionFold]] = {}

    def put(self, fold: SessionFold) -> None:
        """Take a session's fold as it is now, in place of the one before."""
        self.drop(fold.session_id)
        session = fold.session
        if session is None:
            return
        if session.job is None:
            if _counts(fold):
                self._on_their_own[fold.session_id] = fold
            return
        job = session.job.job
        self._job_of[fold.session_id] = job
        self._of_job.setdefault(job, {})[fold.session_id] = fold
        self._counted_of_job.pop(job, None)

    def drop(self, session_id: str) -> None:
        """Let a session go that is deleted. One not held is left alone."""
        self._on_their_own.pop(session_id, None)
        job = self._job_of.pop(session_id, None)
        if job is None:
            return
        del self._of_job[job][session_id]
        self._counted_of_job.pop(job, None)
        if not self._of_job[job]:
            del self._of_job[job]

    def folds(self) -> tuple[SessionFold, ...]:
        """Give the fold of each session that counts."""
        for job in self._of_job.keys() - self._counted_of_job.keys():
            self._counted_of_job[job] = _counted(tuple(self._of_job[job].values()))
        of_jobs = (fold for each in self._counted_of_job.values() for fold in each)
        return (*self._on_their_own.values(), *of_jobs)


def _counts(fold: SessionFold) -> bool:
    return is_open(fold) or may_need_you(fold)


def is_open(fold: SessionFold) -> bool:
    """Say whether a session has a run or an undo that has not ended.

    Only such a session asks for a yes, or waits for a sign-in.
    """
    return fold.undo is not None or (fold.run is not None and fold.run.ended_at is None)


def _counted(folds: Sequence[SessionFold]) -> Sequence[SessionFold]:
    # One job's sessions. They stay in the order they came in.
    others = (*runs_that_tell_the_rest(folds), *runs_that_say_what_is_needed(folds))
    needed = {fold.session_id for fold in others}
    return [fold for fold in folds if fold.session_id in needed or _counts(fold)]
