"""The report command's Loop section, read from the loop's ledgers, jobs and log."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryEventLog,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.config_record import refused_config
from lamplighter.app.loop_report import LoopReportParts, loop_section
from lamplighter.app.loop_settings import LoopSettings
from lamplighter.core import RolloutRule
from lamplighter.ports import (
    CandidateRow,
    ConfigStore,
    EventLog,
    Failure,
    JobLedger,
    JsonObject,
    OverrideRow,
    Proposer,
    RolloutLedger,
    RolloutRow,
)
from tests.config_kit import SKILL, made_up_record, with_skill
from tests.rollout_kit import (
    FIRST,
    LATER,
    SECOND,
    THIRD,
    candidate,
    gate_passed,
    override,
    reverted,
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
    configs: ConfigStore | None = None,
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
        configs=loop.configs if configs is None else configs,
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
    assert before[2] == (
        f"  Moves today: 10:00 {FIRST[:8]} made active by config use (UTC)."
    )
    assert before[3] == "  Candidate: none."
    assert before[4].startswith("  Held-out uses: 0 in all, 0 this month")
    after = section(parts(loop), "2026-12-01")
    assert after[2] == f"  Moves today: 10:00 {SHOWN} passed the gate (UTC)."
    assert after[3] == f"  Candidate: {SHOWN}, past the gate, since 2026-12-01."
    assert after[4].startswith("  Held-out uses: 1 in all, 1 this month")


def test_the_untagged_cases_are_those_loop_failures_lists(loop: Loop) -> None:
    untagged = "  Failure cases not tagged: {}. Unmeasured skills in use: none."
    assert section(parts(loop), "2026-12-01")[-1] == untagged.format(3)
    assert loop.tag(1, "read-before-write") == 0
    assert section(parts(loop), "2026-12-01")[-1] == untagged.format(2)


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
    assert section(made, "2026-11-29")[3] == (
        f"  Candidate: {SHOWN}, share, 2 of 2 checked jobs, 2 passed."
        " Active side 2 of 2."
    )
    assert section(made, "2026-11-30")[3].startswith(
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
    assert lines[3] == "  Candidate: none."


def stored(loop: Loop, record: JsonObject) -> str:
    found = asyncio.run(loop.configs.put(record))
    assert isinstance(found, str), found
    return found


def agent_skill(config: str, parent: str, target: str) -> CandidateRow:
    row = candidate(config, parent, target=target)
    agent = Proposer("agent", None, 0, 0, 0)
    body = dataclasses.replace(
        row.body, proposer=agent, failure_type=None, unmeasured=True, cases=()
    )
    return dataclasses.replace(row, body=body)


def unmeasured_override(config: str, previous: str) -> OverrideRow:
    row = override(config, previous, candidate=config)
    return dataclasses.replace(row, body=dataclasses.replace(row.body, unmeasured=True))


def last_line(loop: Loop, configs: ConfigStore | None = None) -> str:
    return section(parts(loop, configs=configs), "2026-12-01")[-1]


def test_an_unmeasured_skill_is_in_use_until_its_text_changes(
    loop: Loop, tmp_path: Path
) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    with_one = with_skill(first, "whole-log", SKILL.replace("read-first", "whole-log"))
    child = stored(loop, with_one)
    appended(
        loop.rollout,
        override(parent, None),
        agent_skill(child, parent, "whole-log"),
        unmeasured_override(child, parent),
    )
    assert last_line(loop).endswith(". Unmeasured skills in use: whole-log.")
    # A later change to the skill that was measured takes it off.
    changed_text = SKILL.replace("read-first", "whole-log") + "One more line.\n"
    later = stored(loop, with_skill(first, "whole-log", changed_text))
    appended(loop.rollout, override(later, child))
    assert last_line(loop).endswith(". Unmeasured skills in use: none.")


def test_a_revert_to_before_the_skill_takes_it_off(loop: Loop, tmp_path: Path) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    child = stored(
        loop, with_skill(first, "whole-log", SKILL.replace("read-first", "whole-log"))
    )
    appended(
        loop.rollout,
        override(parent, None),
        agent_skill(child, parent, "whole-log"),
        unmeasured_override(child, parent),
        reverted(parent, child),
    )
    assert last_line(loop).endswith(". Unmeasured skills in use: none.")


def test_configs_that_cannot_be_read_are_said_on_the_line(
    loop: Loop, tmp_path: Path
) -> None:
    class Gone(InMemoryConfigStore):
        async def get(self, config_id: str) -> JsonObject | Failure:
            return GONE

    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    child = stored(
        loop, with_skill(first, "whole-log", SKILL.replace("read-first", "whole-log"))
    )
    appended(
        loop.rollout,
        override(parent, None),
        agent_skill(child, parent, "whole-log"),
        unmeasured_override(child, parent),
    )
    lines = section(parts(loop, configs=Gone(refused_config)), "2026-12-01")
    assert lines[-1].endswith(". Unmeasured skills in use: could not be read: Gone.")
    # The rest of the section is still read.
    assert lines[1].startswith(f"  In use: config {child[:8]},")


def test_an_unmeasured_override_of_no_stored_candidate_is_said(
    loop: Loop, tmp_path: Path
) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    child = stored(loop, with_skill(first))
    appended(loop.rollout, override(parent, None), unmeasured_override(child, parent))
    assert last_line(loop).endswith(
        f". Unmeasured skills in use: could not be read: the override of"
        f" {child[:8]} names no unmeasured skill's candidate."
    )


def test_an_unmeasured_override_of_a_measured_candidate_is_said(
    loop: Loop, tmp_path: Path
) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    child = stored(loop, with_skill(first))
    appended(
        loop.rollout,
        override(parent, None),
        candidate(child, parent),
        unmeasured_override(child, parent),
    )
    assert last_line(loop).endswith(
        f"could not be read: the override of {child[:8]} names no unmeasured"
        " skill's candidate."
    )


def test_a_later_config_that_keeps_the_skill_keeps_it_listed(
    loop: Loop, tmp_path: Path
) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    text = SKILL.replace("read-first", "whole-log")
    with_one = with_skill(first, "whole-log", text)
    child = stored(loop, with_one)
    # A later config changes another skill, and keeps this one as it is.
    later = stored(loop, with_skill(with_one, "read-first", SKILL))
    appended(
        loop.rollout,
        override(parent, None),
        agent_skill(child, parent, "whole-log"),
        unmeasured_override(child, parent),
        override(later, child),
    )
    assert last_line(loop).endswith(". Unmeasured skills in use: whole-log.")


def test_a_skill_put_in_use_unmeasured_twice_is_named_once(
    loop: Loop, tmp_path: Path
) -> None:
    first = made_up_record(tmp_path / "first")
    parent = stored(loop, first)
    text = SKILL.replace("read-first", "whole-log")
    child = stored(loop, with_skill(first, "whole-log", text))
    again = stored(loop, with_skill(first, "whole-log", text + "More.\n"))
    appended(
        loop.rollout,
        override(parent, None),
        agent_skill(child, parent, "whole-log"),
        unmeasured_override(child, parent),
        reverted(parent, child),
        agent_skill(again, parent, "whole-log"),
        unmeasured_override(again, parent),
    )
    assert last_line(loop).endswith(". Unmeasured skills in use: whole-log.")
