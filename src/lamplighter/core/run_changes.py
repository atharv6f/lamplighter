"""Works out a run's changes from the effect ledger's rows. Pure."""

from collections.abc import Sequence

from lamplighter.core.claim_check import SHELL
from lamplighter.core.run_view import RunView
from lamplighter.ports import Change, Effect, JsonObject


def changes_of_run(view: RunView, effects: Sequence[Effect]) -> tuple[Change, ...]:
    """Give the changes of the view's open run, in effect id order.

    `effects` are the session's rows. A change of the run is a row whose
    reply is one of the run's whole replies and whose class is not read.
    """
    replies = {call.reply_seq for call in view.calls}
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
        group=f"{SHELL}:{line}" if line is not None else action.target,
        state=effect.state,
        happened=_happened(effect),
        is_error=output.get("is_error") is True,
        command=line,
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
