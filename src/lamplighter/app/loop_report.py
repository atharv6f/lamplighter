"""The report command's Loop section, read from the loop's ledgers, jobs and log."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import takewhile
from pathlib import Path

from lamplighter.app.config_change import current_text
from lamplighter.app.loop_parts import read_cases
from lamplighter.app.loop_settings import LoopSettings
from lamplighter.app.share_stage import settled_share_runs
from lamplighter.core import (
    LoopFacts,
    LoopLimits,
    RolloutRule,
    ShareRun,
    loop_lines,
)
from lamplighter.ports import (
    BenchJobs,
    ConfigStore,
    EventLog,
    ExperimentLedger,
    Failure,
    JobLedger,
    LedgerRow,
    OverrideRow,
    RolloutLedger,
    RolloutRow,
    candidate_row,
    rollout_state,
)


@dataclass(frozen=True)
class LoopReportParts:
    """What the Loop section is read from.

    `settings` is the settings file's `[loop]` table, and `rule` the
    rollout's rule, or why each could not be read. `bench_jobs` holds the
    bench's trials, whose failures are the cases, and `root` is the
    checkout, whose task set says which tasks are held out. `configs` holds
    the stored configs, whose skills say which unmeasured ones are in use.
    """

    rollout: RolloutLedger
    bench_ledger: ExperimentLedger
    bench_jobs: BenchJobs
    root: Path
    settings: LoopSettings | str
    rule: RolloutRule | Failure
    jobs: JobLedger
    log: EventLog
    configs: ConfigStore


async def loop_section(parts: LoopReportParts, day: str) -> list[str]:
    """Give the Loop section of `day`, as the loop stood at the day's end.

    What cannot be read is said in the section, so the rest of the report
    is still shown and the failure is not hidden.
    """
    facts = await _facts(parts, day)
    return loop_not_read(facts) if isinstance(facts, str) else loop_lines(facts)


def loop_not_read(why: str) -> list[str]:
    """Give the Loop section of a report whose loop could not be read, and why."""
    return ["Loop:", f"  It could not be read: {why}"]


async def _facts(parts: LoopReportParts, day: str) -> LoopFacts | str:
    if isinstance(parts.settings, str):
        return parts.settings
    if isinstance(parts.rule, Failure):
        return parts.rule.message
    # Each ledger's rules checked a row against those added before it. Two
    # writers can add rows a moment out of time order, so the section reads
    # the rows added before the first one stamped at or after the day's
    # end, never a list the rules did not check. The saved time form sorts
    # as text.
    end = f"{date.fromisoformat(day) + timedelta(days=1)}T00:00:00.000Z"
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows.message
    rows = list(takewhile(lambda row: row.at < end, rows))
    ledger = await parts.bench_ledger.rows()
    if isinstance(ledger, Failure):
        return ledger.message
    ledger = list(takewhile(lambda row: row.at < end, ledger))
    untagged = await _untagged(parts, ledger, rows)
    unmeasured = await _unmeasured(parts.configs, rows)
    settled = await _settled(parts, rows, end)
    if isinstance(settled, Failure):
        return settled.message
    return LoopFacts(
        rows=rows,
        ledger=ledger,
        settled=settled,
        untagged=untagged,
        unmeasured=unmeasured,
        month=day[:7],
        rule=parts.rule,
        limits=LoopLimits(
            month_dollars=parts.settings.month_dollars,
            held_out_uses_per_month=parts.settings.held_out_uses_per_month,
        ),
    )


async def _untagged(
    parts: LoopReportParts, ledger: Sequence[LedgerRow], rows: Sequence[RolloutRow]
) -> int | str:
    # The cases `loop failures --untagged` lists. Why they cannot be read is
    # said on their line alone, since the rest of the section needs none.
    read = await read_cases(parts.root, parts.bench_jobs, ledger, rows)
    if isinstance(read, str):
        return read
    cases, _ = read
    return sum(found.case.failure_type is None for found in cases)


async def _unmeasured(
    configs: ConfigStore, rows: Sequence[RolloutRow]
) -> list[str] | str:
    # The skills an unmeasured override put in use that the config in use
    # still has as it put them. A later change to one, or a revert to a
    # config with other text of it, takes it off. Why they cannot be read
    # is said on their line alone, as the cases' is.
    active = rollout_state(rows).active
    unmeasured = [
        row for row in rows if isinstance(row, OverrideRow) and row.body.unmeasured
    ]
    if active is None or not unmeasured:
        return []
    in_use = await configs.get(active)
    if isinstance(in_use, Failure):
        return in_use.message
    names: set[str] = set()
    for row in unmeasured:
        made = candidate_row(rows, row.body.config)
        if made is None or not made.body.unmeasured:
            # The ledger's rules let such a row in, though `loop promote`
            # makes one only of a stored candidate that is an unmeasured
            # skill, whose row names the skill.
            return (
                f"the override of {row.body.config[:8]} names no unmeasured"
                " skill's candidate"
            )
        promoted = await configs.get(row.body.config)
        if isinstance(promoted, Failure):
            return promoted.message
        name = made.body.target
        if current_text(promoted, "skill", name) == current_text(in_use, "skill", name):
            names.add(name)
    return sorted(names)


async def _settled(
    parts: LoopReportParts, rows: Sequence[RolloutRow], end: str
) -> list[ShareRun] | Failure:
    # Read only for a candidate in share before its report, the one time
    # the section counts its checked jobs.
    rollout = rollout_state(rows).rollout
    if rollout is None or rollout.stage != "share" or rollout.share_report is not None:
        return []
    return await settled_share_runs(parts.jobs, parts.log, rollout, end)
