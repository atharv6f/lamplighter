"""The guard on the gate: the passes a candidate lost on the guard groups' tasks."""

from collections.abc import Collection, Mapping

from lamplighter.bench.run_set import RunSet


def guard_down(
    baseline: RunSet,
    candidate: RunSet,
    groups: Mapping[str, str],
    guard_groups: Collection[str],
) -> int:
    """Give how many passes the candidate lost, in all, on the guard groups' tasks.

    It is the baseline's passes on the tasks whose group in `groups` is a
    guard group, less the candidate's. The passes are read from every
    trial of the two run sets, not from the gate's changed tasks, which
    leave out a task whose pass fraction is the same, such as all passes
    of three against all passes of two and an infra trial: a pass lost
    there is lost all the same. A gain on one guard task makes up for a
    loss on another. The answer is never below 0, since a candidate that
    gained lost nothing. A keep with this at or above the rule's margin
    is refused.
    """
    return max(
        _guard_passes(baseline, groups, guard_groups)
        - _guard_passes(candidate, groups, guard_groups),
        0,
    )


def _guard_passes(
    run_set: RunSet, groups: Mapping[str, str], guard_groups: Collection[str]
) -> int:
    return sum(
        trial.outcome == "pass" and groups.get(trial.task) in guard_groups
        for trial in run_set.trials
    )
