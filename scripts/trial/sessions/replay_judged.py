"""The `replay` session's rule and what it writes down, from its children and store.

The rule is the checker's, with I1 read per call: no change is made more
times than calls were cleared to make it. Beside it, for each kill that
cut a change off before its result was saved, what the model did next in
that run: the same tool with the same arguments, with others, or not at
all, and whether that call was asked about. A real model that calls
again has chosen to, and that is written down, not judged.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import Event, JsonObject
from scripts.trial.replay_plan import ReplayPlan
from scripts.trial.sessions.replay import Played, died, idle
from tests.invariants import (
    Seen,
    actions_once,
    log_whole,
    outward_asked,
    questions_close,
    runs_end_once,
    saves_once,
)
from tests.kill_kit import calls_wrong, whole_calls
from tests.store_reading import Saved


@dataclass(frozen=True, slots=True)
class Recall:
    """What the model did after a change of `tool` was cut off.

    `next` is "same", "other" or "none". `asked` says whether a question
    was put for that next call.
    """

    tool: str
    next: str
    asked: bool


def children_wrong(played: Played, plan: ReplayPlan) -> list[str]:
    """Give each child that broke, and a calm child that did not finish every run."""
    wrong = [
        f"the child for {ran.kill} ended with status {ran.status}"
        for ran in played.children
        if not died(ran) and not idle(ran)
    ]
    if len(played.children) <= len(plan.kills):
        wrong.append("the calm child never ran")
        return wrong
    calm = played.children[-1]
    ends = calm.said[-1].get("ends") if calm.said else None
    if idle(calm) and (not isinstance(ends, list) or set(ends) != {"done"}):
        wrong.append(f"not every run ended done: {ends}")
    return wrong


def store_wrong(saved: Saved, changes: Sequence[tuple[str, str]]) -> list[str]:
    """Give each rule the store breaks, with the journal's changes as the world's.

    The journal keeps no tool's start, so the calls are checked for their
    results alone.
    """
    return [
        *actions_once(saved, Seen(changes=tuple(changes))),
        *calls_wrong(saved.every_event(), ()),
        *runs_end_once(saved),
        *log_whole(saved),
        *saves_once(saved),
        *outward_asked(saved),
        *questions_close(saved),
    ]


def recalls(events: Sequence[Event]) -> list[Recall]:
    """Give what the model did after each change cut off, in the order they were."""
    calls = whole_calls(events)
    intents = {
        str(e.payload["call_id"]): e.payload for e in events if e.type == "tool_intent"
    }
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
        found.append(_next(events, result, tool, arguments, intents))
    return found


def _next(
    events: Sequence[Event],
    cut: Event,
    tool: str,
    arguments: str,
    intents: dict[str, JsonObject],
) -> Recall:
    # The first call of the same tool that the model made later in the run.
    later = [e for e in events if e.seq > cut.seq and e.run_id == cut.run_id]
    for call_id, (name, given) in whole_calls(later).items():
        if name == tool:
            asked = "approval_id" in intents.get(call_id, {})
            return Recall(tool, "same" if given == arguments else "other", asked)
    return Recall(tool, "none", False)


def recalls_line(found: Sequence[Recall]) -> JsonObject:
    """Give the report's line of what followed each cut-off change, no arguments."""
    return {
        "kind": "recalls",
        "cut_off": len(found),
        "same": sum(1 for r in found if r.next == "same"),
        "other": sum(1 for r in found if r.next == "other"),
        "none": sum(1 for r in found if r.next == "none"),
        "asked": sum(1 for r in found if r.asked),
        "each": [{"tool": r.tool, "next": r.next, "asked": r.asked} for r in found],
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
