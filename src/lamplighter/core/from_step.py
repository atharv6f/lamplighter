"""A re-run from a step: the rehearsal that carries a stored run on from one model call.

The rehearsal has a session of its own, which saves only what it does
itself. What the run had before that call stays where it is, in the
first run's session, and is never copied: a copy would be counted again
by everything that adds up a day's runs and spend. Instead the turn is
given the two as one log (`forked_events`). The first run's events
before the call come first, with the first run's own start turned into
the rehearsal's, and the rehearsal's own events follow. So the loop
carries the rehearsal on from that call as it would carry a run on after
a restart, from what is saved.

Every function here is pure.
"""

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from lamplighter.core.event_types import COMPACTION_REQUEST, MODEL_REQUEST
from lamplighter.core.job_runs import JOB_SENDER
from lamplighter.core.next_move import STOP_COMMAND
from lamplighter.core.schedule import KEY_TIME
from lamplighter.core.session_privacy import session_is_private
from lamplighter.ports import (
    RUN_STARTED,
    SHADOW_CHANNEL,
    USER_MESSAGE,
    Event,
    Inbound,
    NewEvent,
    event_id_for,
    rehearsal_session_id,
)

# Ends the key of a re-run from a step. A job's key ends with its instant
# and a rehearsal's with its own end, so none ends so.
FROM_STEP_KEY_END = "#from_step"
# Parts the key of a re-run after its instant. No instant holds it.
_PART = "~"
# The kinds of event that begin a model call, a summary's included, as
# `record.sent` counts the calls of a run.
_ASKED = (MODEL_REQUEST, COMPACTION_REQUEST)
# The first message of a re-run's session. The model never sees it: the
# turn sees the first run's past in its place.
FIRST_MESSAGE = "Run again in rehearsal from model call {step} of an earlier run."
# Ends the native id of the stop given to a re-run whose first run is gone.
_GONE_END = "#first_run_gone"


@dataclass(frozen=True, slots=True)
class FromStep:
    """The model call a re-run starts again from: its run, and its place from 1."""

    run_id: str
    step: int


def from_step_key(label: str, instant: datetime, start: FromStep) -> str:
    """Give the key of a re-run from a step, asked for at `instant`.

    `label` comes before the `@`, as a job's id does in a job's key, so the
    rehearsal's first message names it as the job it runs.
    """
    at = instant.strftime(KEY_TIME)
    return f"{label}@{at}{_PART}{start.run_id}{_PART}{start.step}{FROM_STEP_KEY_END}"


def is_from_step_key(key: str) -> bool:
    """Say whether the key is a re-run's from a step."""
    return key.endswith(FROM_STEP_KEY_END)


def started_from(key: str) -> FromStep:
    """Give the call a re-run's key starts again from.

    Raises ValueError for a key that is not a re-run's, as only this
    module makes one.
    """
    if not is_from_step_key(key):
        raise ValueError(f"{key} is not the key of a re-run from a step")
    _, run_id, step = key.removesuffix(FROM_STEP_KEY_END).rsplit(_PART, 2)
    return FromStep(run_id, int(step))


def from_step_inbound(key: str, at: str, private: bool) -> Inbound:
    """Give the inbox row that starts the re-run of `key`, saved at `at`.

    It goes to a session of its own, on the shadow channel as a rehearsal
    of a job does, so every change and outward action of its run is
    skipped. A second put after a kill is the same row, which the inbox
    keeps once.
    """
    return Inbound(
        channel=SHADOW_CHANNEL,
        native_id=key,
        conversation=rehearsal_session_id(key),
        sender=JOB_SENDER,
        kind="message",
        text=FIRST_MESSAGE.format(step=started_from(key).step),
        sent_at=at,
        received_at=at,
        private=private,
    )


