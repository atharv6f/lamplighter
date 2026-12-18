"""Every session's fold, kept between reads of the list while its streams stay put."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.app.link.folding import OutsideLookup, built_fold
from lamplighter.core.link import SessionFold
from lamplighter.ports import EventLog, Failure, SessionInfo, side_log_id


@dataclass(frozen=True, slots=True)
class _Kept:
    # A stream's fold as of the last seq of the stream and of its side log.
    # None for a stream that is no session's own, such as a side log saved
    # before its session's first event.
    own_seq: int
    side_seq: int
    fold: SessionFold | None


class SessionShelf:
    """Each session's fold, folded again only once one of its two streams grows.

    The list shows every session, and folding each one from its first event
    at every read would grow with the whole store. A session's fold
    changes only with its own stream or its side log, and each stream's
    last seq only grows, so a fold kept at the same two seqs is the same
    fold. A session deleted from the store is let go at the next read.
    """

    def __init__(self) -> None:
        """Start with no fold kept."""
        self._kept: dict[str, _Kept] = {}

    async def folds(
        self, log: EventLog, outside: OutsideLookup, infos: Sequence[SessionInfo]
    ) -> tuple[SessionFold, ...] | Failure:
        """Give the fold of every session among `infos`, with what it holds now.

        `infos` is the log's summary of every stream. A side log is not a
        session, and is read as part of its session's fold.
        """
        last = {info.session_id: info.last_seq for info in infos}
        sides = {side_log_id(stream) for stream in last}
        kept: dict[str, _Kept] = {}
        for stream, own_seq in last.items():
            if stream in sides:
                continue
            side_seq = last.get(side_log_id(stream), 0)
            found = self._kept.get(stream)
            if found is None or (found.own_seq, found.side_seq) != (own_seq, side_seq):
                # Folded to its end: a session's newest events are in the list.
                fold = await built_fold(log, outside, stream, _PAST_EVERY_EVENT)
                if isinstance(fold, Failure):
                    return fold
                found = _Kept(own_seq, side_seq, _slim(fold))
            kept[stream] = found
        self._kept = kept
        return tuple(each.fold for each in kept.values() if each.fold is not None)


# A place no event of the log is at or after.
_PAST_EVERY_EVENT = 2**63


def _slim(fold: SessionFold) -> SessionFold | None:
    # Only what the list sends and the session's state needs is kept: its
    # record, its newest run and its open question. The events of a run
    # and the newest reply's calls could be large, and are left out.
    if fold.session is None:
        return None
    return replace(fold, run_events=(), reply=None, steps={}, changed={})
