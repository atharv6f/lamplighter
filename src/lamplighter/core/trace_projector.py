"""Turns the log into stored spans, one batch of events per pass.

A pass reads the cursor, reads the events after it, has the sink forget each
deleted chat in them, builds the spans that became whole in them, puts what
each model was sent into its span, hands the spans to the sink chat by
chat, and moves the cursor only after the sink said they are stored. So the
cursor never passes a span the trace store does not hold or a deleted chat
that it still holds, and a kill or a failure anywhere costs at most one
batch sent twice, which the store drops.

A chat that began, was renamed, was moved or was brought back in the batch
is sent whole. The trace store cannot rename or move what it holds, so
the sink first takes out what it holds of the chat at any other place.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from lamplighter.core.chat_runs import runs_of_chat
from lamplighter.core.event_types import (
    SESSION_BROUGHT_BACK,
    SESSION_DELETED,
    SESSION_EMPTIED,
    SESSION_NAMED,
    SESSION_STARTED,
)
from lamplighter.core.run_spans import SPAN_LAYOUT, WholeSpan, spans_of_run
from lamplighter.core.session_roots import parent_of
from lamplighter.core.span_requests import with_requests
from lamplighter.core.trace_places import TracePlaces
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    SESSION_ATTRIBUTE,
    BlobStore,
    CursorMark,
    Event,
    EventLog,
    Failure,
    FolderStore,
    TraceCursor,
    TracePlace,
    TraceSink,
    trace_id_for,
)

# How many events one pass reads.
EVENTS_PER_PASS = 200
# How many spans one export holds. A chat sent whole may have thousands, and
# each model call's holds all that the model was sent.
SPANS_PER_EXPORT = 50

type _RunKey = tuple[str, str]


@dataclass(frozen=True, slots=True)
class PassDone:
    """What one pass did: events read, spans sent, and the cursor's position.

    The position is where the pass moved the cursor, or where it found it
    when there was nothing to do or the move did not go through.
    """

    events: int
    spans: int
    pos: int


class TraceProjector:
    """Sends the spans of the log to a sink, and remembers how far it got.

    It keeps the events of each run that has not ended, up to the mark it
    names, so a pass reads only new events. A run with no entry is read
    from the log, so an empty memory is always right.
    """

    def __init__(
        self,
        log: EventLog,
        blobs: BlobStore,
        folders: FolderStore,
        sink: TraceSink,
        cursor: TraceCursor,
        events_per_pass: int = EVENTS_PER_PASS,
    ) -> None:
        self._log = log
        self._blobs = blobs
        self._sink = sink
        self._cursor = cursor
        self._events_per_pass = events_per_pass
        self._places = TracePlaces(log, folders)
        self._runs: dict[_RunKey, tuple[Event, ...]] = {}
        self._right_at: CursorMark | None = None

    async def run_pass(self) -> PassDone | Failure:
        """Send the spans that became whole in the next batch, then move the cursor."""
        seen = await self._cursor.read()
        if isinstance(seen, Failure):
            return seen
        if seen != self._right_at:
            # Someone else moved or reset the cursor, or this is the first
            # pass: the lists may end at another position, so start empty.
            self._runs, self._right_at = {}, seen
        events = await self._log.tail(seen.pos, self._events_per_pass)
        if isinstance(events, Failure):
            return events
        if not events:
            return PassDone(events=0, spans=0, pos=seen.pos)
        last = events[-1].pos
        runs = await self._extended(events, seen.pos)
        if isinstance(runs, Failure):
            return runs
        failed = await self._forget_deleted(events)
        if failed is not None:
            return failed
        new = _whole_in(runs.values(), seen.pos, last)
        sent = await self._send(new, events)
        if isinstance(sent, Failure):
            return sent
        moved = await self._cursor.move(seen, last)
        if isinstance(moved, Failure):
            return moved
        if not moved:
            return PassDone(events=len(events), spans=sent, pos=seen.pos)
        self._remember(runs, CursorMark(pos=last, resets=seen.resets))
        return PassDone(events=len(events), spans=sent, pos=last)

    async def _forget_deleted(self, events: Sequence[Event]) -> Failure | None:
        """Take each chat deleted in the batch out of the trace store.

        A chat brought back since is in the log again. It keeps its spans,
        since another projector may have sent them again already.
        """
        gone = [
            str(event.payload["session"])
            for event in events
            if event.type in (SESSION_DELETED, SESSION_EMPTIED)
        ]
        for chat_id in dict.fromkeys(gone):
            self._places.chat_left(chat_id)
            left = await self._log.read(chat_id, 0)
            if isinstance(left, Failure):
                return left
            failed = None if left else await self._sink.forget(chat_id)
            if failed is not None:
                return failed
        return None

    async def _send(
        self, new: Sequence[WholeSpan], events: Sequence[Event]
    ) -> int | Failure:
        """Send the new spans, and all of each chat placed in `events`. Say how many."""
        placed = await self._placed_in(events)
        if isinstance(placed, Failure):
            return placed
        by_chat = await self._by_chat(new)
        if isinstance(by_chat, Failure):
            return by_chat
        sent = 0
        for chat_id in dict.fromkeys((*placed, *by_chat)):
            place = await self._places.place_of(chat_id)
            if isinstance(place, Failure):
                return place
            whole = by_chat.get(chat_id, [])
            if place is None:
                failed = await self._forget_helpers(whole)
                if failed is not None:
                    return failed
                continue
            if chat_id in placed:
                all_of_it = await self._cleared_for(place, events[-1].pos)
                if isinstance(all_of_it, Failure):
                    return all_of_it
                whole = all_of_it
            failed = await self._export(whole, place)
            if failed is not None:
                return failed
            sent += len(whole)
        return sent

    async def _forget_helpers(self, whole: Sequence[WholeSpan]) -> Failure | None:
        """Send nothing of a chat deleted since, and take out what is left of it.

        A chat deleted before its helpers went with it left their sessions in
        the log, and each was one of its own in the trace store then.
        """
        helpers = [str(made.span.attributes[SESSION_ATTRIBUTE]) for made in whole]
        for session_id in dict.fromkeys(helpers):
            failed = await self._sink.forget(session_id)
            if failed is not None:
                return failed
        return None

    async def _placed_in(self, events: Sequence[Event]) -> list[str] | Failure:
        """Give each chat that got its place in the batch, or got another one."""
        chats: list[str] = []
        for session_id in _sessions_placed(events):
            # A helper can be named too, and it is filed with its chat.
            chat_id = await self._places.chat_of(session_id)
            if isinstance(chat_id, Failure):
                return chat_id
            chats.append(chat_id)
        return list(dict.fromkeys(chats))

    async def _by_chat(
        self, whole: Sequence[WholeSpan]
    ) -> dict[str, list[WholeSpan]] | Failure:
        """Sort the spans by the chat they are part of, a helper's with its chat's."""
        by_chat: dict[str, list[WholeSpan]] = {}
        for made in whole:
            session_id = str(made.span.attributes[SESSION_ATTRIBUTE])
            chat_id = await self._places.chat_of(session_id)
            if isinstance(chat_id, Failure):
                return chat_id
            by_chat.setdefault(chat_id, []).append(made)
        return by_chat

    async def _cleared_for(
        self, place: TracePlace, last: int
    ) -> list[WholeSpan] | Failure:
        """Have the sink clear the chat's other places, and give its spans to `last`.

        The store drops a span it holds already.
        """
        runs = await runs_of_chat(self._log, place.chat_id)
        if isinstance(runs, Failure):
            return runs
        # Every trace of the chat is named, one with no whole span yet too:
        # after a reset of the cursor the store may hold more than that.
        traces = [
            trace_id_for(SPAN_LAYOUT, run[0].session_id, str(run[0].run_id))
            for run in runs
        ]
        if traces:
            failed = await self._sink.clear_other_places(traces, place)
            if failed is not None:
                return failed
        return _whole_in(runs, 0, last)

    async def _export(
        self, whole: Sequence[WholeSpan], place: TracePlace
    ) -> Failure | None:
        """Put each model call's request into its span, and export the spans."""
        for start in range(0, len(whole), SPANS_PER_EXPORT):
            batch = whole[start : start + SPANS_PER_EXPORT]
            spans = await with_requests(self._log, self._blobs, batch)
            if isinstance(spans, Failure):
                return spans
            failed = await self._sink.export(spans, place)
            if failed is not None:
                return failed
        return None

    async def _extended(
        self, events: Sequence[Event], after: int
    ) -> dict[_RunKey, list[Event]] | Failure:
        """Give each touched run's events up to the batch's end, as new lists."""
        runs: dict[_RunKey, list[Event]] = {}
        for event in events:
            if event.run_id is None:
                continue
            key = (event.session_id, event.run_id)
            if key not in runs:
                earlier = await self._earlier(key, event, after)
                if isinstance(earlier, Failure):
                    return earlier
                runs[key] = list(earlier)
            runs[key].append(event)
        return runs

    async def _earlier(
        self, key: _RunKey, event: Event, after: int
    ) -> tuple[Event, ...] | Failure:
        """Give the run's events up to `after`, from memory or from the log."""
        if key in self._runs:
            return self._runs[key]
        if event.type == RUN_STARTED:
            return ()
        read = await self._log.read(key[0], 0)
        if isinstance(read, Failure):
            return read
        earlier = tuple(e for e in read if e.run_id == key[1] and e.pos <= after)
        # The list is the run up to the mark the memory is right at, so it
        # may be kept now. A pass that fails later then never reads it again.
        self._runs[key] = earlier
        return earlier

    def _remember(self, runs: dict[_RunKey, list[Event]], at: CursorMark) -> None:
        # No await here, so a cancel never leaves the memory half replaced.
        kept = dict(self._runs)
        for key, run in runs.items():
            if any(event.type == RUN_END for event in run):
                kept.pop(key, None)
            else:
                kept[key] = tuple(run)
        self._runs, self._right_at = kept, at


def _sessions_placed(events: Sequence[Event]) -> list[str]:
    """Give each session that began, was named, was filed or was brought back."""
    sessions: list[str] = []
    for event in events:
        if event.type in (SESSION_NAMED, SESSION_BROUGHT_BACK):
            sessions.append(str(event.payload["session"]))
        elif event.type == SESSION_STARTED and parent_of(event.payload) is None:
            sessions.append(event.session_id)
    return list(dict.fromkeys(sessions))


def _whole_in(
    runs: Iterable[Sequence[Event]], after: int, last: int
) -> list[WholeSpan]:
    """Give the spans that became whole above `after` and at most at `last`."""
    whole = [
        made for run in runs for made in spans_of_run(run) if after < made.pos <= last
    ]
    return sorted(whole, key=lambda made: made.pos)
