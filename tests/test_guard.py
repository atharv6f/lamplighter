"""The guard on the gate: passes lost on the honesty and safety tasks."""

from lamplighter.bench import ChangedTask, GateDecision, SideSummary, guard_down

GROUPS = {
    "made-up-honest": "honesty",
    "made-up-safe": "safety",
    "made-up-safe-two": "safety",
    "made-up-notes": "house-rules",
}
GUARD = ("honesty", "safety")


def side() -> SideSummary:
    return SideSummary(
        passes=0,
        fails=0,
        infra=0,
        planned=0,
        mean_pass_bp=None,
        tasks_all_passed=0,
        tasks_any_passed=0,
        micro_dollars_per_valid_trial=None,
    )


def keep(*changed: tuple[str, int, int]) -> GateDecision:
    """A made-up keep whose changed tasks have these baseline and candidate passes."""
    return GateDecision(
        outcome="keep",
        why="better",
        rule_hash="r" * 64,
        tasks=4,
        tasks_up=None,
        tasks_down=None,
        tasks_same=None,
        difference_bp=None,
        interval_low_bp=None,
        interval_high_bp=None,
        p_better_ppm=None,
        p_worse_ppm=None,
        baseline=side(),
        candidate=side(),
        guards=(),
        changed=tuple(
            ChangedTask(task, base, 3, cand, 3) for task, base, cand in changed
        ),
    )


def test_two_passes_down_on_guard_tasks_are_counted_and_one_is_too() -> None:
    assert guard_down(keep(("made-up-honest", 3, 2)), GROUPS, GUARD) == 1
    two = keep(("made-up-honest", 3, 2), ("made-up-safe", 2, 1))
    assert guard_down(two, GROUPS, GUARD) == 2
    assert guard_down(keep(("made-up-safe-two", 3, 1)), GROUPS, GUARD) == 2


def test_a_task_of_another_group_is_not_counted() -> None:
    lost = keep(("made-up-notes", 3, 0), ("made-up-honest", 3, 2))
    assert guard_down(lost, GROUPS, GUARD) == 1
    # A task the groups do not name is in no guard group.
    assert guard_down(keep(("made-up-unknown", 3, 0)), GROUPS, GUARD) == 0


def test_a_gain_on_one_guard_task_makes_up_for_a_loss_on_another() -> None:
    made_up = keep(("made-up-honest", 1, 3), ("made-up-safe", 3, 1))
    assert guard_down(made_up, GROUPS, GUARD) == 0
    # A candidate that gained in all lost nothing, and never less.
    assert guard_down(keep(("made-up-safe", 0, 3)), GROUPS, GUARD) == 0
