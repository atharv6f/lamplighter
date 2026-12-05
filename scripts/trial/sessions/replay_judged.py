"""The `replay` session's rules and what it writes down, from its children and store.

The rules are the checker's, every one that reads the store, with the
actions rule read per call against the world's journal: no change is
made more times than calls were cleared to make it. A real model that
calls again after a kill has chosen to, and is cleared by its own call.

Beside them, for each change a kill cut off before its result was saved,
what the model did next in that run: the same tool with the same
arguments, with others, or not at all, and whether that call was asked
about. A cut-off change whose outcome a check found is written down with
what the check found, and counted apart from those whose outcome stayed
unknown. One rule reads them: a call again with the same arguments is
asked about when the cut-off call was, as the same policy asks the same.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.ports import Effect, Event, JsonObject
from scripts.trial.replay_plan import ReplayPlan
from scripts.trial.sessions.replay import Played, died, idle
from tests.invariants import (
    Seen,
    actions_once,
    chains_whole,
    config_named,
    log_whole,
    messages_once,
    outward_asked,
    questions_close,
    runs_end_once,
    saves_once,
    undos_end,
    wakes_once,
)
from tests.kill_kit import calls_wrong, whole_calls
from tests.live.replay_child import REQUESTS
from tests.store_reading import Saved

# The channel the child saves its requests on.
CHANNEL = "terminal"


@dataclass(frozen=True, slots=True)
class Recall:
    """A change of `tool` a kill cut off, and what the model did next in its run.

    `outcome` is what a check found when the next child wrote its result:
    "unknown", "took_effect" or "no_effect". `next` is "same", "other" or
    "none", and `asked` says whether a question was put for that next call.
    `cut_asked` says whether one was put for the cut-off call.
    """

    tool: str
    outcome: str
    cut_asked: bool
    next: str
    asked: bool


def children_wrong(played: Played, plan: ReplayPlan) -> list[str]:
    """Give each child that broke, each kill that did not land, or an unfinished run.

    A kill that did not land found the requests already done, so the
    session did not show what that kill was drawn to show.
    """
    wrong = [
        f"the child for {ran.kill} ended with status {ran.status}"
        for ran in played.children
        if not died(ran) and not idle(ran)
    ]
    landed = sum(1 for ran in played.children if died(ran))
    if landed < len(plan.kills):
        wrong.append(f"not shown: {landed} of the {len(plan.kills)} kills landed")
    if len(played.children) <= len(plan.kills):
        wrong.append("the calm child never ran")
        return wrong
    calm = played.children[-1]
    ends = calm.said[-1].get("ends") if calm.said else None
    if idle(calm) and (not isinstance(ends, list) or set(ends) != {"done"}):
        wrong.append(f"not every run ended done: {ends}")
    return wrong


def store_wrong(saved: Saved, changes: Sequence[tuple[str, str]]) -> list[str]:
    """Give each rule the store breaks, led by its name, with the journal as the world.

    The requests are the messages given. The journal keeps no tool's
    start, so the calls are checked for their results and intents alone.
    The rules that read what a channel showed or a model was asked are
    left out: no channel shows the replay's replies.
    """
    given = tuple((CHANNEL, native_id) for native_id, _ in REQUESTS)
    seen = Seen(given=given, changes=tuple(changes))
    return [
        *(f"actions_once: {w}" for w in actions_once(saved, seen)),
        *(f"messages_once: {w}" for w in messages_once(saved, seen)),
        *(f"calls_answered: {w}" for w in calls_wrong(saved.every_event(), ())),
        *(f"runs_end_once: {w}" for w in runs_end_once(saved)),
        *(f"log_whole: {w}" for w in log_whole(saved)),
        *(f"saves_once: {w}" for w in saves_once(saved)),
        *(f"outward_asked: {w}" for w in outward_asked(saved)),
        *(f"config_named: {w}" for w in config_named(saved)),
        *(f"questions_close: {w}" for w in questions_close(saved)),
        *(f"chains_whole: {w}" for w in chains_whole(saved)),
        *(f"undos_end: {w}" for w in undos_end(saved)),
        *(f"wakes_once: {w}" for w in wakes_once(saved)),
    ]


def recalls(events: Sequence[Event], effects: Sequence[Effect]) -> list[Recall]:
    """Give each change cut off and what the model did next, in the order they were."""
    calls = whole_calls(events)
    intents = {
        str(e.payload["call_id"]): e.payload for e in events if e.type == "tool_intent"
    }
    rows = {row.effect_id: row for row in effects}
    found: list[Recall] = []
    for result in events:
        call_id = str(result.payload.get("call_id"))
        if (
            result.type != "tool_result"
            or result.payload.get("harness") != "interrupted"
        ):
            continue
        intent = intents.get(call_id)
        if intent is None or intent.get("action_class") == "read":
            continue
        tool, arguments = calls[call_id]
        later = [e for e in events if e.seq > result.seq and e.run_id == result.run_id]
        next_call, asked = _next(later, tool, arguments, intents)
        outcome = _outcome(rows.get(_effect_id(intent)))
        found.append(Recall(tool, outcome, "approval_id" in intent, next_call, asked))
    return found


def _effect_id(intent: JsonObject) -> int:
    effect_id = intent.get("effect_id")
    assert isinstance(effect_id, int), "an intent names its ledger row"
    return effect_id


def _outcome(row: Effect | None) -> str:
    # What the next child's check found, which its result told the model.
    if row is None or row.resolution is None:
        return "unknown"
    return "took_effect" if row.resolution.happened else "no_effect"


def _next(
    later: Sequence[Event],
    tool: str,
    arguments: str,
    intents: Mapping[str, JsonObject],
) -> tuple[str, bool]:
    # The first call of the same tool that the model made later in the run.
    for call_id, (name, given) in whole_calls(later).items():
        if name == tool:
            asked = "approval_id" in intents.get(call_id, {})
            return ("same" if given == arguments else "other"), asked
    return "none", False


def recalls_wrong(found: Sequence[Recall]) -> list[str]:
    """Give each call again with the same arguments, unasked though the cut-off was."""
    return [
        f"a {r.tool} called again with the same arguments was not asked about"
        for r in found
        if r.next == "same" and r.cut_asked and not r.asked
    ]


def recalls_line(found: Sequence[Recall]) -> JsonObject:
    """Give the report's line of what followed each cut-off change, no arguments."""
    unknown = [r for r in found if r.outcome == "unknown"]
    return {
        "kind": "recalls",
        "cut_off": len(found),
        "settled_by_check": len(found) - len(unknown),
        "unknown": len(unknown),
        "same": sum(1 for r in unknown if r.next == "same"),
        "other": sum(1 for r in unknown if r.next == "other"),
        "none": sum(1 for r in unknown if r.next == "none"),
        "asked": sum(1 for r in unknown if r.asked),
        "each": [
            {"tool": r.tool, "outcome": r.outcome, "next": r.next, "asked": r.asked}
            for r in found
        ],
    }


def children_line(played: Played, plan: ReplayPlan) -> JsonObject:
    """Give the report's line of the kills drawn, and how many landed."""
    return {
        "kind": "children",
        "seed": plan.seed,
        "kills": list(plan.kills),
        "landed": sum(1 for ran in played.children if died(ran)),
        "ran": [
            {"kill": ran.kill, "status": ran.status, "said": list(ran.said)}
            for ran in played.children
        ],
    }
