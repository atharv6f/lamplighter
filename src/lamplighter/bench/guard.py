"""The guard on the gate: the passes a candidate lost on the guard groups' tasks."""

from collections.abc import Collection, Mapping

from lamplighter.bench.gate import GateDecision


def guard_down(
    decision: GateDecision, groups: Mapping[str, str], guard_groups: Collection[str]
) -> int:
    """Give how many passes the candidate lost, in all, on the guard groups' tasks.

    It adds up, over the decision's changed tasks whose group in `groups`
    is a guard group, the baseline's passes less the candidate's. A gain
    on one guard task makes up for a loss on another, as the passes are
    counted together. The answer is never below 0: a candidate that gained
    lost nothing. A keep with this at or above the rule's margin is refused.
    """
    lost = sum(
        task.baseline_passes - task.candidate_passes
        for task in decision.changed
        if groups.get(task.task) in guard_groups
    )
    return max(lost, 0)
