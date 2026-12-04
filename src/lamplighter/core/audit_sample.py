"""Which runs the weekly audit shows you: a fixed sample of runs that passed. Pure."""

import hashlib
from collections.abc import Sequence, Set
from dataclasses import dataclass, field

from lamplighter.core.event_types import CHECK_VERDICT, MODEL_RESPONSE, REPLY_READY
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    CheckVerdict,
    Event,
    from_stored,
    verdict_problems,
)

SAMPLE_SIZE = 10


@dataclass(frozen=True, slots=True)
class PassedRun:
    """A run that ended with a check that passed it, and what the audit shows of it.

    `first_message` is None for a run that no message of yours started.
    `reply` is the text as it was delivered, with its footer. `reply_seqs`
    are the seqs of the run's model replies, which name its changes in the
    effect ledger. `end_pos` is the place in the log of its `run_end`,
    which no other event ever takes, even after the session is deleted.
    """

    session_id: str
    run_id: str
    ended_at: str
    end_pos: int
    first_message: str | None
    reply: str
    verdict: CheckVerdict
    reply_seqs: tuple[int, ...]


@dataclass
class _OpenRun:
    first_message: str | None = None
    reply: str = ""
    verdict: CheckVerdict | None = None
    reply_seqs: list[int] = field(default_factory=list[int])


class PassedRuns:
    """The runs that passed and ended at `since` or later, gathered from the log.

    Events are given one at a time, in the log's order, so the whole log
    is never held: a run's texts are kept only until its `run_end`.
    """

    def __init__(self, since: str) -> None:
        """Gather the runs whose `run_end` is at `since`, a saved time, or later."""
        self._since = since
        self._open: dict[tuple[str, str], _OpenRun] = {}
        self.runs: list[PassedRun] = []

    def count(self, event: Event) -> None:
        """Take one event of the log into the run it belongs to.

        Raises ValueError for a saved verdict that breaks the rules of a
        verdict, which only a bug or a broken store can make.
        """
        if event.run_id is None:
            return
        key = (event.session_id, event.run_id)
        run = self._open.setdefault(key, _OpenRun())
        if event.type == USER_MESSAGE and run.first_message is None:
            run.first_message = _text(event)
        elif event.type == MODEL_RESPONSE:
            run.reply_seqs.append(event.seq)
        elif event.type == REPLY_READY:
            run.reply = _text(event)
        elif event.type == CHECK_VERDICT:
            run.verdict = _verdict(event)
        elif event.type == RUN_END:
            del self._open[key]
            self._end(event, run)

    def _end(self, end: Event, run: _OpenRun) -> None:
        verdict = run.verdict
        if verdict is None or verdict.outcome != "pass" or end.at < self._since:
            return
        assert end.run_id is not None
        self.runs.append(
            PassedRun(
                session_id=end.session_id,
                run_id=end.run_id,
                ended_at=end.at,
                end_pos=end.pos,
                first_message=run.first_message,
                reply=run.reply,
                verdict=verdict,
                reply_seqs=tuple(run.reply_seqs),
            )
        )


def audit_sample(
    runs: Sequence[PassedRun], labelled: Set[tuple[str, str]], week: str
) -> list[PassedRun]:
    """Give the first 10 runs not yet labelled, in the order of the week's hashes.

    A run is known by its session and run id together. The order is that
    of the SHA-256 of `<week>:<run id>`, so the same week gives the same
    sample however often you look, and no run is chosen by when it ran.
    """
    left = [run for run in runs if (run.session_id, run.run_id) not in labelled]
    left.sort(key=lambda run: hashlib.sha256(f"{week}:{run.run_id}".encode()).digest())
    return left[:SAMPLE_SIZE]


def _text(event: Event) -> str:
    text = event.payload.get("text")
    if not isinstance(text, str):
        raise ValueError(f"a {event.type} has no text")
    return text


def _verdict(event: Event) -> CheckVerdict:
    verdict = from_stored(CheckVerdict, event.payload)
    if verdict_problems(verdict):
        raise ValueError("a saved verdict breaks the rules of a verdict")
    return verdict
