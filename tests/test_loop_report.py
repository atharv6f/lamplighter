"""The daily report's Loop section, from made-up rollout and bench rows."""

import dataclasses
from collections.abc import Sequence

from lamplighter.core import LoopFacts, LoopLimits, ShareRun, loop_lines
from lamplighter.core.share_report import Checked
from lamplighter.ports import CheckOutcome, LedgerRow, RolloutRow
from tests.ledger_kit import run_set
from tests.rollout_kit import (
    FIRST,
    LATER,
    SECOND,
    THIRD,
    YOU,
    candidate,
    gate_passed,
    notice,
    override,
    promoted,
    report,
    reverted,
    shadow,
    whole_rollout,
    withdrawn,
)
from tests.rollout_kit import in_share as rows_in_share
from tests.test_loop_limits import costing, held_start
from tests.test_rollout_ticker import the_rule

SHOWN_FIRST, SHOWN_SECOND = FIRST[:8], SECOND[:8]
# Not the checkout's own, so a number taken from there shows.
LIMITS = LoopLimits(month_dollars=45, held_out_uses_per_month=3)
# The day every row of the rollout kit is written on, unless moved.
DAY = "2026-11-29"
# The wait's approval, as the service writes it.
WAIT = dataclasses.replace(YOU, kind="wait")


def facts(
    rows: Sequence[RolloutRow],
    ledger: Sequence[LedgerRow] = (),
    settled: Sequence[ShareRun] = (),
    untagged: int = 0,
    unmeasured: Sequence[str] | str = (),
) -> LoopFacts:
    return LoopFacts(
        rows=rows,
        ledger=ledger,
        settled=settled,
        untagged=untagged,
        unmeasured=unmeasured,
        day=DAY,
        rule=the_rule(),
        limits=LIMITS,
    )


def line(
    rows: Sequence[RolloutRow],
    title: str,
    ledger: Sequence[LedgerRow] = (),
    settled: Sequence[ShareRun] = (),
    untagged: int = 0,
) -> str:
    """Give the section's line that starts with `title`, without it."""
    lines = loop_lines(facts(rows, ledger, settled, untagged))
    (found,) = [one for one in lines if one.startswith(f"  {title}: ")]
    return found.removeprefix(f"  {title}: ")


def run(on_candidate: bool, outcome: CheckOutcome | None) -> ShareRun:
    checked = None if outcome is None else Checked("check-1", outcome)
    return ShareRun("session-1", "job-1", on_candidate, checked, 100, False)


def test_a_loop_that_did_nothing_yet_says_so_in_every_line() -> None:
    assert loop_lines(facts([])) == [
        "Loop:",
        "  In use: no config yet.",
        "  Moves today: none.",
        "  Candidate: none.",
        "  Held-out uses: 0 in all, 0 this month of 3, 0 since the last refresh of 10.",
        "  Loop spend this month: $0.00 of $45.",
        "  Failure cases not tagged: 0. Unmeasured skills in use: none.",
    ]


def test_the_config_in_use_says_since_when_and_what_made_it_active() -> None:
    first = override(FIRST, None)
    assert line([first], "In use") == (
        f"config {SHOWN_FIRST}, since 2026-11-29 (made active by config use)."
    )
    by_hand = override(SECOND, FIRST, candidate=SECOND)
    assert line([first, by_hand], "In use").endswith(
        "(promoted by you, as an override)."
    )
    assert line(whole_rollout(), "In use") == (
        f"config {SHOWN_SECOND}, since 2026-11-29 (promoted by you)."
    )
    # A later row that makes nothing active leaves the date as it was.
    proposed = dataclasses.replace(candidate(THIRD, SECOND), at=LATER)
    assert line([*whole_rollout(), proposed], "In use") == (
        f"config {SHOWN_SECOND}, since 2026-11-29 (promoted by you)."
    )
    rows = rows_in_share()
    waited = report(SECOND, "share", wait=True)
    by_wait = promoted(
        SECOND, waited.row_id, approved_by=WAIT, at="2026-12-02T08:00:00.000Z"
    )
    assert line([*rows, waited, by_wait], "In use") == (
        f"config {SHOWN_SECOND}, since 2026-12-02 (promoted by the wait)."
    )
    back = reverted(FIRST, SECOND)
    assert line([*whole_rollout(), back], "In use") == (
        f"config {SHOWN_FIRST}, since 2026-11-29 (made active by a revert)."
    )


def at(row: RolloutRow, when: str) -> RolloutRow:
    return dataclasses.replace(row, at=when)


def test_each_move_of_the_day_is_named_in_its_order() -> None:
    # The day of a promotion and two reverts, which "In use" shows only
    # as the last revert.
    rows = [
        *whole_rollout(),
        at(reverted(FIRST, SECOND), f"{DAY}T12:31:00.000Z"),
        at(reverted(SECOND, FIRST), f"{DAY}T12:45:00.000Z"),
    ]
    assert line(rows, "Moves today") == (
        f"10:00 {SHOWN_FIRST} made active by config use;"
        f" 10:00 {SHOWN_SECOND} passed the gate;"
        f" 10:00 {SHOWN_SECOND} began its shadow;"
        f" 10:00 {SHOWN_SECOND} began its share;"
        f" 10:00 {SHOWN_SECOND} promoted by you;"
        f" 12:31 reverted to {SHOWN_FIRST}, leaving {SHOWN_SECOND};"
        f" 12:45 reverted to {SHOWN_SECOND}, leaving {SHOWN_FIRST} (UTC)."
    )


