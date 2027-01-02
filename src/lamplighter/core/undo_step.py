"""Saves an undo at your yes, and carries it out to its end from the saved plan.

Each "will undo" item of the plan is one row of the effect ledger, begun
before its first write and finished after its last, and the effect it puts
back is marked undone after that. So a kill at any point leaves the next
pass the plan, the row and the folder, and it carries on from them without
putting a path back twice.

A connector change is made up for by one call, which no read can check.
So a row an earlier pass began and did not finish ends with its outcome
not known, and its call is never sent again by the same plan.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.core.event_types import EFFECTS_UNDONE, READ_VERSION, UNDO_PLANNED
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import RunView, view_of
from lamplighter.core.undo_pending import PendingUndo
from lamplighter.core.undo_plan import (
    MAY_HAVE_RUN,
    NOT_KNOWN,
    UndoItem,
    UndoPlan,
)
from lamplighter.core.undo_saved import PLAN_TYPE, plan_bytes, saved_plan
from lamplighter.ports import (
    CHECKS_SERVER,
    OWN_PAGES_SERVER,
    OWN_SERVER,
    OWNER_BITS,
    UNDO_TOOL,
    Action,
    Begun,
    BlobStore,
    Clock,
    Compensated,
    Compensator,
    EffectLedger,
    EffectResult,
    Entry,
    Event,
    EventLog,
    Failure,
    JsonObject,
    NewEvent,
    PathChange,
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
NEWER_NOT_UNDONE = "a newer change to it was not undone"
NO_CONNECTORS = "no connector is set up in this process, so nothing was sent"
# How much of a server's answer an undo's row keeps.
_SAID_CHARS = 200
_SOURCE = "undo_step"


@dataclass(frozen=True, slots=True)
class UndoDeps:
    """What saving and carrying out an undo read and write.

    The loop's `Deps` holds the same, and the `undo` command, which runs
    no model and no tool, builds this alone. `compensator` makes up for
    connector changes, and a process with no connectors leaves it out.
    """

    log: EventLog
    ledger: EffectLedger
    blobs: BlobStore
    clock: Clock
    undoer: Undoer
    compensator: Compensator | None = None


def undo_deps(deps: Deps) -> UndoDeps | None:
    """Give the loop's parts an undo uses, or None in a process with no undoer."""
    if deps.undoer is None:
        return None
    return UndoDeps(
        deps.log, deps.ledger, deps.blobs, deps.clock, deps.undoer, deps.compensator
    )


@dataclass(frozen=True, slots=True)
class _Write:
    """One `put_back` of an item: the path's change, the side it is on, what it is made.

    `sides` are the two sides of the path's change in the plan. For a
    folder the item only writes in, both are its saved mode. A write on
    the way, the owner's bits added to a folder or a folder made with
    them, has `close_to`: what the path is given again when the item stops
    before its end. Every other write has None there, and so does one
    whose target is the path's "before", since that write puts it back.
    """

    sides: PathChange
    after: Entry | None
    target: Entry | None
    close_to: Entry | None = None

    @property
    def path(self) -> str:
        return self.sides.path


async def save_undo(
    events: Sequence[Event], plan: UndoPlan, deps: UndoDeps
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
    refused = undo_refusal(view)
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
            # How many actions it covers, so the owner link can show the
            # undo without reading the plan's blob.
            "planned": len(plan.items),
        },
        at=utc_text(deps.clock.now()),
    )
    return await deps.log.append(plan.session_id, (planned,), view.last_seq)


def undo_refusal(view: RunView) -> str | None:
    """Say why the session cannot be undone now, or None when it can."""
    if view.pending_undo is not None:
        return "An earlier undo of this session is not finished yet."
    if view.run_id is None:
        return None
    if view.open_requests:
        return (
            f"Run {view.run_number} of this session is still open. Answer its"
            " question or stop it, then undo."
        )
    return "This session has a run working. Wait for it to end, or stop it, then undo."


