"""An undo plan as the link gives it: one line an action, newest first."""

from lamplighter.app.link.path_changes import path_change
from lamplighter.core import UndoPlan
from lamplighter.core.link import marked
from lamplighter.core.undo_plan import UndoItem
from lamplighter.ports import owner_records as records


def plan_record(plan: UndoPlan, shown: str) -> records.UndoPlan:
    """Give the plan's record, with `shown`, the hash a yes passes back."""
    return records.UndoPlan(
        session=plan.session_id,
        plan_hash=shown,
        lines=tuple(undo_line(item) for item in plan.items),
    )


def undo_line(item: UndoItem) -> records.UndoLine:
    """Give the line of one action: what the undo does with it, and why."""
    # The target and a command came from the model's call. A reason is
    # the harness's own words.
    return records.UndoLine(
        effect=item.effect_id,
        tool=item.tool,
        target=marked(item.target, "model"),
        command=None if item.command is None else marked(item.command, "model"),
        heading=item.heading,
        reason=None if item.reason is None else marked(item.reason, "harness"),
        paths=tuple(path_change(change) for change in item.paths),
        makes_up=item.compensate is not None,
        unsure=item.unsure_before,
    )
