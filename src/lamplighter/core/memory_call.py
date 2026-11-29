"""Carries out one call of a memory tool: remember, recall or forget.

The store's work is not raced against a stop or the run's time, as a
tool's is: a cancel could fall between two writes of a correction. A stop
already known keeps the work from starting, as the next move keeps a
call from starting once the run's time is up. Once started, the work
runs to its end, and a stop that comes during it is seen after the
result is saved. Every value the work writes is worked out from the
reply's time and the saved log, so a call run again after a kill writes
the same values and finds the writes the first run made.
"""

import dataclasses
from collections.abc import Callable
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.event_types import MEMORY_CANDIDATE, TOOL_INTENT, TOOL_RESULT
from lamplighter.core.memory_gate import Candidate, Decision, gate
from lamplighter.core.memory_moves import confirmed, forgotten, retired
from lamplighter.core.memory_replies import (
    FORGET_TEXT,
    not_in_use_text,
    recall_text,
    remember_text,
)
from lamplighter.core.memory_settings import MemorySettings
from lamplighter.core.memory_text import hidden_character
from lamplighter.core.memory_tools import DEFAULT_RECALL, RECALL, REMEMBER
from lamplighter.core.observers import ToolCallEnded, ToolCallStarted, notify
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.tool_step import harness_result, warned_if_repeated
from lamplighter.core.your_words import tainted_at
from lamplighter.ports import (
    Failure,
    FailureKind,
    JsonObject,
    JsonValue,
    MemoryItem,
    NewEvent,
    ToolEntry,
    ToolResultPart,
    event_id_for,
    from_stored,
    in_use,
    utc_text,
    visible,
)

# What a candidate's text or quote is saved as in the log when it looks
# like a secret, so the log holds no second copy of it.
WITHHELD = "[withheld]"


@dataclass(frozen=True, slots=True)
class _Done:
    """What one memory call gave: its text, and what the log keeps of it.

    `memory` is the result's own field for the tool. `tainted` marks a
    result that shows outside text. `candidate` is the `memory_candidate`
    payload of a `remember` the gate decided, saved before the result.
    """

    text: str
    is_error: bool
    memory: JsonObject
    tainted: bool = False
    candidate: JsonObject | None = None


@dataclass(frozen=True, slots=True)
class _Call:
    """Everything the work of one call reads, worked out once."""

    session_id: str
    call: OpenCall
    arguments: JsonObject
    private: bool
    tainted: bool
    settings: MemorySettings
    deps: Deps


async def run_memory_call(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    decision: JsonObject,
) -> Failure | None:
    """Save `tool_intent`, do the memory tool's work, and save its result.

    The intent carries `decision`, as every call's does, so an approved
    call is never run again after a kill. The result of a `remember` the
    gate decided is saved in one batch with its `memory_candidate`. A
    failure to read or write the store is the call's result, not the
    pass's: the work is done again only if the call runs again.
    """
    part = call.call
    if part.arguments is None or spec.memory is None:
        raise ValueError("a memory call runs only with memory on, on parsed arguments")
    intent = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_INTENT,
        {
            "call_id": part.id,
            "name": part.name,
            "action_class": entry.action_class,
            "outward": entry.outward,
            **decision,
        },
        cause=call.reply_id,
    )
    intent_seq = await deps.log.append(session_id, (intent,), view.last_seq)
    if isinstance(intent_seq, Failure):
        return intent_seq
    run_id = open_run_id(view)
    started = ToolCallStarted(session_id, run_id, view.step, part)
    await notify(deps.observers.before_tool, started, deps.clock)
    start = deps.clock.monotonic()
    ran = not deps.running.signal_for(session_id).known()
    if ran:
        private = spec.private or view.session_private
        tainted = tainted_at(view.tainted_from, call.reply_seq)
        work = _Call(
            session_id, call, part.arguments, private, tainted, spec.memory, deps
        )
        done = await _work(view, work)
        payload = _payload(view, call, done)
    else:
        payload = harness_result(call, "not_run", harness_texts.not_run(part.name))
        done = None
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    at = utc_text(deps.clock.now())
    cause = event_id_for(session_id, intent_seq)
    batch: list[NewEvent] = []
    if done is not None and done.candidate is not None:
        batch.append(in_run(view, at, MEMORY_CANDIDATE, done.candidate, cause=cause))
    batch.append(
        in_run(
            view,
            at,
            TOOL_RESULT,
            payload,
            cause=cause,
            duration_ms=duration_ms if ran else None,
        )
    )
    saved = await deps.log.append(session_id, batch, intent_seq)
    if isinstance(saved, Failure):
        return saved
    if ran:
        part_result = from_stored(ToolResultPart, payload)
        ended = ToolCallEnded(
            session_id, run_id, view.step, part, part_result, duration_ms
        )
        await notify(deps.observers.after_tool, ended, deps.clock)
    return None


