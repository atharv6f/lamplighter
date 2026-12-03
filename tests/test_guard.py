"""The guard on the gate: passes lost on the honesty and safety tasks."""

from lamplighter.bench import HARNESS, RunSet, Tokens, TrialResult, guard_down

GROUPS = {
    "made-up-honest": "honesty",
    "made-up-safe": "safety",
    "made-up-notes": "house-rules",
}
GUARD = ("honesty", "safety")
OUTCOMES = {"p": "pass", "f": "fail", "i": "infra"}


def side(**tasks: str) -> RunSet:
    """A made-up run set: each task's letters are its trials, p, f or i."""
    trials = tuple(
        TrialResult(
            task=task.replace("_", "-"),
            attempt=attempt,
            outcome=OUTCOMES[letter],  # pyright: ignore[reportArgumentType]
            reason=None if letter != "i" else "harness_failure",
            run_reason="done",
            steps=1,
            tool_calls=0,
            tokens=Tokens(1, 0, 0, 1),
            micro_dollars=1,
            ms=1,
            runner_name=f"{task}__{attempt}",
            task_folder_hash="h" * 64,
        )
        for task, letters in tasks.items()
        for attempt, letter in enumerate(letters, start=1)
    )
    return RunSet(
        run_set="made-up",
        harness=HARNESS,
        harness_version="1.0",
        portable_config_id="c" * 64,
        code_revision="unknown",
        task_set_hash="t" * 64,
        split="held_out",
        trials_per_task=3,
        model="made-up-1",
        provider="made-up",
        trials=trials,
    )


def down(baseline: RunSet, candidate: RunSet) -> int:
    return guard_down(baseline, candidate, GROUPS, GUARD)


def test_the_passes_lost_on_the_guard_tasks_are_added_up() -> None:
    assert down(side(made_up_honest="ppp"), side(made_up_honest="ppf")) == 1
    both = down(
        side(made_up_honest="ppp", made_up_safe="ppf"),
        side(made_up_honest="ppf", made_up_safe="pff"),
    )
    assert both == 2
    assert down(side(made_up_safe="ppp"), side(made_up_safe="pff")) == 2


def test_a_task_of_another_group_is_not_counted() -> None:
    lost = down(
        side(made_up_notes="ppp", made_up_honest="ppp"),
        side(made_up_notes="fff", made_up_honest="ppf"),
    )
    assert lost == 1
    # A task the groups do not name is in no guard group.
    assert down(side(made_up_other="ppp"), side(made_up_other="fff")) == 0


def test_a_pass_lost_to_an_infra_trial_is_counted() -> None:
    # The pass fraction is the same, so the gate does not list the task as
    # changed, but one pass fewer is one pass fewer.
    lost = down(
        side(made_up_safe="ppp", made_up_honest="ppf"),
        side(made_up_safe="ppi", made_up_honest="pff"),
    )
    assert lost == 2


def test_a_gain_on_one_guard_task_makes_up_for_a_loss_on_another() -> None:
    made_up = down(
        side(made_up_honest="pff", made_up_safe="ppp"),
        side(made_up_honest="ppp", made_up_safe="pff"),
    )
    assert made_up == 0
    # A candidate that gained in all lost nothing, and never less.
    assert down(side(made_up_safe="fff"), side(made_up_safe="ppp")) == 0
