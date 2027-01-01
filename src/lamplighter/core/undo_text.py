"""Writes an undo's plan, as the link gives it, as you see it before your yes. Pure.

Your yes covers each path that will be written, so every one is listed,
up to a bound an item, with what is done to it. A target, a command, a
path and a reason that names one are escaped, as a question's values are,
so a file name cannot add a line that is not in the plan.
"""

from lamplighter.core.claim_check import SHELL
from lamplighter.core.question import escaped
from lamplighter.core.undo_plan import UndoHeading, UndoScope
from lamplighter.ports import JsonObject, saved_json
from lamplighter.ports import owner_records as records

NOTHING_TO_UNDO = "Nothing can be undone."
EARLIER_UNDO = (
    "An earlier undo of this may already have run, so this call may be its second."
)
_HEADINGS: tuple[tuple[UndoHeading, str], ...] = (
    ("will_undo", "Will undo"),
    ("changed_since", "Changed since"),
    ("cannot_undo", "Cannot undo"),
)


def plan_text(plan: records.UndoPlan, scope: UndoScope, most_paths: int | None) -> str:
    """Give the plan as text, ending in its question, or in why there is none.

    `scope` is what the plan covers, as it was asked for. `most_paths` is
    how many paths of a line are shown, or None for all. Every line is
    under one heading, so the counts add up to the first line's.
    """
    lines = [_first_line(plan, scope), ""]
    for heading, title in _HEADINGS:
        found = [line for line in plan.lines if line.heading == heading]
        if found:
            lines.append(f"{title} ({len(found)}):")
            for line in found:
                lines.extend(_line_words(line, most_paths))
    lines.append("")
    undone = sum(1 for line in plan.lines if line.heading == "will_undo")
    if undone == 0:
        lines.append(NOTHING_TO_UNDO)
    else:
        lines.append(f"Type yes to undo the {undone}, or anything else to leave it.")
    return "\n".join(lines)


def _first_line(plan: records.UndoPlan, scope: UndoScope) -> str:
    count = len(plan.lines)
    effects = "1 effect" if count == 1 else f"{count} effects"
    return f"Undo of {scope_words(scope)} of session {plan.session}: {effects}."


def scope_words(scope: UndoScope) -> str:
    """Name what an undo covers, as "run 3" or "effect 12"."""
    if scope.effect_id is not None:
        return f"effect {scope.effect_id}"
    if scope.and_later:
        return f"run {scope.run} and every run after it"
    return f"run {scope.run}"


def _line_words(line: records.UndoLine, most_paths: int | None) -> list[str]:
    name = _name(line)
    if line.heading != "will_undo":
        return [f"  {name}: {escaped(_text(line.reason))}"]
    if line.makes_up_by is not None:
        return _makes_up_lines(name, line)
    if line.reminder is not None:
        return [f"  {name}: take it out of Reminders"]
    if line.own_change is not None:
        was = line.own_change.was
        return [f"  {name}: {'put it back' if was is None else escaped(was)}"]
    if not line.paths:
        # A command that changed nothing undo looks at: it is only marked.
        return [f"  {name}: nothing to put back"]
    only = line.paths[0] if len(line.paths) == 1 else None
    if line.tool != SHELL and only is not None and only.path == line.target.text:
        # A file tool's one path is its target, so the verb alone says it.
        return [f"  {name}: {'remove' if only.before is None else 'put back'}"]
    ordered = _in_write_order(line.paths)
    shown = ordered if most_paths is None else ordered[:most_paths]
    words = [f"  {name}:", *(f"    {_path_words(change)}" for change in shown)]
    if len(ordered) > len(shown):
        words.append(f"    and {len(ordered) - len(shown)} more")
    return words


def _makes_up_lines(name: str, line: records.UndoLine) -> list[str]:
    """Give the one call your yes allows, your note, and whether it may run twice.

    The call's arguments hold values the server gave, so the call is
    escaped, and so is the note.
    """
    words = [f"  {name}: make up for it: {escaped(_text(line.makes_up_by))}"]
    if line.makes_up_note is not None:
        words.append(f"    {escaped(line.makes_up_note.text)}")
    if line.unsure:
        words.append(f"    {EARLIER_UNDO}")
    return words


def makes_up_call(recipe: JsonObject) -> str:
    """Give the one call a yes to a connector change's undo allows, as one line.

    It is the server's name, the tool's, and the arguments as saved JSON.
    """
    return f"{recipe['server']} {recipe['tool']} {saved_json(recipe['arguments'])}"


def makes_up_note(recipe: JsonObject) -> str | None:
    """Give your note on that call, from the connector's undo rule, when it has one."""
    note = recipe.get("note")
    return note if isinstance(note, str) else None


def _name(line: records.UndoLine) -> str:
    if line.tool == SHELL and line.command is not None:
        return f'{SHELL} "{escaped(line.command.text)}"'
    return f"{line.tool} {escaped(line.target.text)}"


def _text(marked: records.MarkedText | None) -> str:
    return "" if marked is None else marked.text


def _in_write_order(paths: tuple[records.PathChange, ...]) -> list[records.PathChange]:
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


def _depth(change: records.PathChange) -> int:
    return change.path.count("/")


def _path_words(change: records.PathChange) -> str:
    path = escaped(change.path)
    if change.before is None:
        return f"remove {path}"
    if _mode_only(change):
        return f"put back the mode of {path}"
    return f"put back {path}"


def _mode_only(change: records.PathChange) -> bool:
    """Say whether the path is the same thing on both sides but for its mode."""
    after, before = change.after, change.before
    if after is None or before is None or after.path_kind != before.path_kind:
        return False
    if before.path_kind == "dir":
        return True
    return before.path_kind == "file" and after.hash == before.hash