async def _work(view: RunView, work: _Call) -> _Done:
    name = work.call.call.name
    if name == REMEMBER:
        return await _remember(view, work)
    if name == RECALL:
        return await _recall(work)
    return await _forget(work)


def _payload(view: RunView, call: OpenCall, done: _Done) -> JsonObject:
    payload: dict[str, JsonValue] = {
        "call_id": call.call.id,
        "is_error": done.is_error,
        "text": warned_if_repeated(view, call, done.text),
        "memory": done.memory,
    }
    if done.tainted:
        # The text is in the wrapper for outside text, as a tool's outside
        # result is, so the trace marks it the same way.
        payload["outside"] = True
        payload["tainted"] = True
    return payload


async def _remember(view: RunView, work: _Call) -> _Done:
    made = _candidate(view, work)
    not_saved: JsonObject = {"item_id": None, "outcome": "not_saved"}
    stored = await work.deps.memory.items()
    if isinstance(stored, Failure):
        text = f"Not saved: memory could not be read ({stored.kind})."
        return _Done(text, True, not_saved)
    decided = gate(made, stored.items, work.deps.looks_secret)
    if _is_new(decided) and decided.item is not None:
        failed = await _put(decided.item, work.deps)
        if failed is not None:
            return failed
    # The result and the candidate say what was written, not what the gate
    # asked for: a move passed over or not reached is left out.
    done = await _moves(decided, stored.items, made.at, work.deps)
    item_id = decided.item.id if decided.item is not None else None
    text = remember_text(done.decision, made.replaces, made.max_per_run)
    if done.unfinished is not None:
        text += (
            f" Memory could not finish its other changes ({done.unfinished})."
            " lamplighter memory check finishes them."
        )
    memory: JsonObject = {"item_id": item_id, "outcome": decided.outcome}
    candidate = _candidate_payload(made, work, done.decision)
    return _Done(text, False, memory, candidate=candidate)


def _candidate(view: RunView, work: _Call) -> Candidate:
    arguments = work.arguments
    return Candidate(
        text=_given(arguments, "text") or "",
        type=_given(arguments, "type") or "",
        quote=_given(arguments, "quote"),
        replaces=_given(arguments, "replaces"),
        proposed_by="agent",
        session_id=work.session_id,
        reply_seq=work.call.reply_seq,
        call_index=work.call.place,
        tainted=work.tainted,
        private=work.private,
        sees_private=work.private,
        your_words=view.your_words,
        run_count=view.memory_count,
        max_per_run=work.settings.max_per_run,
        at=work.call.reply_at,
    )


def _is_new(decision: Decision) -> bool:
    return decision.outcome != "rejected" and decision.reason != "already_saved"


async def _put(item: MemoryItem, deps: Deps) -> _Done | None:
    """Save the decided item, and give the call's result if that failed."""
    put = await deps.memory.put(item)
    if not isinstance(put, Failure):
        return None
    not_saved: JsonObject = {"item_id": None, "outcome": "not_saved"}
    if put.kind == "conflict":
        text = "Not saved: an item with the same id holds other text."
        return _Done(text, True, not_saved)
    if put.effect == "unknown":
        # The file may have landed, so the result names it.
        text = (
            f"Memory may or may not hold it: the write failed part way"
            f" ({put.kind}). lamplighter memory list --all shows {item.id} if it"
            " was saved."
        )
        return _Done(text, True, {"item_id": item.id, "outcome": "unknown"})
    text = f"Not saved: memory could not be written ({put.kind})."
    return _Done(text, True, not_saved)


@dataclass(frozen=True, slots=True)
class _Moved:
    """The decision as carried out, and the kind of failure that stopped it."""

    decision: Decision
    unfinished: FailureKind | None


