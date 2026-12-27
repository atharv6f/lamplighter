"""Works out a run's changes from the effect ledger's rows. Pure."""

from collections.abc import Sequence, Set

from lamplighter.core.claim_check import SHELL
from lamplighter.core.run_view import RunView
from lamplighter.ports import Action, Change, Effect, JsonObject, group_of


def changes_of_run(view: RunView, effects: Sequence[Effect]) -> tuple[Change, ...]:
    """Give the changes of the view's open run, in effect id order.

    `effects` are the session's rows. A change of the run is a row whose
    reply is one of the run's whole replies and whose class is not read.
    """
    return changes_of_replies({call.reply_seq for call in view.calls}, effects)


def changed_by_run(view: RunView, effects: Sequence[Effect]) -> tuple[Action, ...]:
    """Give the actions of the open run that changed something, for sure."""
    replies = {call.reply_seq for call in view.calls}
    return tuple(
        effect.action
        for effect in effects
        if effect.state == "done"
        and effect.action.action_class != "read"
        and effect.action.reply_seq in replies
    )


def changes_to_judge(view: RunView, effects: Sequence[Effect]) -> tuple[Change, ...]:
    """Give what the check of the open run judges: its changes, and what stood before.

    A repair is told not to do again what an earlier attempt did, so that
    counts as done here too. An earlier change that failed, or was undone
    since, is no part of what the repair leaves behind.
    """
    before = {seq for attempt in view.earlier for seq in attempt.replies}
    stood = (
        change
        for change in changes_of_replies(before, effects)
        if change.happened is True and not change.is_error and change.state != "undone"
    )
    return (*stood, *changes_of_run(view, effects))


def changes_of_chain(view: RunView, effects: Sequence[Effect]) -> tuple[Change, ...]:
    """Give the changes of the open run and of every earlier attempt it repairs.

    For a run that is no repair, these are the run's own.
    """
    return changes_of_replies(chain_replies(view), effects)


def chain_replies(view: RunView) -> frozenset[int]:
    """Give the seqs of the open run's replies and of every earlier attempt's."""
    replies = {call.reply_seq for call in view.calls}
    for attempt in view.earlier:
        replies |= attempt.replies
    return frozenset(replies)


def changes_of_replies(
    replies: Set[int], effects: Sequence[Effect]
) -> tuple[Change, ...]:
    """Give the changes the model replies at those seqs asked for, by effect id.

    `effects` are the session's rows. A change is a row whose reply is one
    of `replies` and whose class is not read.
    """
    return tuple(
        change_of(effect)
        for effect in sorted(effects, key=lambda effect: effect.effect_id)
        if effect.action.reply_seq in replies and effect.action.action_class != "read"
    )


def change_of(effect: Effect) -> Change:
    """Give one row as a change: what it touched, and whether it happened."""
    action = effect.action
    command = action.args.get("command") if action.tool == SHELL else None
    line = command if isinstance(command, str) else None
    output: JsonObject = effect.result.output if effect.result is not None else {}
    return Change(
        effect_id=effect.effect_id,
        tool=action.tool,
        target=action.target,
        group=group_of(action.target, line),
        state=effect.state,
        happened=_happened(effect),
        is_error=output.get("is_error") is True,
        command=line,
        arguments=action.args,
    )


def _happened(effect: Effect) -> bool | None:
    match effect.state:
        case "done" | "undone":
            return True
        case "failed":
            return False
        case "resolved":
            return effect.resolution.happened if effect.resolution else None
        case "intended" | "unknown":
            return None
