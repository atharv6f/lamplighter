"""`machinery.get`: how the machinery ran over the last days, and what runs it now.

The counts come from one read of the whole log, as the day's report
reads it, over the days asked for. The sizes are the store's own, as
`lamplighter store sizes` gives them, and the programs are those
launchd runs, as `lamplighter service status` asks.
"""

import asyncio
from datetime import date, timedelta

from lamplighter.adapters.sqlite import store_sizes
from lamplighter.app.launch_agents import agents_now
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.wire_developer import DeveloperParts, MachineryParts
from lamplighter.core import DayReport
from lamplighter.ports import EventLog, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# The days counted when none are asked for, and the most that may be.
DEFAULT_DAYS = 7
MOST_DAYS = 366
BAD_DAYS = f"days: must be from 1 to {MOST_DAYS}."

# The events read at a time.
_BATCH = 1_000


async def machinery_get(
    context: LinkContext, params: records.MachineryGetParams
) -> records.MachineryGetReturns | Refusal | Failure:
    """Give the machinery's counts over the days to today, its sizes and its programs.

    The days end today in UTC, by the service's clock. A store whose
    sizes cannot be read gives its failure, as any store's does.
    """
    days = DEFAULT_DAYS if params.days is None else params.days
    if not 1 <= days <= MOST_DAYS:
        return refusal("bad_request", BAD_DAYS)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    today = context.clock.now().date()
    first = (today - timedelta(days=days - 1)).isoformat()
    report = await _counted(context.log, first, today, head)
    if isinstance(report, Failure):
        return report
    parts = context.own.get(DeveloperParts).machinery
    sizes = () if parts is None else _sizes(parts)
    if isinstance(sizes, Failure):
        return sizes
    now, at_first = _first_words(report, parts)
    launchd = None if parts is None else parts.agents
    return records.MachineryGetReturns(
        cache_ppm=report.cache_ppm(),
        models=tuple(
            records.ModelDay(
                model=totals.model,
                calls=totals.calls,
                seconds=totals.ms / 1_000,
                tokens_in=totals.tokens_in,
                tokens_cached=totals.tokens_cached,
                tokens_out=totals.tokens_out,
                cost=totals.cost,
            )
            for totals in report.model_totals()
        ),
        repeats=report.repeats(),
        cuts=report.cuts(),
        first_word_seconds=now,
        first_word_seconds_at_first=at_first,
        sizes=sizes,
        agents=() if launchd is None else await asyncio.to_thread(agents_now, launchd),
        at_pos=head,
    )


async def _counted(
    log: EventLog, first: str, today: date, head: int
) -> DayReport | Failure:
    report = DayReport(first, None, today.isoformat())
    after = 0
    while after < head:
        events = await log.tail(after, _BATCH)
        if isinstance(events, Failure):
            return events
        if not events:
            break
        for event in events:
            if event.pos <= head:
                report.count(event)
        after = events[-1].pos
    return report


def _first_words(
    report: DayReport, parts: MachineryParts | None
) -> tuple[float | None, float | None]:
    if parts is None or parts.local_model is None:
        return None, None
    return report.first_text_seconds(parts.local_model)


def _sizes(parts: MachineryParts) -> tuple[records.StoreSize, ...] | Failure:
    # It reads the whole events table on the loop, which takes seconds on a
    # large store and holds the chats that long. The page is opened by hand
    # and rarely; the store's connection is not one a thread may share.
    report = store_sizes(parts.connection, parts.folder / "state.db")
    if isinstance(report, Failure):
        return report
    totals = parts.blobs.totals()
    if isinstance(totals, Failure):
        return totals
    return (
        records.StoreSize(name="file", bytes=report.file_bytes),
        records.StoreSize(name="write-ahead log", bytes=report.log_bytes),
        *(
            records.StoreSize(name=table.table, bytes=table.json_bytes, rows=table.rows)
            for table in report.tables
        ),
        records.StoreSize(name="blobs", bytes=totals.total_bytes, rows=totals.count),
    )
