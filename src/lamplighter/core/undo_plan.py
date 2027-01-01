"""Works out what an undo would do with each effect in its scope. Pure.

The planner never reads the disk. It is given the effects, their change
sets and the work folder as it is now, and walks the effects newest first,
keeping the folder as it would be once each newer effect is undone. So an
older effect is judged against the folder it would really meet.
"""

from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from typing import Literal, cast

from lamplighter.core.claim_check import SHELL
from lamplighter.ports import (
    UNDO_TOOL,
    ChangeSet,
    Effect,
    Entry,
    JsonObject,
    PageChange,
    PathChange,
    entries_match,
    page_change_of,
)

type UndoHeading = Literal["will_undo", "changed_since", "cannot_undo"]

NOT_KNOWN = "its outcome is not known"
NOT_UNSENT = "a message to someone cannot be unsent"
NO_MAKING_UP = "its tool gives no way to make up for it"
RESULT_LACKS_UNDO = "its result did not say what to undo"
ON_ITS_PAGE = "you change it back on its own page"
# The mark on an undo's row whose call may have run though the row failed.
MAY_HAVE_RUN = "may_have_run"
# The kinds of a connector change's recipe: one call that makes up for
# it, or the mark of a result that lacked what that call needs.
COMPENSATE = "compensate"
_LACKS_UNDO = "result_lacks_undo"


@dataclass(frozen=True, slots=True)
class UndoScope:
    """What an undo was asked to cover, as the command named it.

    `run` is the run's number in its session, counted from 1, with
    `and_later` for that run and every run after it. `effect_id` is set in
    place of `run` for an undo of one effect.
    """

    run: int | None
    and_later: bool
    effect_id: int | None


@dataclass(frozen=True, slots=True)
class FolderMode:
    """A folder an undo writes in that is not one of its paths, and its mode then."""

    path: str
    mode: int


@dataclass(frozen=True, slots=True)
class UndoItem:
    """What the plan does with one effect, under one heading.

    `command` is the shell line of a command, or None. A "will undo" item
    has every path it writes in `paths`, and in `folders` each folder it
    writes in or removes from that is not one of them, with the mode that
    folder has once the newer items are done. The other headings have a
    reason and no paths.

    A connector change's "will undo" item has no paths: `compensate` is
    the recipe of the one call that makes up for it, so the plan's hash
    covers the very call your yes allows. `unsure_before` says an earlier
    undo of the effect was cut off, so its call may have run already.
    `own_change` is what the effect changed on one of Lamplighter's own pages,
    under every heading, or None for any other effect.
    """

    effect_id: int
    effect_key: str
    tool: str
    target: str
    command: str | None
    heading: UndoHeading
    reason: str | None
    paths: tuple[PathChange, ...] = ()
    folders: tuple[FolderMode, ...] = ()
    compensate: JsonObject | None = None
    unsure_before: bool = False
    own_change: PageChange | None = None


@dataclass(frozen=True, slots=True)
class UndoPlan:
    """What undoing a scope would do, one item an effect, newest effect first."""

    session_id: str
    scope: UndoScope
    items: tuple[UndoItem, ...]
    v: int = 1


def undo_scope(effects: Iterable[Effect]) -> tuple[Effect, ...]:
    """Give the effects an undo looks at, in effect id order.

    `effects` are the rows the command named. A read changed nothing, an
    undo's own row is not undone, and a row that is undone already, that
    failed, or that was settled as never having happened has nothing to
    put back. What is left is done, settled as having happened, or not
    known.
    """
    return tuple(
        sorted(
            (effect for effect in effects if _in_scope(effect)),
            key=lambda effect: effect.effect_id,
        )
    )


def _in_scope(effect: Effect) -> bool:
    if effect.action.action_class == "read" or effect.action.tool == UNDO_TOOL:
        return False
    match effect.state:
        case "undone" | "failed":
            return False
        case "resolved":
            return effect.resolution is not None and effect.resolution.happened
        case "done" | "intended" | "unknown":
            return True


def undo_plan(
    session_id: str,
    scope: UndoScope,
    effects: Sequence[Effect],
    changes: Mapping[int, ChangeSet],
    now: Mapping[str, Entry],
    unsure: Set[int],
) -> UndoPlan:
    """Give the plan of undoing the effects, each under its one heading.

    `effects` are the scope, `changes` the change set of each of them by
    effect id, and `now` every entry of the work folder now. An effect is
    undone whole or not at all, and only when every path it changed is
    still what it made it. `unsure` holds the effects an earlier undo of
    may have made up for already, as `unsure_undos` gives them.
    """
    state = dict(now)
    items: list[UndoItem] = []
    for effect in sorted(effects, key=lambda effect: effect.effect_id, reverse=True):
        item = _item(effect, changes[effect.effect_id], state)
        if item.compensate is not None and effect.effect_id in unsure:
            item = replace(item, unsure_before=True)
        items.append(item)
    return UndoPlan(session_id=session_id, scope=scope, items=tuple(items))


def unsure_undos(rows: Iterable[Effect]) -> frozenset[int]:
    """Give each effect an undo's row of may have made up for already.

    `rows` are the session's rows, the undos' own among them. Such a row
    ended failed with `MAY_HAVE_RUN` set: it was cut off after it began,
    or its call failed in a way that may have changed something.
    """
    return frozenset(
        cast(int, row.action.args["effect_id"])
        for row in rows
        if row.action.tool == UNDO_TOOL
        and row.state == "failed"
        and row.result is not None
        and row.result.output.get(MAY_HAVE_RUN) is True
    )


