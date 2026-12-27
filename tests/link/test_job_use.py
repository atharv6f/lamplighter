"""What a job's runs used over the link: the most, the middle, the looks and skips."""

import asyncio
import dataclasses
from typing import Any

from lamplighter.app.link.job_use import job_use
from lamplighter.core.event_types import (
    MODEL_GAVE_WAY,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    TOOL_RESULT,
)
from lamplighter.core.link import RunUse, use_sums
from lamplighter.ports import (
    JOBS_CHANNEL,
    NOTHING_NEW,
    RUN_END,
    WAKE_CHECKED,
    Event,
    OccurrenceRow,
    TextPart,
    Usage,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import JobUseParams, JobUseReturns
from lamplighter.ports.owner_records import RunUse as WireUse
from tests.link.feeds import save_made
from tests.link.jobs_bench import NOTES, PAGE_WATCH, JobsBench, claimed
from tests.link.made_events import Log
from tests.run_history import reply_payload


@dataclasses.dataclass(frozen=True)
class Step:
    """One model call of a made-up run: how long it took and what it cost."""

    ms: int
    cost: int | None


class Bench(JobsBench):
    """The jobs bench, with runs whose steps take time and money."""

    def use(self, **params: Any) -> JobUseReturns:
        found = asyncio.run(job_use(self.context(), JobUseParams(**params)))
        assert isinstance(found, JobUseReturns), found
        return found

    def refused(self, **params: Any) -> Refusal:
        found = asyncio.run(job_use(self.context(), JobUseParams(**params)))
        assert isinstance(found, Refusal), found
        return found

    def session(self, row: OccurrenceRow) -> Log:
        assert row.session_id is not None
        made = self.made.get(row.session_id)
        if made is None:
            made = self.made[row.session_id] = Log(session=row.session_id)
            asyncio.run(save_made(self.log, made.started(channel=JOBS_CHANNEL)))
        return made

    def spent(
        self,
        row: OccurrenceRow,
        *steps: Step,
        trigger: str = "job",
        ends: bool = True,
        helper_cost: int | None = None,
        dropped: int = 0,
    ) -> None:
        """Save a run of the row's session that takes these steps.

        With `helper_cost`, its last reply starts a helper that costs it. Its
        first `dropped` calls were dropped for a chat, which costs nothing.
        """
        made = self.session(row)
        self.started += 1
        run_id = f"{row.job_id}-run-{self.started}"
        events = [made.run(run_id, trigger=trigger)]
        asked: JsonObject = {"deadline_ms": 1_000, "model_name": "made-up-model"}
        for _ in range(dropped):
            events.append(made.in_run(MODEL_REQUEST, asked, run_id=run_id))
            events.append(made.in_run(MODEL_GAVE_WAY, {}, run_id=run_id))
        for step in steps:
            events.append(made.in_run(MODEL_REQUEST, asked, run_id=run_id))
            events.append(_reply(made, run_id, step))
        if helper_cost is not None:
            events.append(_helper_report(made, run_id, helper_cost))
        if ends:
            payload: JsonObject = {"reason": "done", "detail": "", "second_look": []}
            events.append(made.in_run(RUN_END, payload, run_id=run_id))
        asyncio.run(save_made(self.log, *events))

    def looked(self, row: OccurrenceRow) -> None:
        """Save a first look of the row's job, as the wake step writes it."""
        made = self.session(row)
        payload: JsonObject = {
            "row_event": f"look-{made.pos}",
            "result": "new",
            "evidence": [],
        }
        asyncio.run(save_made(self.log, made.own(WAKE_CHECKED, payload)))


def _reply(made: Log, run_id: str, step: Step) -> Event:
    usage = Usage(input_uncached=10, cache_read=0, cache_write=0, output=5)
    payload = reply_payload((TextPart(text="Made-up."),), "end", usage, step.cost, None)
    event = made.in_run(MODEL_RESPONSE, payload, run_id=run_id)
    return dataclasses.replace(event, duration_ms=step.ms)


def _helper_report(made: Log, run_id: str, cost: int) -> Event:
    report: JsonObject = {"child": "made-up", "tokens": 10, "micro_dollars": cost}
    result: JsonObject = {"call_id": "call-1", "text": "A report.", "is_error": False}
    return made.in_run(TOOL_RESULT, {**result, "sub_run": report}, run_id=run_id)


def test_the_most_and_the_middle_are_taken_field_by_field() -> None:
    bench = Bench()
    rows = [claimed(NOTES, f"2026-12-01 {hour:02d}:00") for hour in (8, 9, 10)]
    bench.write(*rows)
    bench.spent(rows[0], Step(4_000, 100))
    bench.spent(rows[1], Step(1_500, 900), Step(1_500, 900), Step(999, 900))
    bench.spent(rows[2], Step(9_999, 300), Step(1, 300))
    found = bench.use(job="notes")
    assert found.counted == 3
    # Steps 1, 3, 2; seconds 4, 3, 10 (rounded down, as the limit reads
    # them); cost 100, 2,700, 600.
    assert found.most == WireUse(steps=3, seconds=10, cost=2_700)
    assert found.typical == WireUse(steps=2, seconds=4, cost=600)
    assert found.unpriced == 0


def test_a_call_dropped_for_a_chat_is_no_step_of_the_run() -> None:
    bench = Bench()
    row = claimed(NOTES, "2026-12-01 08:00")
    bench.write(row)
    bench.spent(row, Step(1_000, 10), dropped=2)
    assert bench.use(job="notes").most.steps == 1


def test_what_a_run_s_helpers_cost_is_part_of_its_cost() -> None:
    bench = Bench()
    row = claimed(NOTES, "2026-12-01 08:00")
    bench.write(row)
    bench.spent(row, Step(1_000, 100), helper_cost=400)
    assert bench.use(job="notes").most.cost == 500


def test_only_the_newest_runs_asked_for_are_added_up() -> None:
    bench = Bench()
    old, new = claimed(NOTES, "2026-12-01 08:00"), claimed(NOTES, "2026-12-01 09:00")
    bench.write(old, new)
    bench.spent(old, *[Step(1_000, 10)] * 9)
    bench.spent(new, Step(1_000, 10), trigger="job")
    # A repair is the job's run too, and is newer than its first try.
    bench.spent(new, Step(1_000, 10), Step(1_000, 10), trigger="repair")
    found = bench.use(job="notes", runs=2)
    assert found.counted == 2
    assert found.most.steps == 2
    # One row's session can hold more runs than asked for: the newest win.
    one = bench.use(job="notes", runs=1)
    assert (one.counted, one.most.steps) == (1, 2)


def test_a_run_with_no_price_is_counted_but_in_no_cost() -> None:
    bench = Bench()
    rows = [claimed(NOTES, f"2026-12-01 {hour:02d}:00") for hour in (8, 9)]
    bench.write(*rows)
    bench.spent(rows[0], Step(1_000, None), Step(1_000, 50))
    bench.spent(rows[1], Step(1_000, 70))
    found = bench.use(job="notes")
    assert (found.counted, found.unpriced) == (2, 1)
    assert found.most == WireUse(steps=2, seconds=2, cost=70)
    assert found.typical.cost == 70


def test_runs_not_of_the_job_and_runs_still_going_are_left_out() -> None:
    bench = Bench()
    mine, theirs = (
        claimed(NOTES, "2026-12-01 08:00"),
        claimed(PAGE_WATCH, "2026-12-01 08:30"),
    )
    bench.write(mine, theirs)
    bench.spent(mine, Step(1_000, 10))
    # Your reply in the job's session is a run, and not the job's.
    bench.spent(mine, *[Step(1_000, 10)] * 5, trigger="message")
    bench.spent(theirs, *[Step(1_000, 10)] * 7)
    going = claimed(NOTES, "2026-12-01 09:00")
    bench.write(going)
    bench.spent(going, *[Step(1_000, 10)] * 3, ends=False)
    found = bench.use(job="notes")
    assert found.counted == 1
    assert found.most == WireUse(steps=1, seconds=1, cost=10)


def test_looks_and_skips_for_nothing_new_are_counted_over_the_same_rows() -> None:
    bench = Bench()
    quiet = claimed(NOTES, "2026-12-01 08:00")
    ran = claimed(NOTES, "2026-12-01 09:00")
    bench.write(quiet, ran)
    bench.looked(quiet)
    assert (
        asyncio.run(
            bench.ledger.move(
                quiet.key, "skipped", NOTHING_NEW, "2026-12-01T08:00:01.000Z"
            )
        )
        is None
    )
    bench.looked(ran)
    bench.spent(ran, Step(1_000, 10))
    found = bench.use(job="notes")
    assert (found.counted, found.first_looks, found.nothing_new) == (1, 2, 1)
    # Asked for one run, the walk stops at the row that holds it.
    assert bench.use(job="notes", runs=1).nothing_new == 0


def test_the_walk_goes_past_one_page_of_rows() -> None:
    bench = Bench()
    run_row = claimed(NOTES, "2026-11-01 08:00")
    # More rows than one page, each newer than the only run and never run.
    unrun = [
        claimed(NOTES, f"2026-12-{day:02d} {hour:02d}:00")
        for day in range(1, 10)
        for hour in range(24)
    ]
    bench.write(run_row, *unrun)
    bench.spent(run_row, Step(1_000, 10))
    assert bench.use(job="notes").counted == 1


def test_a_job_with_no_runs_gives_zeros() -> None:
    found = Bench().use(job="notes")
    zero = WireUse(steps=0, seconds=0, cost=0)
    assert (found.counted, found.most, found.typical) == (0, zero, zero)
    assert (found.unpriced, found.first_looks, found.nothing_new) == (0, 0, 0)


def test_a_count_out_of_range_is_refused() -> None:
    bench = Bench()
    assert bench.refused(job="notes", runs=0).reason == "bad_request"
    assert bench.refused(job="notes", runs=201).reason == "bad_request"


def test_the_middle_of_an_even_count_is_the_lower_one() -> None:
    used = [RunUse(steps, 0, None) for steps in (8, 2, 4, 6)]
    sums = use_sums(used)
    assert sums.typical.steps == 4
    assert (sums.most.cost, sums.typical.cost, sums.unpriced) == (0, 0, 4)