def test_only_the_day_s_moves_are_named_and_no_other_row() -> None:
    earlier = [at(row, "2026-11-28T23:59:00.000Z") for row in in_the_gate()]
    proposed = candidate(THIRD, FIRST)
    left = withdrawn(SECOND, "too_few_runs")
    by_hand = at(override(THIRD, FIRST, candidate=THIRD), f"{DAY}T23:59:59.999Z")
    assert line([*earlier, proposed, left, by_hand], "Moves today") == (
        f"10:00 {SHOWN_SECOND} withdrawn (too few runs);"
        f" 23:59 {THIRD[:8]} promoted by you, as an override (UTC)."
    )
    assert line(earlier, "Moves today") == "none."
    assert line([*earlier, withdrawn(SECOND)], "Moves today") == (
        f"10:00 {SHOWN_SECOND} withdrawn by you (UTC)."
    )
    waited = report(SECOND, "share", wait=True)
    by_wait = promoted(
        SECOND, waited.row_id, approved_by=WAIT, at=f"{DAY}T08:00:00.000Z"
    )
    assert line([*rows_in_share(), waited, by_wait], "Moves today").endswith(
        f"08:00 {SHOWN_SECOND} promoted by the wait (UTC)."
    )


def in_the_gate() -> list[RolloutRow]:
    return [override(FIRST, None), candidate(SECOND, FIRST), gate_passed(SECOND, FIRST)]


def test_a_candidate_before_the_share_says_its_stage_and_since_when() -> None:
    gate = [override(FIRST, None), candidate(SECOND, FIRST), gate_passed(SECOND, FIRST)]
    assert (
        line(gate, "Candidate") == f"{SHOWN_SECOND}, past the gate, since 2026-11-29."
    )
    assert line([*gate, shadow(SECOND)], "Candidate") == (
        f"{SHOWN_SECOND}, shadow, since 2026-11-29."
    )


def test_a_candidate_in_share_counts_each_side_s_checked_jobs() -> None:
    settled = [
        run(True, "pass"),
        run(True, "fail"),
        run(True, "pass"),
        # Not checked, so not counted.
        run(True, None),
        run(False, "pass"),
        run(False, "unknown"),
    ]
    assert line(rows_in_share(), "Candidate", settled=settled) == (
        f"{SHOWN_SECOND}, share, 3 of 20 checked jobs, 2 passed. Active side 1 of 2."
    )


def test_a_candidate_with_its_share_report_says_what_comes_next() -> None:
    rows = rows_in_share()
    assert line([*rows, report(SECOND, "share")], "Candidate") == (
        f"{SHOWN_SECOND}, share, ready for you to promote."
    )
    waited = report(SECOND, "share", wait=True)
    assert line([*rows, waited], "Candidate") == (
        f"{SHOWN_SECOND}, share, the wait's notice is not sent yet."
    )
    told = notice(SECOND, waited.row_id, promote_after="2026-12-01T20:01:00.000Z")
    assert line([*rows, waited, told], "Candidate") == (
        f"{SHOWN_SECOND}, share, the wait promotes it after 2026-12-01 20:01 UTC."
    )
    # A report not within limits withdraws at the next tick, so it is seen
    # only between the two.
    worse = report(SECOND, "share", why="worse")
    assert line([*rows, worse], "Candidate") == (
        f"{SHOWN_SECOND}, share, its report was not within limits: worse."
    )


def test_the_limits_count_the_month_s_uses_and_spend() -> None:
    ledger: list[LedgerRow] = [
        held_start("made-up-one", "2026-10-30T10:00:00.000Z"),
        held_start("made-up-two", "2026-11-02T10:00:00.000Z"),
        costing(run_set("loop-aaaa-dev"), 13_400_000, "2026-11-02T00:00:00.000Z"),
    ]
    assert line([], "Held-out uses", ledger=ledger) == (
        "2 in all, 1 this month of 3, 2 since the last refresh of 10."
    )
    assert line([], "Loop spend this month", ledger=ledger) == "$13.40 of $45."
    assert line([], "Failure cases not tagged", untagged=4) == (
        "4. Unmeasured skills in use: none."
    )


def test_the_unmeasured_skills_in_use_are_named_or_why_not_is_said() -> None:
    def last(unmeasured: Sequence[str] | str) -> str:
        return loop_lines(facts([], unmeasured=unmeasured))[-1]

    assert last(["read-first", "whole-log"]) == (
        "  Failure cases not tagged: 0. Unmeasured skills in use: read-first,"
        " whole-log."
    )
    assert last("Made-up store: gone.") == (
        "  Failure cases not tagged: 0. Unmeasured skills in use: could not be"
        " read: Made-up store: gone."
    )