def gone_stop(key: str, at: str) -> Inbound:
    """Give the stop that ends a re-run whose first run's session is gone.

    Its run can no longer be seen after that past, so it is stopped before
    its next model call, as your stop would. A second put is the same row.
    """
    return dataclasses.replace(
        from_step_inbound(key, at, False),
        native_id=key + _GONE_END,
        kind="command",
        text=STOP_COMMAND,
        command=STOP_COMMAND,
    )


def stays_on_this_mac(events: Sequence[Event], run_id: str) -> bool:
    """Say whether a run is asked again, or re-run, only on a model of this Mac.

    `events` is its session's log. As the run loop reads it: a private
    session, a run that was private, or one asked to use only the model on
    this Mac. Read strictly: a run whose start does not say it was not
    private is.
    """
    if session_is_private(events):
        return True
    for event in events:
        if event.type == RUN_STARTED and event.run_id == run_id:
            started = event.payload
            return started.get("private") is not False or bool(
                started.get("on_this_mac")
            )
    return True


def calls_of(events: Sequence[Event], run_id: str) -> tuple[Event, ...]:
    """Give the requests of the run's model calls, in the order they were asked."""
    return tuple(
        event for event in events if event.run_id == run_id and event.type in _ASKED
    )


def events_before(events: Sequence[Event], start: FromStep) -> tuple[Event, ...] | None:
    """Give the session's events before the call a re-run starts again from.

    `events` is the first run's session's log. None when the run has no
    such call, or when the log no longer holds the run's start, as when
    the session was deleted.
    """
    asked = calls_of(events, start.run_id)
    started = any(e.type == RUN_STARTED and e.run_id == start.run_id for e in events)
    if start.step < 1 or start.step > len(asked) or not started:
        return None
    request = asked[start.step - 1]
    return tuple(event for event in events if event.seq < request.seq)