def _item(effect: Effect, change_set: ChangeSet, state: dict[str, Entry]) -> UndoItem:
    """Judge one effect against the folder as it would be, and update that folder.

    The first rule that holds decides the heading. Only "will undo" of a
    file or a command changes `state`, to each path's "before". A
    connector change touches no path of the folder.
    """
    reason = cannot_undo_reason(effect, change_set)
    if reason is not None:
        return _judged(effect, "cannot_undo", reason)
    if effect.action.action_class == "compensable":
        return replace(_judged(effect, "will_undo", None), compensate=effect.undo)
    paths = change_set.changes
    reason = _changed_since(paths, state) or _misfit(paths, state)
    if reason is not None:
        return _judged(effect, "changed_since", reason)
    folders = _folders(paths, state)
    for change in paths:
        if change.before is None:
            state.pop(change.path, None)
        else:
            state[change.path] = _left_by_undo(change.before, state.get(change.path))
    return _judged(effect, "will_undo", None, paths, folders)


def _left_by_undo(before: Entry, there: Entry | None) -> Entry:
    """Give the entry a path is left as once put back to `before`.

    A file tool's "before" has no mode, and its file keeps the mode it has,
    so an older effect is judged against that mode and not any mode.
    """
    if before.kind == "file" and before.mode is None and there is not None:
        return replace(before, mode=there.mode)
    return before


def cannot_undo_reason(effect: Effect, change_set: ChangeSet) -> str | None:
    """Give why the effect cannot be undone whatever the folder holds, or None."""
    if effect.state in ("intended", "unknown"):
        return NOT_KNOWN
    if effect.action.action_class == "external_message":
        return NOT_UNSENT
    if effect.action.action_class == "compensable":
        return _no_compensation(effect.undo)
    return change_set.reason


def _no_compensation(recipe: JsonObject | None) -> str | None:
    """Say why a connector change has no call to make up for it, or None."""
    kind = None if recipe is None else recipe.get("kind")
    if kind == COMPENSATE:
        return None
    if page_change_of(recipe) is not None:
        return ON_ITS_PAGE
    return RESULT_LACKS_UNDO if kind == _LACKS_UNDO else NO_MAKING_UP


def _changed_since(
    paths: Sequence[PathChange], state: Mapping[str, Entry]
) -> str | None:
    """Name the first path, in path order, that is no longer what the effect made it."""
    for change in paths:
        if not entries_match(state.get(change.path), change.after):
            return f"{change.path} changed after the run"
    return None


def _misfit(paths: Sequence[PathChange], state: Mapping[str, Entry]) -> str | None:
    """Name the first path whose folder would not take the effect's undo.

    A path to make needs a folder to go in: one in `state`, or one this
    effect makes. A folder to remove must hold nothing this effect does
    not remove. Without this, an older effect could be undone into a
    folder that only a newer effect, left as it is, would have made.
    """
    by_path = {change.path: change for change in paths}
    misfits = [
        change.path
        for change in paths
        if change.before is not None
        and not _folder_there(_parent(change.path), by_path, state)
    ]
    # The folder is a whole tree, so a folder that holds anything holds a
    # name directly in it, and that name comes first in path order.
    removed = {change.path for change in paths if _removes_folder(change)}
    if removed:
        misfits.extend(
            path
            for path in state
            if _parent(path) in removed and _kept(by_path.get(path))
        )
    if not misfits:
        return None
    return f"the folder of {min(misfits)} changed after the run"


def _folder_there(
    folder: str, by_path: Mapping[str, PathChange], state: Mapping[str, Entry]
) -> bool:
    if folder == "":
        return True
    change = by_path.get(folder)
    entry = state.get(folder) if change is None else change.before
    return entry is not None and entry.kind == "dir"


def _removes_folder(change: PathChange) -> bool:
    """Say whether undoing the change takes away a folder that is there now."""
    after, before = change.after, change.before
    return (
        after is not None
        and after.kind == "dir"
        and (before is None or before.kind != "dir")
    )


def _kept(change: PathChange | None) -> bool:
    """Say whether a path in a folder to remove would still be there after the undo."""
    return change is None or change.before is not None


def _folders(
    paths: Sequence[PathChange], state: Mapping[str, Entry]
) -> tuple[FolderMode, ...]:
    """Give each folder the item writes in that is not its own path, with its mode.

    The mode is the one in `state`, so once a newer item has put a
    folder's mode back, this item ends with that mode too. The work folder
    itself is none of them: it is no path, and an undo never changes it.
    """
    own = {change.path for change in paths}
    parents = sorted({_parent(change.path) for change in paths} - own - {""})
    # Each is a folder in `state`: every changed path that is there now has
    # its folder there, every path to make has one by the misfit rule, and
    # the walk keeps a whole tree. A folder always has a mode.
    return tuple(FolderMode(path, cast(int, state[path].mode)) for path in parents)


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def _judged(
    effect: Effect,
    heading: UndoHeading,
    reason: str | None,
    paths: tuple[PathChange, ...] = (),
    folders: tuple[FolderMode, ...] = (),
) -> UndoItem:
    action = effect.action
    command = action.args.get("command")
    return UndoItem(
        effect_id=effect.effect_id,
        effect_key=effect.effect_key,
        tool=action.tool,
        target=action.target,
        command=command if action.tool == SHELL and isinstance(command, str) else None,
        heading=heading,
        reason=reason,
        paths=paths,
        folders=folders,
        own_change=page_change_of(effect.undo),
    )