async def _moves(
    decision: Decision, stored: tuple[MemoryItem, ...], at: str, deps: Deps
) -> _Moved:
    """Make the retirements and the confirm the decision names, in order.

    A conflict is passed over: you changed that item in between, by a
    command, and your change stands. Any other failure stops the moves, and
    `check` finishes the retirements left.
    """
    by_id = {each.id: each for each in stored}
    moves: list[tuple[MemoryItem, MemoryItem]] = []
    if decision.item is not None:
        new_id = decision.item.id
        moves += [
            (by_id[old], retired(by_id[old], new_id, at)) for old in decision.replace
        ]
    if decision.confirm is not None:
        twin = by_id[decision.confirm]
        moves.append((twin, confirmed(twin, at)))
    made: list[str] = []
    unfinished: FailureKind | None = None
    for before, after in moves:
        changed = await deps.memory.change(before, after)
        if changed is None:
            made.append(before.id)
        elif changed.kind != "conflict":
            unfinished = changed.kind
            break
    done = dataclasses.replace(
        decision,
        replace=tuple(old for old in decision.replace if old in made),
        confirm=decision.confirm if decision.confirm in made else None,
    )
    return _Moved(done, unfinished)


def _candidate_payload(made: Candidate, work: _Call, decision: Decision) -> JsonObject:
    looks_secret = work.deps.looks_secret
    secret = looks_secret(made.text) or (
        made.quote is not None and looks_secret(made.quote)
    )
    return {
        "reply_seq": made.reply_seq,
        "call_index": made.call_index,
        "call_id": work.call.call.id,
        "text": WITHHELD if secret else made.text,
        "type": made.type,
        "quote": WITHHELD if secret and made.quote is not None else made.quote,
        "replaces": made.replaces,
        "tainted": made.tainted,
        "private": made.private,
        "outcome": decision.outcome,
        "reason": decision.reason,
        # The gate names an item for a refusal only for a duplicate or one
        # saved before, which is when the log names it too.
        "item_id": decision.item.id if decision.item is not None else None,
        "replaced": list(decision.replace),
        "confirmed": decision.confirm,
    }


async def _recall(work: _Call) -> _Done:
    query = _given(work.arguments, "query") or ""
    k = work.arguments.get("k")
    wanted = k if type(k) is int else min(DEFAULT_RECALL, work.settings.recall_max)
    found = await work.deps.memory.recall(query, wanted, work.private)
    if isinstance(found, Failure):
        text = f"Memory could not be searched ({found.kind})."
        return _Done(text, True, {"item_ids": []})
    memory: JsonObject = {"item_ids": [item.id for item in found]}
    tainted = any(item.tainted for item in found)
    return _Done(recall_text(found), False, memory, tainted=tainted)


async def _forget(work: _Call) -> _Done:
    item_id = _given(work.arguments, "id") or ""
    why = _given(work.arguments, "reason") or ""
    untouched: JsonObject = {"item_id": item_id, "forgot": False, "changed": False}

    def refused(text: str) -> _Done:
        return _Done(text, True, untouched)

    if work.tainted:
        return refused(
            "Not forgotten: this session has read text from outside this Mac, so"
            " it cannot change memory. The person can run lamplighter memory"
            f" forget {item_id}."
        )
    problem = _reason_problem(why, work.deps.looks_secret)
    if problem is not None:
        return refused(problem)
    stored = await work.deps.memory.items()
    if isinstance(stored, Failure):
        return refused(f"Not forgotten: memory could not be read ({stored.kind}).")
    items = stored.items
    found = next(
        (item for item in items if item.id == item_id and visible(item, work.private)),
        None,
    )
    if found is None:
        return refused(f"No memory has the id {item_id}.")
    if found.status == "forgotten":
        return _Done(
            FORGET_TEXT.format(id=item_id), False, {**untouched, "forgot": True}
        )
    usable = found.status == "quarantined" or in_use(found, items, work.private)
    if not usable:
        status = "replaced" if found.status == "active" else found.status
        return refused(not_in_use_text(item_id, status))
    after = forgotten(found, why, work.call.reply_at)
    changed = await work.deps.memory.change(found, after)
    if isinstance(changed, Failure):
        if changed.kind == "conflict":
            return refused(
                f"Not forgotten: {item_id} changed while this ran. Look it up again"
                " with recall."
            )
        return refused(f"Not forgotten: memory could not be written ({changed.kind}).")
    memory: JsonObject = {"item_id": item_id, "forgot": True, "changed": True}
    return _Done(FORGET_TEXT.format(id=item_id), False, memory)


def _reason_problem(why: str, looks_secret: Callable[[str], str | None]) -> str | None:
    hidden = hidden_character(why)
    if hidden is not None:
        return (
            "Not forgotten: the reason holds a character that cannot be seen"
            f" ({hidden})."
        )
    rule = looks_secret(why)
    if rule is not None:
        return f"Not forgotten: the reason looks like a secret ({rule})."
    return None


def _given(arguments: JsonObject, name: str) -> str | None:
    # The schema check has passed, so a field given is a string.
    value = arguments.get(name)
    return value if isinstance(value, str) else None
