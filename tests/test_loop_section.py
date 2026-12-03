"""The report command's Loop section, read from the loop's ledgers, jobs and log."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.loop_report import LoopReportParts, loop_section
from lamplighter.app.loop_settings import LoopSettings
from lamplighter.core import RolloutRule
from lamplighter.ports import (
    EventLog,
    Failure,
    JobLedger,
    RolloutLedger,
    RolloutRow,
)
from tests.rollout_kit import (
    FIRST,
    LATER,
    SECOND,
    THIRD,
    candidate,
    gate_passed,
    override,
)
from tests.test_loop_commands import EXPORTED_EVENTS, Loop
from tests.test_loop_limits import held_start, planned
from tests.test_rollout_ticker import GONE, the_rule
from tests.test_share_stage import (
    PASS_LIVE,
    PASS_MINE,
    in_share,
    settled,
    share_rule,
)

SETTINGS = LoopSettings(month_dollars=40, held_out_uses_per_month=4)
SHOWN = SECOND[:8]


@pytest.fixture
def loop(tmp_path: Path) -> Loop:
    """The loop commands' kit: a made-up checkout and three failed dev trials."""
    return Loop(tmp_path)


def parts(
    loop: Loop,
    rollout: RolloutLedger | None = None,
    jobs: JobLedger | None = None,
    log: EventLog | None = None,
    settings: LoopSettings | str = SETTINGS,
    rule: RolloutRule | Failure | None = None,
) -> LoopReportParts:
    bench = loop.bench.parts()
    return LoopReportParts(
        rollout=loop.rollout if rollout is None else rollout,
        bench_ledger=bench.ledger,
        bench_jobs=bench.jobs,
        root=bench.root,
        settings=settings,
        rule=the_rule() if rule is None else rule,
        jobs=InMemoryJobLedger() if jobs is None else jobs,
        log=InMemoryEventLog({}, 100_000) if log is None else log,
    )


def section(made: LoopReportParts, day: str) -> list[str]:
    return asyncio.run(loop_section(made, day))


def appended(ledger: InMemoryRolloutLedger, *rows: RolloutRow) -> None:
    for row in rows:
        assert asyncio.run(ledger.append(row)) is None


class GoneRollout(InMemoryRolloutLedger):
    """A rollout ledger that cannot be read."""

    async def rows(self) -> tuple[RolloutRow, ...] | Failure:
        return GONE


def test_the_section_is_the_loop_as_it_stood_at_the_day_s_end(loop: Loop) -> None:
    # The gate is passed two days later, and a held-out use starts then.
    later = dataclasses.replace(gate_passed(SECOND, FIRST), at=LATER)
    appended(loop.rollout, override(FIRST, None), candidate(SECOND, FIRST), later)
    plan = dataclasses.replace(
        planned("made-up-one", "task-1"), at="2026-12-01T08:00:00.000Z"
    )
    use = held_start("made-up-one", "2026-12-01T09:00:00.000Z")
    for row in (plan, use):
        assert asyncio.run(loop.bench.ledger.append(row)) is None
    before = section(parts(loop), "2026-11-29")
    assert before[2] == "  Candidate: none."
    assert before[3].startswith("  Held-out uses: 0 in all, 0 this month")
    after = section(parts(loop), "2026-12-01")
    assert after[2] == f"  Candidate: {SHOWN}, past the gate, since 2026-12-01."
    assert after[3].startswith("  Held-out uses: 1 in all, 1 this month")


def test_the_untagged_cases_are_those_loop_failures_lists(loop: Loop) -> None:
    assert section(parts(loop), "2026-12-01")[-1] == "  Failure cases not tagged: 3."
    assert loop.tag(1, "read-before-write") == 0
    assert section(parts(loop), "2026-12-01")[-1] == "  Failure cases not tagged: 2."


def test_a_candidate_in_share_counts_the_jobs_settled_by_the_day_s_end(
    loop: Loop,
) -> None:
    rule = share_rule()
    rollout = in_share(rule)
    # Two of each side on the kit's day, then one more of the candidate's.
    on_the_day = ["2026-11-29T19:00:00.000Z"] * 4
    runs = (PASS_MINE, PASS_LIVE, PASS_MINE, PASS_LIVE, PASS_MINE)
    settled(rollout, *runs, ats=[*on_the_day, "2026-11-30T01:00:00.000Z"])
    made = parts(
        loop, rollout=rollout.ledger, jobs=rollout.jobs, log=rollout.logs, rule=rule
    )
    assert section(made, "2026-11-29")[2] == (
        f"  Candidate: {SHOWN}, share, 2 of 2 checked jobs, 2 passed."
        " Active side 2 of 2."
    )
    assert section(made, "2026-11-30")[2].startswith(
        f"  Candidate: {SHOWN}, share, 3 of 2 checked jobs, 3 passed."
    )


def test_what_cannot_be_read_is_said_in_the_section(loop: Loop) -> None:
    not_read = "Made-up settings file: the [loop] table cannot be read."
    assert section(parts(loop, settings=not_read), "2026-11-29") == [
        "Loop:",
        f"  It could not be read: {not_read}",
    ]
    assert section(parts(loop, rule=GONE), "2026-11-29")[1] == (
        "  It could not be read: Gone."
    )
    gone = parts(loop, rollout=GoneRollout())
    assert section(gone, "2026-11-29")[1] == "  It could not be read: Gone."


def test_cases_that_cannot_be_read_are_said_on_their_line_alone(loop: Loop) -> None:
    appended(loop.rollout, override(FIRST, None))
    loop.write_trial(1, [])
    (loop.folder(1) / EXPORTED_EVENTS).write_text("Made-up words, not an event.\n")
    lines = section(parts(loop), "2026-12-01")
    # The rest of the section is still read.
    assert lines[1].startswith(f"  In use: config {FIRST[:8]}, since 2026-11-29")
    assert lines[-1].startswith("  Failure cases not tagged: could not be read: ")


def test_rows_added_after_one_past_the_day_s_end_are_not_read(loop: Loop) -> None:
    # A command stamped its override just past midnight and added it first.
    # The gate's row, stamped just before midnight, came after it, so the
    # ledger's rules checked it against that override.
    past = dataclasses.replace(override(SECOND, FIRST), at="2026-11-30T00:00:00.001Z")
    just_before = "2026-11-29T23:59:59.999Z"
    gate = [
        dataclasses.replace(candidate(THIRD, SECOND), at=just_before),
        dataclasses.replace(gate_passed(THIRD, SECOND), at=just_before),
    ]
    appended(loop.rollout, override(FIRST, None), past, *gate)
    lines = section(parts(loop), "2026-11-29")
    assert lines[1].startswith(f"  In use: config {FIRST[:8]},")
    assert lines[2] == "  Candidate: none."
