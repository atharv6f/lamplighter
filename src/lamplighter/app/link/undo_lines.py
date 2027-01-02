"""An undo plan as the link gives it: one line an action, newest first."""

from lamplighter.app.link.path_changes import path_change
from lamplighter.core import UndoPlan
from lamplighter.core.link import marked, own_change_record
from lamplighter.core.thing_touched import plain_target
from lamplighter.core.undo_plan import UndoItem
from lamplighter.core.undo_text import makes_up_call, makes_up_note
from lamplighter.ports import (
    JsonObject,
    ReminderSet,
    check_changed_in,
    own_change_of,
    put_back_of,
    reminder_of,
)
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
    # A reminder, a change on Lamplighter's own pages, and a skill or a job each say
    # for themselves what they were.
    recipe = item.compensate
    reminder = None if recipe is None else reminder_of(recipe)
    check = None if recipe is None else check_changed_in(recipe)
    own = item.own_change
    connectors = recipe is not None and not _is_ours(recipe)
    return records.UndoLine(
        effect=item.effect_id,
        tool=item.tool,
        target=marked(plain_target(item.tool, item.target), "model"),
        command=None if item.command is None else marked(item.command, "model"),
        heading=item.heading,
        reason=None if item.reason is None else marked(item.reason, "harness"),
        paths=tuple(path_change(change) for change in item.paths),
        makes_up=connectors,
        makes_up_by=_makes_up_by(item),
        makes_up_note=_makes_up_note(item),
        # A second try to take a reminder out, or to put a thing of ours back, does
        # no harm.
        unsure=item.unsure_before and connectors,
        reminder=None if reminder is None else _reminder_line(reminder),
        check=None if check is None else marked(check.before.name, "model"),
        own_change=None if own is None else own_change_record(own),
    )


def _reminder_line(reminder: ReminderSet) -> records.ReminderSet:
    return records.ReminderSet(
        title=marked(reminder.title, "model"),
        day=reminder.day,
        time=reminder.time,
        repeats=reminder.repeats,
    )


def _makes_up_by(item: UndoItem) -> records.MarkedText | None:
    # The call a yes allows. Its arguments hold values the server gave.
    # Only an item that will be undone has one, and a thing of ours has its own words.
    recipe = item.compensate
    if recipe is None or _is_ours(recipe):
        return None
    return marked(makes_up_call(recipe), "outside")


def _is_ours(recipe: JsonObject) -> bool:
    # Whether it puts back a thing of Lamplighter's, and calls no connector.
    readers = (reminder_of, check_changed_in, own_change_of, put_back_of)
    return any(read(recipe) is not None for read in readers)


def _makes_up_note(item: UndoItem) -> records.MarkedText | None:
    # Your own words, from the connector's undo rule.
    if item.compensate is None:
        return None
    note = makes_up_note(item.compensate)
    return None if note is None else marked(note, "you")
