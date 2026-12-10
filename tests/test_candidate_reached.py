"""How far an earlier candidate got: the stops of `loop try` and its rollout's moves."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lamplighter.app.bench_settings import ROLLOUT_RULE, RolloutGuard, rollout_guard_at
from lamplighter.app.candidate_reached import candidate_reached
from lamplighter.app.gate_stop import (
    GateStop,
    gate_stop,
    guard_model_stop,
    screen_stop,
    unseen_stop,
)
from lamplighter.core import Reached
from lamplighter.ports import (
    CandidateBody,
    CandidateRow,
    DecisionFacts,
    DecisionWhy,
    Failure,
    GateOutcome,
    Job,
    SplitName,
)
from tests.bench_kit import git
from tests.rollout_kit import candidate, gate_side, withdrawn
from tests.test_loop_try import Trying, dev_of, guarded, held_out_of, is_guarded
from tests.test_loop_try_screen import (
    EACH,
    VALUES,
    counted,
    job_tested,
    screen_change,
)
from tests.test_screen_settings import ON

IDS = ("made-up-active", "made-up-candidate")
# A day after every row of the rollout kit, which are all written at one time.
NEXT_DAY = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


@pytest.fixture
def kit(tmp_path: Path) -> Trying:
    return Trying(tmp_path)


def reached(kit: Trying) -> Reached | Failure:
    rows = kit.rows()
    body = next(
        r.body
        for r in rows
        if isinstance(r, CandidateRow) and r.body.candidate == kit.candidate
    )
    return asyncio.run(candidate_reached(kit.parts(), rows, kit.ledger(), body))


# The rule of one decision.


@pytest.mark.parametrize(
    ("split", "outcome", "down", "stop"),
    [
        ("dev", "reject", 0, "rejected"),
        ("dev", "inconclusive", 0, None),
        ("dev", "keep", 1, None),
        ("dev", "keep", 2, "guarded"),
        ("dev", "inconclusive", 2, "guarded"),
        ("held_out", "keep", 1, None),
        ("held_out", "inconclusive", 0, "inconclusive"),
        ("held_out", "inconclusive", 2, "guarded"),
        ("held_out", "reject", 3, "rejected"),
        ("held_out", "keep", 2, "guarded"),
    ],
)
def test_a_decision_stops_a_try_by_the_gate_and_the_guard(
    split: SplitName, outcome: GateOutcome, down: int, stop: GateStop | None
) -> None:
    side = dataclasses.replace(gate_side(split, outcome, IDS), guard_down=down)
    assert gate_stop(side, 2) == stop


@pytest.mark.parametrize(
    ("outcome", "why", "cost_guard", "down", "stop"),
    [
        ("keep", "better", True, 1, None),
        ("inconclusive", "no_clear_difference", True, 0, None),
        ("inconclusive", "infra_over_limit", False, 0, "inconclusive"),
        ("reject", "worse", True, 0, "rejected"),
        ("inconclusive", "no_clear_difference", False, 0, "rejected"),
        ("inconclusive", "no_clear_difference", True, 2, "guarded"),
    ],
)
def test_a_decision_stops_a_screen_try_only_when_worse(
    outcome: GateOutcome,
    why: DecisionWhy,
    cost_guard: bool,
    down: int,
    stop: GateStop | None,
) -> None:
    side = dataclasses.replace(gate_side("dev", outcome, IDS), guard_down=down)
    assert screen_stop(side, DecisionFacts(why, cost_guard), 2) == stop


@pytest.mark.parametrize(
    ("outcome", "why", "down", "stop"),
    [
        ("keep", "better", 0, None),
        ("inconclusive", "no_clear_difference", 1, None),
        ("inconclusive", "no_clear_difference", 2, "guarded"),
        ("keep", "better", 2, "guarded"),
        ("reject", "worse", 1, "guarded"),
        # The cost guard is the gate's own sets' to ask, not harm.
        ("reject", "guard_failed", 0, None),
        ("inconclusive", "budget_reached", 0, "inconclusive"),
        ("inconclusive", "infra_over_limit", 3, "inconclusive"),
        ("inconclusive", "task_without_valid_trial", 0, "inconclusive"),
    ],
)
def test_a_guard_experiment_on_another_model_stops_on_harm_or_no_decision(
    outcome: GateOutcome, why: DecisionWhy, down: int, stop: GateStop | None
) -> None:
    side = dataclasses.replace(gate_side("guard", outcome, IDS), guard_down=down)
    assert guard_model_stop(side, why, 2) == stop


@pytest.mark.parametrize(
    ("split", "outcome", "skill", "seen", "stop"),
    [
        ("held_out", "keep", "notes", (), "guarded"),
        ("held_out", "keep", "notes", ("other",), "guarded"),
        ("held_out", "keep", "notes", ("other", "notes"), None),
        ("held_out", "keep", None, (), None),
        ("held_out", "inconclusive", "notes", (), None),
        ("held_out", "reject", "notes", (), None),
        ("dev", "keep", "notes", (), None),
    ],
)
def test_a_held_out_keep_of_a_skill_no_guard_task_loaded_is_guarded(
    split: SplitName,
    outcome: GateOutcome,
    skill: str | None,
    seen: tuple[str, ...],
    stop: GateStop | None,
) -> None:
    assert unseen_stop(gate_side(split, outcome, IDS), skill, seen) == stop


# Stopped by `loop try`.


def test_a_candidate_never_tried_waits(kit: Trying) -> None:
    assert reached(kit) == "waiting"


def forget_the_commit(kit: Trying) -> None:
    """Take the checkout's last commit out of its history altogether."""
    root = kit.bench.root
    git(root, "reset", "-q", "--hard", "HEAD~1")
    git(root, "reflog", "expire", "--expire=now", "--all")
    git(root, "gc", "-q", "--prune=now")


