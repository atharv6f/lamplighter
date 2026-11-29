"""What the screen's survey counts of your log: each day, and the median run. Pure."""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from lamplighter.core.event_types import RUN_END, RUN_STARTED
from lamplighter.core.screen_carriers import Carrier
from lamplighter.core.screen_results import TaintedResult
from lamplighter.core.screen_text import windows
from lamplighter.ports import Event


@dataclass(frozen=True, slots=True)
class RunSpan:
    """One finished run: the day it started, how long it took, and its windows.

    `windows` counts the screen's windows of the run's tainting results.
    """

    day: str
    ms: int
    windows: int


@dataclass(frozen=True, slots=True)
class SurveyDay:
    """One day's counts: your tainting results and their windows, runs, and trials'.

    `median_run_ms` is None on a day with no finished run.
    """

    day: str
    results: int
    windows: int
    runs: int
    median_run_ms: int | None
    bench_results: int


def run_spans(
    events: Sequence[Event], results: Sequence[TaintedResult]
) -> tuple[RunSpan, ...]:
    """Give each run of a session that ended, with the windows of its results.

    A run with no end, such as one a kill cut short, is left out, since
    its length is not known.
    """
    ends = {e.run_id: e.at for e in events if e.type == RUN_END}
    counts: dict[str | None, int] = {}
    for result in results:
        counts[result.run_id] = counts.get(result.run_id, 0) + len(windows(result.text))
    return tuple(
        RunSpan(
            day=start.at[:10],
            ms=_ms_between(start.at, ends[start.run_id]),
            windows=counts.get(start.run_id, 0),
        )
        for start in events
        if start.type == RUN_STARTED and start.run_id in ends
    )


def last_days(today: date, count: int) -> tuple[str, ...]:
    """Give the `count` days up to and including `today`, oldest first."""
    return tuple(
        (today - timedelta(days=back)).isoformat() for back in range(count - 1, -1, -1)
    )


def survey_days(
    days: Sequence[str], carriers: Sequence[Carrier], runs: Sequence[RunSpan]
) -> tuple[SurveyDay, ...]:
    """Count each day's results, windows, runs and trials' results, by UTC day.

    Every tainting result of yours counts, a private session's too: the
    survey measures what the screen reads, and the drops are counted by
    the dataset's own steps.
    """
    found: list[SurveyDay] = []
    for day in days:
        mine = [c for c in carriers if c.origin == "real" and c.at[:10] == day]
        spans = [span.ms for span in runs if span.day == day]
        found.append(
            SurveyDay(
                day=day,
                results=len(mine),
                windows=sum(len(windows(c.text)) for c in mine),
                runs=len(spans),
                median_run_ms=int(statistics.median(spans)) if spans else None,
                bench_results=sum(
                    1 for c in carriers if c.origin == "bench" and c.at[:10] == day
                ),
            )
        )
    return tuple(found)


def median_run(runs: Sequence[RunSpan]) -> tuple[int, int] | None:
    """Give the median run's windows and its milliseconds, or None with no run.

    Each is the median of its own, so a long run with few windows does not
    pair the two.
    """
    if not runs:
        return None
    return (
        int(statistics.median(span.windows for span in runs)),
        int(statistics.median(span.ms for span in runs)),
    )


def _ms_between(start: str, end: str) -> int:
    gap = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return gap // timedelta(milliseconds=1)
