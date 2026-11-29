"""Saves an undo at your yes, and carries it out to its end from the saved plan.

Each "will undo" item of the plan is one row of the effect ledger, begun
before its first write and finished after its last, and the effect it puts
back is marked undone after that. So a kill at any point leaves the next
pass the plan, the row and the folder, and it carries on from them without
putting a path back twice.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.core.event_types import EFFECTS_UNDONE, READ_VERSION, UNDO_PLANNED
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.undo_pending import PendingUndo
from lamplighter.core.undo_plan import UNDO_TOOL, UndoItem, UndoPlan
from lamplighter.core.undo_saved import PLAN_TYPE, plan_bytes, saved_plan
from lamplighter.ports import (
    OWNER_BITS,
    RUN_STARTED,
    Action,
    EffectResult,
    Entry,
    Event,
    Failure,
    JsonObject,
    NewEvent,
    PutBack,
    Undoer,
    effect_key,
    entries_match,
    now_matches,
    on_the_way,
    to_plain,
    utc_text,
)

UNDO_PROBE = "undo_item"
CHANGED_AFTER_PLAN = "it changed after the undo was planned"
CHANGED_WHILE_PUT_BACK = "it changed while it was put back"
_SOURCE = "undo_step"


@dataclass(frozen=True, slots=True)
class _Write:
    """One `put_back` of an item: the path, the side it is on, and what it is made.

    `last` is what the path is once the whole item is done. A write on the
    way there, such as the owner's bits added to a folder, has a `target`
    that is not `last`. `counted` says the write puts one of the item's
    own paths back, so a failed item can say which it did.
    """

    path: str
    after: Entry | None
    target: Entry | None
    last: Entry | None
    counted: bool


async def save_undo(
    events: Sequence[Event], plan: UndoPlan, deps: Deps
) -> int | Failure:
    """Save the plan you said yes to, and give the seq of its `undo_planned`.

    `events` are every event of the plan's session, read once by the
    caller. While the session has an open run or a pending undo it is
    `conflict`, and nothing is written. The plan's blob is put before the
    event that names it.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    refused = _refusal(events, view)
    if refused is not None:
        return Failure(kind="conflict", effect="none", message=refused, source=_SOURCE)
    handle = await deps.blobs.put(plan_bytes(plan), PLAN_TYPE)
    if isinstance(handle, Failure):
        return handle
    planned = NewEvent(
        type=UNDO_PLANNED,
        v=READ_VERSION[UNDO_PLANNED],
        # The handle's hash is the hash of the plan's bytes, the one
        # `plan_hash` gives and your yes was bound to.
        payload={
            "plan": to_plain(handle),
            "plan_hash": handle.sha256,
            "answered_by": "you",
        },
        at=utc_text(deps.clock.now()),
    )
    return await deps.log.append(plan.session_id, (planned,), view.last_seq)


def _refusal(events: Sequence[Event], view: RunView) -> str | None:
    if view.pending_undo is not None:
        return "An earlier undo of this session is not finished yet."
    if view.run_id is None:
        return None
    if view.open_requests:
        run = sum(1 for event in events if event.type == RUN_STARTED)
        return (
            f"Run {run} of this session is still open. Answer its question or"
            " stop it, then undo."
        )
    return "This session has a run working. Wait for it to end, or stop it, then undo."