@dataclass(frozen=True, slots=True)
class Fork:
    """How a re-run's own events and the first run's earlier ones are seen as one log.

    `before` is the first run's session's events before the call, `own`
    the re-run's session's events. The re-run's start is its own first
    events up to its first message, at `start_seq`: they are left out, and
    the first run's start stands in for them, given the re-run's id and
    what its start saved. Each later event of its own comes at
    `own_seq - start_seq + len(before)`.

    An id the log works out from an event's place is the session's id and
    the place, so each such id is worked out again for its place in the
    fork. A cause is saved as the id the event it names has where it is
    saved: an event of the first run's session by its id there, a later
    event of the re-run by its id in the re-run's own log. So a cause
    names the same event however the log is read.
    """

    session_id: str
    source_id: str
    before: tuple[Event, ...]
    start_seq: int

    def seen(self, own: Sequence[Event]) -> tuple[Event, ...]:
        """Give the re-run's log as its turn sees it, the call's past first.

        `own` is the re-run's own log, its start included.
        """
        started = next(event for event in own if event.type == RUN_STARTED)
        later = [event for event in own if event.seq > self.start_seq]
        causes = self._causes_seen(len(later))
        first_run = self._first_run_id()
        shown = [self._before_seen(e, started, first_run, causes) for e in self.before]
        shown.extend(self._own_seen(event, causes) for event in later)
        return tuple(shown)

    def to_own_seq(self, seq: int) -> int:
        """Give the place in the re-run's own log of the place `seq` in the fork."""
        return seq - len(self.before) + self.start_seq

    def to_fork_seq(self, own_seq: int) -> int:
        """Give the place in the fork of the place `own_seq` in the re-run's own log."""
        return own_seq - self.start_seq + len(self.before)

    def to_save(self, batch: Sequence[NewEvent], expected_seq: int) -> list[NewEvent]:
        """Give a batch saved after the place `expected_seq` as the own log keeps it."""
        causes = self._causes_saved(expected_seq + len(batch))
        return [
            dataclasses.replace(event, cause=_named(event.cause, causes))
            for event in batch
        ]

    def _first_run_id(self) -> str | None:
        # The run whose call the re-run starts from: the last to start
        # before it, as a session's runs do not overlap.
        starts = [event for event in self.before if event.type == RUN_STARTED]
        return starts[-1].run_id if starts else None

    def _before_seen(
        self,
        event: Event,
        started: Event,
        first_run: str | None,
        causes: Mapping[str, str],
    ) -> Event:
        own_run = event.run_id == first_run
        seen = dataclasses.replace(
            event,
            session_id=self.session_id,
            event_id=self._id_seen(event, event.seq),
            cause=_named(event.cause, causes),
            run_id=started.run_id if own_run else event.run_id,
        )
        if own_run and event.type == RUN_STARTED:
            # The rehearsal's start, at the place of the first run's.
            return dataclasses.replace(seen, payload=started.payload, at=started.at)
        return seen

    def _own_seen(self, event: Event, causes: Mapping[str, str]) -> Event:
        seq = self.to_fork_seq(event.seq)
        return dataclasses.replace(
            event,
            seq=seq,
            event_id=self._id_seen(event, seq),
            cause=_named(event.cause, causes),
        )

    def _id_seen(self, event: Event, seq: int) -> str:
        # An id given with the event, such as a message's, is kept as it is.
        if event.event_id != event_id_for(event.session_id, event.seq):
            return event.event_id
        return event_id_for(self.session_id, seq)

    def _causes_seen(self, own_later: int) -> Mapping[str, str]:
        # Each id as saved, to the same event's id in the fork.
        found = {
            event_id_for(self.source_id, event.seq): event_id_for(
                self.session_id, event.seq
            )
            for event in self.before
        }
        for own_seq in range(self.start_seq + 1, self.start_seq + own_later + 1):
            seq = self.to_fork_seq(own_seq)
            found[event_id_for(self.session_id, own_seq)] = event_id_for(
                self.session_id, seq
            )
        return found

    def _causes_saved(self, last_seq: int) -> Mapping[str, str]:
        # Each id in the fork, up to the place `last_seq`, to the id the
        # same event has where it is saved.
        found = {
            event_id_for(self.session_id, event.seq): event_id_for(
                self.source_id, event.seq
            )
            for event in self.before
        }
        for seq in range(len(self.before) + 1, last_seq + 1):
            found[event_id_for(self.session_id, seq)] = event_id_for(
                self.session_id, self.to_own_seq(seq)
            )
        return found


def _named(cause: str | None, causes: Mapping[str, str]) -> str | None:
    return None if cause is None else causes.get(cause, cause)


def own_start_seq(own: Sequence[Event]) -> int | None:
    """Give the place of the re-run's first message in its own log, None before it."""
    return next((event.seq for event in own if event.type == USER_MESSAGE), None)


def as_its_turn_saw(own: Sequence[Event], source: Sequence[Event]) -> tuple[Event, ...]:
    """Give a re-run's log as its turn saw it, from its own log and the first run's.

    `source` is the log of the session the re-run's key names a run of. A
    log that is no re-run's, a re-run not started, or one whose first run
    is gone is given as it is.
    """
    key = _key_of(own)
    start = own_start_seq(own)
    if key is None or start is None or not own:
        return tuple(own)
    before = events_before(source, started_from(key))
    if before is None or not source:
        return tuple(own)
    fork = Fork(own[0].session_id, source[0].session_id, before, start)
    return fork.seen(own)


def from_step_of(own: Sequence[Event]) -> FromStep | None:
    """Give the call a session's log re-runs from, or None for no re-run's."""
    key = _key_of(own)
    return None if key is None else started_from(key)


def _key_of(own: Sequence[Event]) -> str | None:
    # A re-run's first message names its key, as a rehearsal's does.
    first = next((event for event in own if event.type == USER_MESSAGE), None)
    key = None if first is None else first.payload.get("occurrence")
    return key if isinstance(key, str) and is_from_step_key(key) else None
