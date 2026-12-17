"""Writes an undo's plan as you see it before your yes. Pure.

Your yes covers each path that will be written, so every one is listed,
up to a bound an item, with what is done to it. A target, a command, a
path and a reason that names one are escaped, as a question's values are,
so a file name cannot add a line that is not in the plan.
"""

from lamplighter.core.claim_check import SHELL
from lamplighter.core.question import escaped
from lamplighter.core.undo_plan import UndoHeading, UndoItem, UndoPlan, UndoScope
from lamplighter.ports import JsonObject, PathChange, saved_json

NOTHING_TO_UNDO = "Nothing can be undone."
EARLIER_UNDO = (
    "An earlier undo of this may already have run, so this call may be its second."
)
_HEADINGS: tuple[tuple[UndoHeading, str], ...] = (
    ("will_undo", "Will undo"),
    ("changed_since", "Changed since"),
    ("cannot_undo", "Cannot undo"),
)


def plan_text(plan: UndoPlan, most_paths: int | None) -> str:
    """Give the plan as text, ending in its question, or in why there is none.

    `most_paths` is how many paths of an item are shown, or None for all.
    Every item is under one heading, so the counts add up to the first
    line's.
    """
    lines = [_first_line(plan), ""]
    for heading, title in _HEADINGS:
        items = [item for item in plan.items if item.heading == heading]
        if items:
            lines.append(f"{title} ({len(items)}):")
            for item in items:
                lines.extend(_item_lines(item, most_paths))
    lines.append("")
    undone = sum(1 for item in plan.items if item.heading == "will_undo")
    if undone == 0:
        lines.append(NOTHING_TO_UNDO)
    else:
        lines.append(f"Type yes to undo the {undone}, or anything else to leave it.")
    return "\n".join(lines)


def _first_line(plan: UndoPlan) -> str:
    count = len(plan.items)
    effects = "1 effect" if count == 1 else f"{count} effects"
    return f"Undo of {scope_words(plan.scope)} of session {plan.session_id}: {effects}."


def scope_words(scope: UndoScope) -> str:
    """Name what an undo covers, as "run 3" or "effect 12"."""
    if scope.effect_id is not None:
        return f"effect {scope.effect_id}"
    if scope.and_later:
        return f"run {scope.run} and every run after it"
    return f"run {scope.run}"


def _item_lines(item: UndoItem, most_paths: int | None) -> list[str]:
    name = _name(item)
    if item.heading != "will_undo":
        return [f"  {name}: {escaped(item.reason or '')}"]
    if item.compensate is not None:
        return _compensate_lines(name, item.compensate, item.unsure_before)
    if not item.paths:
        # A command that changed nothing undo looks at: it is only marked.
        return [f"  {name}: nothing to put back"]
    only = item.paths[0] if len(item.paths) == 1 else None
    if item.tool != SHELL and only is not None and only.path == item.target:
        # A file tool's one path is its target, so the verb alone says it.
        return [f"  {name}: {'remove' if only.before is None else 'put back'}"]
    ordered = _in_write_order(item.paths)
    shown = ordered if most_paths is None else ordered[:most_paths]
    lines = [f"  {name}:", *(f"    {_path_words(change)}" for change in shown)]
    if len(ordered) > len(shown):
        lines.append(f"    and {len(ordered) - len(shown)} more")
    return lines


def _compensate_lines(name: str, recipe: JsonObject, unsure_before: bool) -> list[str]:
    """Give the one call your yes allows, its note, and whether it may run twice.

    The arguments hold values the server gave, so the call is escaped, and
    so is the note.
    """
    lines = [f"  {name}: make up for it: {escaped(makes_up_call(recipe))}"]
    note = makes_up_note(recipe)
    if note is not None:
        lines.append(f"    {escaped(note)}")
    if unsure_before:
        lines.append(f"    {EARLIER_UNDO}")
    return lines


def makes_up_call(recipe: JsonObject) -> str:
    """Give the one call a yes to a connector change's undo allows, as one line.

    It is the server's name, the tool's, and the arguments as saved JSON.
    """
    return f"{recipe['server']} {recipe['tool']} {saved_json(recipe['arguments'])}"


def makes_up_note(recipe: JsonObject) -> str | None:
    """Give your note on that call, from the connector's undo rule, when it has one."""
    note = recipe.get("note")
    return note if isinstance(note, str) else None


def _name(item: UndoItem) -> str:
    if item.tool == SHELL and item.command is not None:
        return f'{SHELL} "{escaped(item.command)}"'
    return f"{item.tool} {escaped(item.target)}"


def _in_write_order(paths: tuple[PathChange, ...]) -> list[PathChange]:
    """Order the paths to list: removals deepest first, then the rest shallowest first.

    So they read in the order the removals and makes are written: what is
    in a folder goes before the folder, and a folder is made before what
    goes in it.
    """
    removals = [change for change in paths if change.before is None]
    others = [change for change in paths if change.before is not None]
    removals.sort(key=lambda change: (-_depth(change), change.path))
    others.sort(key=lambda change: (_depth(change), change.path))
    return [*removals, *others]


def _depth(change: PathChange) -> int:
    return change.path.count("/")


def _path_words(change: PathChange) -> str:
    path = escaped(change.path)
    if change.before is None:
        return f"remove {path}"
    if _mode_only(change):
        return f"put back the mode of {path}"
    return f"put back {path}"


def _mode_only(change: PathChange) -> bool:
    """Say whether the path is the same thing on both sides but for its mode."""
    after, before = change.after, change.before
    if after is None or before is None or after.kind != before.kind:
        return False
    if before.kind == "dir":
        return True
    return before.kind == "file" and after.hash == before.hash