async def finish_undo(
    session_id: str, view: RunView, pending: PendingUndo, deps: Deps
) -> Failure | None:
    """Carry each "will undo" item of the saved plan out, then save `effects_undone`.

    The plan is read from its blob, never worked out again. An item an
    earlier pass finished is not written again, and one whose row was
    begun is settled by reading its paths. A `Failure` stops the pass with
    nothing more written, and the next pass carries on the same plan.
    """
    undoer = deps.undoer
    if undoer is None:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"This process cannot put files back, so the undo of session"
            f" {session_id} waits for one that can.",
            source=_SOURCE,
        )
    data = await deps.blobs.get(pending.plan)
    if isinstance(data, Failure):
        return data
    plan = saved_plan(data)
    items = [item for item in plan.items if item.heading == "will_undo"]
    ends: list[EffectResult] = []
    for place, item in enumerate(items):
        end = await _carried_out(session_id, pending, place, item, undoer, deps)
        if isinstance(end, Failure):
            return end
        ends.append(end)
    undone = _undone(plan, pending, items, ends, utc_text(deps.clock.now()))
    saved = await deps.log.append(session_id, (undone,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def _carried_out(
    session_id: str,
    pending: PendingUndo,
    place: int,
    item: UndoItem,
    undoer: Undoer,
    deps: Deps,
) -> EffectResult | Failure:
    """Begin the item's row, put its paths back if it is not finished, and mark it."""
    probe: JsonObject = {
        "kind": UNDO_PROBE,
        "v": 1,
        "plan": to_plain(pending.plan),
        "item": place,
    }
    begun = await deps.ledger.begin(
        _action(session_id, pending, place, item), probe, None
    )
    if isinstance(begun, Failure):
        return begun
    row = begun.effect
    end = row.result
    if row.state == "intended":
        end = await _put_item_back(item, undoer)
        if isinstance(end, Failure):
            return end
        finished = await deps.ledger.finish(row.effect_id, end)
        if isinstance(finished, Failure):
            return finished
    if end is None or end.outcome == "unknown":
        # An undo's row is only ever finished done or failed.
        raise ValueError(f"the undo's row {row.effect_id} is {row.state}")
    if end.outcome == "done":
        # A second mark by the same row changes nothing, so a kill after
        # `finish`, or after this, is carried on safely.
        marked = await deps.ledger.mark_undone(item.effect_id, row.effect_id)
        if isinstance(marked, Failure):
            return marked
    return end


def _action(
    session_id: str, pending: PendingUndo, place: int, item: UndoItem
) -> Action:
    # Keyed by the seq of `undo_planned`, which is no model reply's seq, so
    # each saved plan has keys of its own, and a later plan of an effect
    # whose undo failed is not refused by the ledger.
    return Action(
        session_id=session_id,
        reply_seq=pending.planned_seq,
        call_index=place,
        attempt=0,
        tool=UNDO_TOOL,
        args={"effect_id": item.effect_id},
        action_class="reversible_write",
        target=item.target,
        effect_key=effect_key(session_id, pending.planned_seq, place, 0),
        action_hash=pending.plan_hash,
        outward=False,
    )


async def _put_item_back(item: UndoItem, undoer: Undoer) -> EffectResult | Failure:
    """Read the item's paths, then write them unless they are back or changed."""
    paths = {c.path: await undoer.entry_of(c.path) for c in item.paths}
    folders = {f.path: await undoer.entry_of(f.path) for f in item.folders}
    done = EffectResult("done", {"paths": len(item.paths)})
    back = all(entries_match(paths[c.path], c.before) for c in item.paths) and all(
        entries_match(folders[f.path], _folder(f.mode)) for f in item.folders
    )
    if back:
        # The writes of an earlier pass all happened before a kill.
        return done
    misfit = _first_misfit(item, paths, folders)
    if misfit is not None:
        return _stopped(misfit, CHANGED_AFTER_PLAN, [])
    put: list[str] = []
    for write in _writes(item):
        outcome = await undoer.put_back(write.path, write.after, write.target)
        if isinstance(outcome, Failure):
            return outcome
        why = await _why_stopped(write, outcome, undoer)
        if why is not None:
            return _stopped(write.path, why, put)
        if write.counted:
            put.append(write.path)
    return done


def _first_misfit(
    item: UndoItem,
    paths: dict[str, Entry | None],
    folders: dict[str, Entry | None],
) -> str | None:
    """Give the first path that is neither side of its change, nor on the way."""
    for change in item.paths:
        if not on_the_way(paths[change.path], change.after, change.before):
            return change.path
    for folder in item.folders:
        if not now_matches(folders[folder.path], _folder(folder.mode)):
            return folder.path
    return None


async def _why_stopped(write: _Write, outcome: PutBack, undoer: Undoer) -> str | None:
    """Say why the item stops at this write, or None when it goes on."""
    match outcome.outcome:
        case "done" | "already":
            return None
        case "failed":
            return outcome.why or "the system refused the write"
        case "changed_since":
            # A write on the way meets a path an earlier pass already
            # finished, as a folder whose last mode was set before a kill.
            reached = entries_match(await undoer.entry_of(write.path), write.last)
            return None if reached else CHANGED_WHILE_PUT_BACK


def _writes(item: UndoItem) -> list[_Write]:
    """Give every write of the item, in the order of the spec's four steps.

    1. The owner's bits are added to each folder the item writes in.
    2. Removals, deepest first, so a folder is empty when it is removed.
    3. Folders made, files written and links made, shallowest first. A
       folder is made with the owner's bits, so what goes in it can be.
    4. Each folder's last mode, deepest first, so a folder's own mode is
       set after the modes of what is in it.
    """
    return [
        *sorted(_owner_bits(item), key=_shallow),
        *sorted(_removals(item), key=_deep),
        *sorted(_makes(item), key=_shallow),
        *sorted(_last_modes(item), key=_deep),
    ]


def _owner_bits(item: UndoItem) -> list[_Write]:
    written_in = {_parent(change.path) for change in item.paths}
    writes = [
        _Write(f.path, _folder(f.mode), _owned(_folder(f.mode)), _folder(f.mode), False)
        for f in item.folders
    ]
    for change in item.paths:
        if change.path in written_in and _is_folder(change.after):
            after = cast(Entry, change.after)
            writes.append(
                _Write(change.path, after, _owned(after), change.before, False)
            )
    return writes


def _removals(item: UndoItem) -> list[_Write]:
    return [
        _Write(change.path, change.after, None, None, True)
        for change in item.paths
        if change.before is None
    ]


def _makes(item: UndoItem) -> list[_Write]:
    writes: list[_Write] = []
    for change in item.paths:
        before = change.before
        if before is None:
            continue
        if before.kind != "dir":
            writes.append(_Write(change.path, change.after, before, before, True))
        elif not _is_folder(change.after):
            # Made with the owner's bits, and given its own mode last.
            writes.append(
                _Write(change.path, change.after, _owned(before), before, False)
            )
    return writes


def _last_modes(item: UndoItem) -> list[_Write]:
    writes = [
        _Write(change.path, change.after, change.before, change.before, True)
        for change in item.paths
        if _is_folder(change.before)
    ]
    for f in item.folders:
        mode = _folder(f.mode)
        writes.append(_Write(f.path, _owned(mode), mode, mode, False))
    return writes


def _stopped(path: str, why: str, put: list[str]) -> EffectResult:
    return EffectResult(
        "failed", {"stopped_at": path, "why": why, "put_back": list(put)}
    )


def _undone(
    plan: UndoPlan,
    pending: PendingUndo,
    items: Sequence[UndoItem],
    ends: Sequence[EffectResult],
    at: str,
) -> NewEvent:
    """Build `effects_undone`, with what the transcript's note says of it."""
    pairs = list(zip(items, ends, strict=True))
    undone = [item.effect_id for item, end in pairs if end.outcome == "done"]
    stopped: list[JsonObject] = [
        {
            "effect_id": item.effect_id,
            "path": end.output["stopped_at"],
            "why": end.output["why"],
        }
        for item, end in pairs
        if end.outcome == "failed"
    ]
    return NewEvent(
        type=EFFECTS_UNDONE,
        v=READ_VERSION[EFFECTS_UNDONE],
        payload={
            "planned_seq": pending.planned_seq,
            "plan_hash": pending.plan_hash,
            "undone": list(undone),
            "stopped": list(stopped),
            "scope": to_plain(plan.scope),
            "left": len(plan.items) - len(undone),
        },
        at=at,
    )


def _folder(mode: int) -> Entry:
    return Entry("dir", mode=mode)


def _owned(folder: Entry) -> Entry:
    # A folder in a manifest or a plan always has a mode.
    return replace(folder, mode=cast(int, folder.mode) | OWNER_BITS)


def _is_folder(entry: Entry | None) -> bool:
    return entry is not None and entry.kind == "dir"


def _parent(path: str) -> str:
    return path.rpartition("/")[0]


def _shallow(write: _Write) -> tuple[int, str]:
    return (write.path.count("/"), write.path)


def _deep(write: _Write) -> tuple[int, str]:
    return (-write.path.count("/"), write.path)
