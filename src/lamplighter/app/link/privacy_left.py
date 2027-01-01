"""The call `privacy.left`: what left this Mac in a period, newest first, by pages.

The account is read from the whole log and the outbox at each call, with
the heartbeat pings counted from the starts the log saved:
nothing keeps it apart from them, so it can never disagree with them. A
period is from its start up to, not including, its end, so two periods
side by side count nothing twice. The cursor is the key of the last entry
on the page before, so an entry saved later never moves a page still to
come.
"""

from collections import Counter
from collections.abc import Iterable, Mapping

from lamplighter.app.link.context import LinkContext, ReadHandler
from lamplighter.app.link.outward_left import Left, outward_left
from lamplighter.app.link.phone_left import phone_left
from lamplighter.app.link.pings_left import pings_left
from lamplighter.app.link.wire_privacy import PrivacyParts
from lamplighter.ports import Event, EventLog, Failure, is_time_text
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import (
    OutwardKind,
    OutwardSum,
    PrivacyLeftParams,
    PrivacyLeftReturns,
)

# How many events each read of the log takes.
_READ_BATCH = 1_000


async def privacy_left(
    context: LinkContext, params: PrivacyLeftParams
) -> PrivacyLeftReturns | Refusal | Failure:
    """Give a page of what left this Mac in the period, and the period's sums."""
    refused = _refused(params)
    if refused is not None:
        return refused
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    found = await left_up_to(context, params, at_pos)
    if isinstance(found, Failure):
        return found
    before = None if params.cursor is None else _key_of(params.cursor)
    limit = PAGE if params.limit is None else min(params.limit, PAGE)
    later = [left for left in found if before is None or left.key < before]
    page = later[:limit]
    more = len(later) > limit
    return PrivacyLeftReturns(
        entries=tuple(left.entry for left in page),
        sums=sums_of(found),
        next=" ".join(page[-1].key) if more else None,
        at_pos=at_pos,
    )


async def left_up_to(
    context: LinkContext, params: PrivacyLeftParams, at_pos: int
) -> list[Left] | Failure:
    """Give all that left this Mac in the period, newest first, as of `at_pos`."""
    events = await _log_up_to(context.log, at_pos)
    if isinstance(events, Failure):
        return events
    sent = await context.outbox.sent_between(params.from_, params.to)
    if isinstance(sent, Failure):
        return sent
    alive_now = context.own.get(PrivacyParts).alive_now()
    pings = pings_left(events, params.from_, params.to, alive_now)
    return _in_period((*outward_left(events), *phone_left(sent), *pings), params)


def sums_of(found: Iterable[Left]) -> tuple[OutwardSum, ...]:
    """Give how many went to each place, by how they left. The most first."""
    counts: Counter[tuple[OutwardKind, str, bool]] = Counter()
    for left in found:
        entry = left.entry
        # A heartbeat entry stands for each ping it counts.
        counts[entry.outward_kind, entry.to, entry.changes] += entry.count
    # Places with the same count go by their names, so a reread moves no row.
    most_first = sorted(counts.items(), key=lambda each: (-each[1], each[0]))
    return tuple(
        OutwardSum(outward_kind=kind, to=to, changes=changes, count=count)
        for (kind, to, changes), count in most_first
    )


def _refused(params: PrivacyLeftParams) -> Refusal | None:
    if not (is_time_text(params.from_) and is_time_text(params.to)):
        return refusal("bad_request", "from and to: must be saved times.")
    if params.from_ > params.to:
        return refusal("bad_request", "from: must not be after to.")
    if params.limit is not None and params.limit < 1:
        return refusal("bad_request", "limit: must be 1 or more.")
    if params.cursor is not None and _key_of(params.cursor) is None:
        return refusal("bad_request", "cursor: not one this service gave.")
    return None


def _key_of(cursor: str) -> tuple[str, str] | None:
    # A key this service gave: a saved time, a space, then what it was
    # read from. A saved time holds no space.
    at, _, read_from = cursor.partition(" ")
    if not is_time_text(at) or not read_from.startswith(("log:", "out:")):
        return None
    return at, read_from


async def _log_up_to(log: EventLog, at_pos: int) -> list[Event] | Failure:
    # Read in batches, and only up to the place the answer is read at, so
    # an event saved meanwhile waits for the next call.
    events: list[Event] = []
    after = 0
    while after < at_pos:
        batch = await log.tail(after, _READ_BATCH)
        if isinstance(batch, Failure):
            return batch
        if not batch:
            break
        events += (event for event in batch if event.pos <= at_pos)
        after = batch[-1].pos
    return events


def _in_period(lefts: Iterable[Left], params: PrivacyLeftParams) -> list[Left]:
    # Newest first. Saved times sort as text, so they are compared as text.
    kinds = None if params.kinds is None else frozenset(params.kinds)
    found = [
        left
        for left in lefts
        if params.from_ <= left.entry.at < params.to
        and (kinds is None or left.entry.outward_kind in kinds)
    ]
    return sorted(found, key=lambda left: left.key, reverse=True)


READS: Mapping[str, ReadHandler] = {"privacy.left": privacy_left}