async def finish_undo(
    session_id: str, view: RunView, pending: PendingUndo, deps: Deps
) -> Failure | None:
    """Carry the pending undo out, as one pass of the loop does.

    A process with no undoer is `needs_user`, and writes nothing.
    """
    undo = undo_deps(deps)
    if undo is None:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"This process cannot put files back, so the undo of session"
            f" {session_id} waits for one that can.",
            source=_SOURCE,
        )
    return await carry_out(session_id, view, pending, undo)


async def carry_out(
    session_id: str, view: RunView, pending: PendingUndo, deps: UndoDeps
) -> Failure | None:
    """Carry each "will undo" item of the saved plan out, then save `effects_undone`.

    The plan is read from its blob, never worked out again. An item an
    earlier pass finished is not written again, and one whose row was
    begun is settled by reading its paths. A `Failure` stops the pass with
    nothing more written, and the next pass carries on the same plan.
    """
    data = await deps.blobs.get(pending.plan)
    if isinstance(data, Failure):
        return data
    plan = saved_plan(data)
    items = [item for item in plan.items if item.heading == "will_undo"]
    ends: list[EffectResult] = []
    # The paths of newer items that stopped. An older item's plan saw them
    # as those items would leave them, so it does not write where they are.
    held: set[str] = set()
    for place, item in enumerate(items):
        end = await _carried_out(
            session_id, pending, place, item, frozenset(held), deps
        )
        if isinstance(end, Failure):
            return end
        if end.outcome == "failed":
            held.update(change.path for change in item.paths)
        ends.append(end)
    undone = _undone(plan, pending, items, ends, utc_text(deps.clock.now()))
    saved = await deps.log.append(session_id, (undone,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


async def _carried_out(
    session_id: str,
    pending: PendingUndo,
    place: int,
    item: UndoItem,
    held: frozenset[str],
    deps: UndoDeps,
) -> EffectResult | Failure:
    """Begin the item's row, put its paths back if it is not finished, and mark it.

    `held` are the paths of newer items that stopped, which stop this one
    before it writes when it shares one.
    """
    if item.compensate is not None:
        return await _made_up_for(session_id, pending, place, item, deps)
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
    return await _ended(
        item, begun, await _settled_if_open(item, begun, held, deps), deps
    )


async def _settled_if_open(
    item: UndoItem, begun: Begun, held: frozenset[str], deps: UndoDeps
) -> EffectResult | Failure | None:
    # None keeps the row as it ended in an earlier pass.
    if begun.effect.state != "intended":
        return None
    return await _settled(item, begun, held, deps.undoer)


async def _made_up_for(
    session_id: str, pending: PendingUndo, place: int, item: UndoItem, deps: UndoDeps
) -> EffectResult | Failure:
    """Begin the item's row, make its one call unless a pass began it, and mark it.

    A row an earlier pass left `intended` may have sent its call before a
    kill, so it ends failed with its outcome not known, and nothing is
    sent. The effect stays not undone, and a later undo says the call may
    run twice before your yes. A process with no connectors ends the row
    failed with nothing sent, so the plan still ends and the service never
    waits on a server it cannot reach.
    """
    recipe = cast(JsonObject, item.compensate)
    begun = await deps.ledger.begin(
        _compensating(_action(session_id, pending, place, item), recipe), None, None
    )
    if isinstance(begun, Failure):
        return begun
    end: EffectResult | Failure | None = None
    if begun.effect.state == "intended" and not begun.is_new:
        end = _may_have_run(_stopped(item.target, NOT_KNOWN, [], []))
    elif begun.effect.state == "intended" and deps.compensator is None:
        end = _stopped(item.target, NO_CONNECTORS, [], [])
    elif begun.effect.state == "intended":
        compensator = cast(Compensator, deps.compensator)
        end = _compensation_end(item, await compensator.compensate(recipe))
    return await _ended(item, begun, end, deps)


def _compensating(action: Action, recipe: JsonObject) -> Action:
    # The call reaches a server outside this Mac, which others may see, but for a
    # skill, a job, a check or a page of ours.
    leaves = recipe["server"] not in (OWN_SERVER, CHECKS_SERVER, OWN_PAGES_SERVER)
    return replace(
        action,
        action_class="compensable",
        target=f"{recipe['server']}/{recipe['tool']}",
        outward=leaves,
        seen_by_others=leaves,
    )


def _compensation_end(item: UndoItem, got: Compensated | Failure) -> EffectResult:
    """Give how the undo's row ends from the server's answer to its call.

    A server that says the call failed may have done part of it, as for
    any change, so a later undo is told the call may run twice. So is one
    after a failure that may have reached the server.
    """
    if isinstance(got, Compensated) and not got.is_error:
        return EffectResult("done", {"said": got.text[:_SAID_CHARS]})
    if isinstance(got, Compensated):
        return _may_have_run(_stopped(item.target, got.text[:_SAID_CHARS], [], []))
    ended = _stopped(item.target, got.message, [], [])
    return _may_have_run(ended) if got.effect == "unknown" else ended


def _may_have_run(end: EffectResult) -> EffectResult:
    return replace(end, output={**end.output, MAY_HAVE_RUN: True})


async def _ended(
    item: UndoItem, begun: Begun, end: EffectResult | Failure | None, deps: UndoDeps
) -> EffectResult | Failure:
    """Finish the item's row with `end`, or keep how it ended, then mark its effect.

    `end` is None for a row an earlier pass finished.
    """
    row = begun.effect
    if isinstance(end, Failure):
        return end
    if end is None:
        end = row.result
    else:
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
        seen_by_others=False,
    )


async def _settled(
    item: UndoItem, row: Begun, held: frozenset[str], undoer: Undoer
) -> EffectResult | Failure:
    """Give how the item's `intended` row ends: stopped by a newer item, or put back."""
    shared = next((path for path in _item_paths(item) if path in held), None)
    if shared is not None:
        return _stopped(shared, NEWER_NOT_UNDONE, [], [])
    found = {path: await undoer.entry_of(path) for path in _item_paths(item)}
    # A row this pass began has nothing of the item written yet, so a
    # folder it finds open was opened by you, and a stop leaves it so.
    untouched = found if row.is_new else {}
    return await _put_item_back(item, found, untouched, undoer)


def _item_paths(item: UndoItem) -> list[str]:
    return [c.path for c in item.paths] + [f.path for f in item.folders]


async def _put_item_back(
    item: UndoItem,
    found: dict[str, Entry | None],
    untouched: dict[str, Entry | None],
    undoer: Undoer,
) -> EffectResult | Failure:
    """Write the item's paths unless they were `found` back, or changed."""
    done = EffectResult("done", {"paths": len(item.paths)})
    back = all(entries_match(found[c.path], c.before) for c in item.paths) and all(
        entries_match(found[f.path], _folder(f.mode)) for f in item.folders
    )
    if back:
        # The writes of an earlier pass all happened before a kill.
        return done
    misfit = _first_misfit(item, found)
    if misfit is not None:
        # A pass killed part way may have opened folders before this.
        return await _closed_up(item, misfit, CHANGED_AFTER_PLAN, untouched, undoer)
    for write in _writes(item):
        why = await _put(write, undoer)
        if isinstance(why, Failure):
            return why
        if why is not None:
            return await _closed_up(item, write.path, why, untouched, undoer)
    return done


async def _closed_up(
    item: UndoItem,
    stopped_at: str,
    why: str,
    untouched: dict[str, Entry | None],
    undoer: Undoer,
) -> EffectResult | Failure:
    """Give each folder opened on the way what it was, then say where the item stopped.

    An item that stops part way would otherwise leave a read-only folder
    open to every write, which neither side of the plan has. Each write on
    the way is closed, newest first, whichever pass made it, but for one
    whose path was `untouched` and already open as the write leaves it: you
    opened that one. A folder not open as its write left it is not
    touched. One whose close is refused is named under `left_open`, so you
    can see it. `put_back` is read from the folder: each of the item's
    paths now in its "before", whoever put it there, earlier passes too.
    """
    left_open: list[str] = []
    for write in reversed(_writes(item)):
        if write.close_to is None:
            continue
        if write.path in untouched and entries_match(
            untouched[write.path], write.target
        ):
            continue
        outcome = await undoer.put_back(write.path, write.target, write.close_to)
        if isinstance(outcome, Failure):
            return outcome
        if outcome.outcome == "failed":
            left_open.append(write.path)
    put = [
        change.path
        for change in item.paths
        if entries_match(await undoer.entry_of(change.path), change.before)
    ]
    return _stopped(stopped_at, why, put, left_open)


def _first_misfit(item: UndoItem, found: dict[str, Entry | None]) -> str | None:
    """Give the first path that is neither side of its change, nor on the way."""
    for change in item.paths:
        if not on_the_way(found[change.path], change.after, change.before):
            return change.path
    for folder in item.folders:
        if not now_matches(found[folder.path], _folder(folder.mode)):
            return folder.path
    return None


async def _put(write: _Write, undoer: Undoer) -> str | None | Failure:
    """Make the write, and say why the item stops at it, or None when it goes on."""
    outcome = await undoer.put_back(write.path, write.after, write.target)
    if isinstance(outcome, Failure):
        return outcome
    if outcome.outcome == "changed_since" and write.close_to is not None:
        return await _carried_on(write, undoer)
    return _why_stopped(outcome)


async def _carried_on(write: _Write, undoer: Undoer) -> str | None | Failure:
    """Carry a write on the way on from where an earlier pass left its path.

    A pass killed part way can leave the path closed again, by its own
    last mode or by the close-up of a stop. It is opened again, and its
    last write closes it. It can also leave the path between the sides of
    its change, as a folder removed before the file in its place was made.
    The path's last write carries it on from there, and that write stops
    the item if the path is not on the way.
    """
    now = await undoer.entry_of(write.path)
    if entries_match(now, write.close_to):
        opened = await undoer.put_back(write.path, write.close_to, write.target)
        return opened if isinstance(opened, Failure) else _why_stopped(opened)
    sides = write.sides
    moving = on_the_way(now, sides.after, sides.before)
    return None if moving else CHANGED_WHILE_PUT_BACK


def _why_stopped(outcome: PutBack) -> str | None:
    """Say why the item stops at a write with this outcome, or None when it goes on."""
    match outcome.outcome:
        case "done" | "already":
            return None
        case "failed":
            return outcome.why or "the system refused the write"
        case "changed_since":
            return CHANGED_WHILE_PUT_BACK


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
    writes: list[_Write] = []
    for f in item.folders:
        mode = _folder(f.mode)
        writes.append(
            _opening(PathChange(f.path, mode, mode), mode, _owned(mode), mode)
        )
    for change in item.paths:
        if change.path in written_in and _is_folder(change.after):
            after = cast(Entry, change.after)
            writes.append(_opening(change, after, _owned(after), after))
    return writes


def _opening(
    sides: PathChange, after: Entry | None, target: Entry, back: Entry
) -> _Write:
    """Give a write on the way, which is closed to `back` when the item stops."""
    puts_back = entries_match(target, sides.before)
    return _Write(sides, after, target, None if puts_back else back)


def _removals(item: UndoItem) -> list[_Write]:
    return [
        _Write(change, change.after, None)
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
            writes.append(_Write(change, change.after, before))
        elif not _is_folder(change.after):
            # Made with the owner's bits, and given its own mode last.
            writes.append(_opening(change, change.after, _owned(before), before))
    return writes


def _last_modes(item: UndoItem) -> list[_Write]:
    writes = [
        _Write(change, change.after, change.before)
        for change in item.paths
        if _is_folder(change.before)
    ]
    for f in item.folders:
        mode = _folder(f.mode)
        writes.append(_Write(PathChange(f.path, mode, mode), _owned(mode), mode))
    return writes


def _stopped(
    path: str, why: str, put: Sequence[str], left_open: Sequence[str]
) -> EffectResult:
    return EffectResult(
        "failed",
        {
            "stopped_at": path,
            "why": why,
            "put_back": list(put),
            "left_open": list(left_open),
        },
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
