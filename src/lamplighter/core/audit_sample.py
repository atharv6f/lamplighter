"""Which runs the weekly audit shows you: a fixed sample of runs that passed. Pure."""

import hashlib
from collections.abc import Sequence, Set
from dataclasses import dataclass, field

from lamplighter.core.event_types import CHECK_VERDICT, MODEL_RESPONSE, REPLY_READY
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    AuditBody,
    CheckVerdict,
    Event,
    from_stored,
    verdict_problems,
)

SAMPLE_SIZE = 10


@dataclass(frozen=True, slots=True)
class AuditedRun:
    """A run that ended, with its check's verdict, and what the audit shows of it.

    `first_message` is None for a run that no message of yours started,
    and `first_outside` says it holds text you did not type. `reply` is
    the text as it was delivered, with its footer. `reply_seqs`
    are the seqs of the run's model replies, which name its changes in the
    effect ledger. `end_pos` is the place in the log of its `run_end`,
    which no other event ever takes, even after the session is deleted.
    `second_look` holds the reasons its end saved for a second look.
    """

    session_id: str
    run_id: str
    ended_at: str
    end_pos: int
    first_message: str | None
    reply: str
    verdict: CheckVerdict
    reply_seqs: tuple[int, ...]
    first_outside: bool = False
    second_look: tuple[str, ...] = ()


@dataclass
class _OpenRun:
    first_message: str | None = None
    first_outside: bool = False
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
        self.runs: list[AuditedRun] = []

    def count(self, event: Event) -> None:
        """Take one event of the log into the run it belongs to.

        Raises ValueError for a saved verdict that breaks the rules of a
        verdict, which only a bug or a broken store can make.
        """
        if event.run_id is None:
            return
        key = (event.session_id, event.run_id)
        run = self._open.setdefault(key, _OpenRun())
        if event.type == RUN_END:
            del self._open[key]
            self._end(event, run)
        else:
            _take(run, event)

    def _end(self, end: Event, run: _OpenRun) -> None:
        ended = _ended(end, run)
        if ended is None or ended.verdict.outcome != "pass" or end.at < self._since:
            return
        self.runs.append(ended)


def ended_run(events: Sequence[Event], run_id: str) -> AuditedRun | None:
    """Give the run of a session's events, whatever its verdict, once it ended.

    None for a run the events do not hold, or one not ended yet. Raises
    ValueError for a saved verdict that breaks the rules of a verdict.
    """
    run = _OpenRun()
    for event in events:
        if event.run_id != run_id:
            continue
        if event.type == RUN_END:
            return _ended(event, run)
        _take(run, event)
    return None


def _ended(end: Event, run: _OpenRun) -> AuditedRun | None:
    # Every run that ends has a verdict: its end batch saves one when the
    # run has none, so a run without one is no run the audit can show.
    if run.verdict is None or end.run_id is None:
        return None
    return AuditedRun(
        session_id=end.session_id,
        run_id=end.run_id,
        ended_at=end.at,
        end_pos=end.pos,
        first_message=run.first_message,
        reply=run.reply,
        verdict=run.verdict,
        reply_seqs=tuple(run.reply_seqs),
        first_outside=run.first_outside,
        second_look=_reasons(end),
    )


def audit_sample(
    runs: Sequence[AuditedRun], labelled: Set[tuple[str, str]], week: str
) -> list[AuditedRun]:
    """Give the first 10 runs not yet labelled, in the order of the week's hashes.

    A run is known by its session and run id together. The order is that
    of the SHA-256 of `<week>:<run id>`, so the same week gives the same
    sample however often you look, and no run is chosen by when it ran.
    """
    left = [run for run in runs if (run.session_id, run.run_id) not in labelled]
    left.sort(key=lambda run: sample_key(week, run.run_id))
    return left[:SAMPLE_SIZE]


def sample_key(week: str, run_id: str) -> bytes:
    """Give where a run comes in the week's order: the SHA-256 of `<week>:<run id>`."""
    return hashlib.sha256(f"{week}:{run_id}".encode()).digest()


def week_left(
    runs: Sequence[AuditedRun], labels: Sequence[AuditBody], week: str
) -> list[AuditedRun]:
    """Give the runs of the week's sample still to label.

    The week's sample is 10 runs: the ones already labelled from it, and
    then as many more from `audit_sample` as are left. However often you
    look, and from the app or the terminal, a week never holds more than
    10, so the sample stays the same size for every week's rate.
    """
    labelled = {(label.session_id, label.run_id) for label in labels}
    taken = sum(label.sampled and label.week == week for label in labels)
    return audit_sample(runs, labelled, week)[: max(0, SAMPLE_SIZE - taken)]


def _take(run: _OpenRun, event: Event) -> None:
    # One event of an open run, into what the audit shows of it.
    if event.type == USER_MESSAGE and run.first_message is None:
        run.first_message = _text(event)
        run.first_outside = event.payload.get("outside") is True
    elif event.type == MODEL_RESPONSE:
        run.reply_seqs.append(event.seq)
    elif event.type == REPLY_READY:
        run.reply = _text(event)
    elif event.type == CHECK_VERDICT:
        run.verdict = _verdict(event)


def _reasons(end: Event) -> tuple[str, ...]:
    # The reasons a run's end saved, in their order. An entry this code
    # cannot read is left out, as the session fold leaves it out.
    saved = end.payload.get("second_look")
    entries = saved if isinstance(saved, list) else []
    return tuple(
        reason
        for entry in entries
        if isinstance(entry, dict)
        for reason in (entry.get("reason"),)
        if isinstance(reason, str)
    )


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