def test_a_decision_whose_commit_is_gone_is_a_failure(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    revision = kit.bench.revision()
    forget_the_commit(kit)
    found = reached(kit)
    assert isinstance(found, Failure)
    assert found.message == (
        f"git could not read bench/rollout_rule.toml of {revision}."
    )


def test_another_candidates_tries_are_not_read(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    forget_the_commit(kit)
    other = candidate("made-up-other", kit.active).body
    assert isinstance(other, CandidateBody)
    found = asyncio.run(candidate_reached(kit.parts(), kit.rows(), kit.ledger(), other))
    assert found == "waiting"


def test_a_reject_on_the_dev_set_is_rejected(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "rejected"


def lose_a_guarded_task_on_the_dev_set(kit: Trying) -> str:
    lost = guarded(kit, dev_of(kit))
    kit.baseline_passes = lambda task: True
    kit.candidate_passes = lambda task: task != lost
    assert kit.tried() == 0, kit.said()
    return lost


def test_a_dev_set_that_lost_guarded_passes_is_guarded(kit: Trying) -> None:
    lose_a_guarded_task_on_the_dev_set(kit)
    assert reached(kit) == "guarded"


def test_a_decision_keeps_the_rule_it_was_judged_by(kit: Trying) -> None:
    lose_a_guarded_task_on_the_dev_set(kit)
    rule = kit.bench.root / "bench" / "rollout_rule.toml"
    rule.write_text(rule.read_text().replace("guard_margin = 2", "guard_margin = 4"))
    # Neither an edit nor a commit of a new rule judges the decision again.
    assert reached(kit) == "guarded"
    git(kit.bench.root, "commit", "-q", "-am", "Made-up wider margin")
    assert reached(kit) == "guarded"


def test_a_decision_keeps_the_groups_it_was_judged_by(kit: Trying) -> None:
    lost = lose_a_guarded_task_on_the_dev_set(kit)
    toml = kit.bench.root / "bench" / "tasks" / lost / "task.toml"
    group = lost.rsplit("-", 1)[0]
    toml.write_text(toml.read_text().replace(f'"{group}"', '"files"'))
    git(kit.bench.root, "commit", "-q", "-am", "Made-up group moved")
    assert reached(kit) == "guarded"


def test_an_inconclusive_held_out_set_is_inconclusive(kit: Trying) -> None:
    held_out = held_out_of(kit)
    kit.candidate_passes = lambda task: task not in held_out
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "inconclusive"


def test_a_held_out_keep_that_lost_guarded_passes_is_guarded(kit: Trying) -> None:
    lost = guarded(kit, held_out_of(kit))
    kit.baseline_passes = lambda task: task == lost
    kit.candidate_passes = lambda task: task.startswith("house-rules-")
    kit.guard_baseline_passes = kit.guard_candidate_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "guarded"


def test_harm_on_the_other_model_is_guarded(kit: Trying) -> None:
    kit.guard_baseline_passes = lambda task: True
    kit.guard_candidate_passes = lambda task: not is_guarded(task)
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "guarded"


def test_a_guard_experiment_that_cannot_decide_is_inconclusive(kit: Trying) -> None:
    kit.guard_records = False
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "inconclusive"


def test_a_try_stopped_after_its_guard_experiment_waits(kit: Trying) -> None:
    # The guard on the other model let it go on; the held-out set never ran.
    cut = f"{kit.names()[1]}--baseline"
    jobs = kit.bench.jobs

    def cut_once(job: Job) -> None:
        if job.run_set == cut:
            jobs.hold_back = 5

    jobs.when_run = cut_once
    assert kit.tried() == 1
    assert reached(kit) == "waiting"


def test_a_held_out_keep_of_a_skill_the_guard_never_saw_is_guarded(
    kit: Trying,
) -> None:
    kit.candidate_loads = lambda task: () if is_guarded(task) else ("read-first",)
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "guarded"


def test_a_try_not_finished_waits(kit: Trying) -> None:
    cut = f"{kit.names()[1]}--candidate"
    jobs = kit.bench.jobs

    def cut_once(job: Job) -> None:
        if job.run_set == cut:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    assert reached(kit) == "waiting"


# Through the gate, and the rollout after it.


def test_a_candidate_through_the_gate_waits_until_its_rollout_ends(
    kit: Trying,
) -> None:
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "waiting"
    kit.append(withdrawn(kit.candidate))
    assert reached(kit) == "withdrawn"


def test_a_try_through_the_gate_is_not_judged_again(kit: Trying) -> None:
    assert kit.tried() == 0, kit.said()
    # Its gate_passed move says how far it got, so its commit is not read.
    forget_the_commit(kit)
    assert reached(kit) == "waiting"


def new_code(kit: Trying) -> None:
    """Commit new code a day later, and start the service on it."""
    (kit.bench.root / "src" / "code.py").write_text("# Made-up code, changed.\n")
    git(kit.bench.root, "commit", "-q", "-am", "Made-up change")
    kit.service_at = kit.bench.revision
    kit.bench.clock.wall = NEXT_DAY


def test_a_reject_then_a_pass_on_new_code_waits(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "rejected"
    new_code(kit)
    kit.candidate_passes = lambda task: True
    kit.baseline_passes = lambda task: False
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "waiting"


def test_a_withdrawal_then_a_reject_on_new_code_is_rejected(kit: Trying) -> None:
    assert kit.tried() == 0, kit.said()
    kit.append(withdrawn(kit.candidate, "code_changed"))
    assert reached(kit) == "withdrawn"
    new_code(kit)
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    assert reached(kit) == "rejected"


def test_a_reject_then_a_try_on_new_code_not_finished_waits(kit: Trying) -> None:
    kit.candidate_passes = is_guarded
    kit.baseline_passes = lambda task: True
    assert kit.tried() == 0, kit.said()
    new_code(kit)
    kit.candidate_passes = lambda task: True
    kit.baseline_passes = lambda task: False
    cut = f"{kit.names()[1]}--candidate"
    jobs = kit.bench.jobs

    def cut_once(job: Job) -> None:
        if job.run_set == cut:
            jobs.hold_back = 5
            jobs.when_run = lambda job: None

    jobs.when_run = cut_once
    assert kit.tried() == 1
    # The newest try's dev keep lets it go on, after the older reject.
    assert reached(kit) == "waiting"


# A change to the screen, judged by its own rule.


@pytest.fixture
def screen_kit(tmp_path: Path) -> Trying:
    made = Trying(tmp_path)
    # Both sides pass every trial, so each decision has no clear difference.
    made.baseline_passes = lambda task: True
    screen_change(made, ON)
    job_tested(made.bench.ledger, VALUES)
    return made


def test_a_screen_with_no_clear_difference_waits(screen_kit: Trying) -> None:
    counted(screen_kit, EACH)
    assert screen_kit.tried() == 0, screen_kit.said()
    assert reached(screen_kit) == "waiting"


def test_a_screen_worse_on_the_dev_set_is_rejected(screen_kit: Trying) -> None:
    counted(screen_kit, EACH)
    screen_kit.candidate_passes = lambda task: False
    assert screen_kit.tried() == 0, screen_kit.said()
    assert reached(screen_kit) == "rejected"


def test_a_screen_whose_trials_screened_nothing_is_rejected(
    screen_kit: Trying,
) -> None:
    # Both decisions are no worse, but the screen that ran fails its rule.
    assert screen_kit.tried() == 0, screen_kit.said()
    assert "screened no result" in screen_kit.out.getvalue()
    assert reached(screen_kit) == "rejected"


# What a decision is judged by, read from its own commit.


def commit_rule(kit: Trying, text: str) -> str:
    """Commit `text` as the rollout rule, and give the commit's revision."""
    (kit.bench.root / ROLLOUT_RULE).write_text(text)
    git(kit.bench.root, "commit", "-q", "-am", "Made-up rule")
    return kit.bench.revision()


def test_only_the_guard_s_keys_of_an_old_rule_are_read(kit: Trying) -> None:
    # A rule from before other keys were renamed or added still reads.
    text = 'guard_groups = ["safety"]\nguard_margin = 3\nold_cost_permille = 1\n'
    revision = commit_rule(kit, text)
    guard = rollout_guard_at(kit.bench.root, revision)
    assert guard == RolloutGuard(("safety",), 3)


@pytest.mark.parametrize(
    ("text", "missing"),
    [
        ('guard_groups = ["safety"]\n', "guard_margin of 1 or more"),
        ('guard_groups = ["safety"]\nguard_margin = 0\n', "guard_margin of 1 or more"),
        ('guard_groups = ["safety"]\nguard_margin = true\n', "guard_margin of 1"),
        ("guard_margin = 2\n", "list of guard_groups"),
        ("guard_groups = [1]\nguard_margin = 2\n", "list of guard_groups"),
        ("guard_margin = \n", "is not TOML"),
    ],
)
def test_an_old_rule_without_a_guard_is_refused(
    kit: Trying, text: str, missing: str
) -> None:
    revision = commit_rule(kit, text)
    found = rollout_guard_at(kit.bench.root, revision)
    assert isinstance(found, Failure)
    assert missing in found.message


def test_task_files_that_do_not_read_as_the_try_s_are_a_failure(
    tmp_path: Path,
) -> None:
    made = Trying(tmp_path)
    # Git's archive leaves out a file marked so, which the try counted.
    (made.bench.root / ".gitattributes").write_text("*.sh export-ignore\n")
    git(made.bench.root, "add", "-A")
    git(made.bench.root, "commit", "-q", "-m", "Made-up attributes")
    made.service_at = made.bench.revision
    made.candidate_passes = is_guarded
    made.baseline_passes = lambda task: True
    assert made.tried() == 0, made.said()
    found = reached(made)
    assert isinstance(found, Failure)
    assert found.message == (
        f"The task set of {made.bench.revision()} does not read as its try's did."
    )
