"""What the proposer is shown of one failure case: a packet, cut to fixed lengths. Pure.

The proposer is a model, and a run's messages and tool results can hold
text from outside this Mac: a page, a file someone sent, an answer from a
server. Such text never reaches the packet, and nor does anything the run
wrote after it first read some, since a reply, a call, or a file the check
then prints can copy it. Memory holds your own facts, so what the run
remembered or recalled is left out too, and so is all it wrote after a
recall or after a memory index was put before the model, for the same
reason.

What a check prints mixes the check's own words with what it found in
the run's files. After outside text or memory only its rule lines are
shown: a line that is, whole and word for word, one of the rule messages
the check's author listed. The run can print anything, a file name with
a line break in it for one, so a line it made up, or a piece of a
message, or a message run on past its end, must never pass: only a
whole listed message does. So every shown line is one the author wrote
to be shown, and the run can only choose which of them appear.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import MEMORY_SNAPSHOT, MODEL_RESPONSE, TOOL_RESULT
from lamplighter.core.failure_cases import Case, holds_outside
from lamplighter.core.memory_tools import FORGET, RECALL, REMEMBER
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import is_whole, tool_calls
from lamplighter.core.user_message import with_picked
from lamplighter.ports import (
    RUN_END,
    USER_MESSAGE,
    Event,
    JsonObject,
    JsonValue,
    TextPart,
    ToolCallPart,
    canonical_json,
    from_stored,
    saved_json,
)

MOST_PACKET_CHARS = 6_000
FIRST_MESSAGE_CHARS = 1_500
REPLY_CHARS = 500
NAME_CHARS = 64
ARGUMENTS_CHARS = 300
RESULT_CHARS = 500
CHECK_CHARS = 1_000
DETAIL_CHARS = 500
FIRST_STEPS = 10
LAST_STEPS = 20
CUT = " [cut]"
OUTSIDE = "[outside text left out]"
MEMORY = "[memory left out]"
AFTER_OUTSIDE = "[may hold outside text: left out]"
AFTER_MEMORY = "[may hold memory: left out]"
RULE_PREFIX = "Rule: "
LINES_LEFT_OUT = "[other lines left out]"
NOT_A_TOOL = "[no tool answered: name left out]"
_MEMORY_TOOLS = frozenset({REMEMBER, RECALL, FORGET})


def packet(
    case: Case,
    events: Sequence[Event],
    check_output: str | None,
    rules: Collection[str],
) -> JsonObject:
    """Give the packet of a case from its run's events and its check's output.

    `check_output` is what the check printed, as the job runner saved it,
    or None when there is none. `rules` are the check's rule messages, each
    a whole line it may print. The packet is at most
    `MOST_PACKET_CHARS` characters as canonical JSON: past it, steps are
    left out from the middle first.
    """
    run = sorted(events, key=lambda event: event.seq)
    steps, hidden = _steps(run)
    whole: JsonObject = {
        "case": case.case,
        "source": case.source,
        "failure_type": case.failure_type,
        "when": case.when,
        "config": case.config,
        "first_message": _first_message(run),
        "steps": [],
        "ended": _ended(run),
        "verdict": _verdict(check_output, hidden, rules),
    }
    return _within_limit(whole, steps)


def _cut(text: str, most: int) -> str:
    # Lengths are counted as the packet's JSON writes the text, so a
    # character written as an escape, such as a colour code in a check's
    # output, counts as all the characters it takes there.
    if _written_length(text) <= most:
        return text
    kept = length = 0
    for character in text:
        length += _written_length(character)
        if length > most:
            break
        kept += 1
    return text[:kept] + CUT


def _written_length(text: str) -> int:
    # The two quotes around a JSON string are not the text's own.
    return len(json.dumps(text, ensure_ascii=False)) - 2


def _first_message(run: Sequence[Event]) -> str | None:
    first = next((event for event in run if event.type == USER_MESSAGE), None)
    if first is None:
        return None
    if holds_outside(first):
        return OUTSIDE
    text = first.payload.get("text")
    if isinstance(text, str):
        text = with_picked(first.payload, text)
    return _cut(text, FIRST_MESSAGE_CHARS) if isinstance(text, str) else None


def _ended(run: Sequence[Event]) -> JsonObject | None:
    end = next((event for event in reversed(run) if event.type == RUN_END), None)
    if end is None:
        return None
    detail = end.payload.get("detail")
    return {
        "reason": end.payload.get("reason"),
        "detail": _cut(detail, DETAIL_CHARS) if isinstance(detail, str) else None,
    }


def _verdict(
    check_output: str | None, hidden: str | None, rules: Collection[str]
) -> JsonObject | None:
    # A check prints what it found in the files the run wrote, so after
    # outside text or a recall its output may hold either: only its rule
    # lines are shown then.
    if check_output is None:
        return None
    if hidden is None:
        return {"output": _cut(check_output, CHECK_CHARS)}
    lines = [line.strip() for line in check_output.splitlines() if line.strip()]
    listed = list(dict.fromkeys(line for line in lines if line in rules))
    if not listed:
        return {"output": hidden}
    everything = "\n".join(listed)
    if (
        all(line in rules for line in lines)
        and _written_length(everything) <= CHECK_CHARS
    ):
        return {"output": everything}
    return {"output": _whole_lines_and_note(listed)}


def _whole_lines_and_note(listed: Sequence[str]) -> str:
    # A cut inside a line would make a piece of a message, so only whole
    # lines are kept, and the note says that others were left out. Room is
    # kept for the note, so a long list of rule lines cannot push it out.
    room = CHECK_CHARS - _written_length(f"\n{LINES_LEFT_OUT}")
    kept: list[str] = []
    for line in listed:
        if _written_length("\n".join([*kept, line])) > room:
            break
        kept.append(line)
    return "\n".join([*kept, LINES_LEFT_OUT])


def _steps(run: Sequence[Event]) -> tuple[list[JsonValue], str | None]:
    # Gives the steps, and the note that hides what the run wrote from the
    # first outside text or memory on, or None when nothing was hidden.
    steps: list[JsonValue] = []
    pairs = _pairs(run)
    hidden: str | None = None
    for event in run:
        name = pairs.names.get(event.seq)
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            calls = tool_calls(reply)
            steps.append(
                _reply_step(reply, calls)
                if hidden is None
                else _hidden_reply(event.seq, calls, pairs.by_a_tool, hidden)
            )
        elif event.type == TOOL_RESULT:
            steps.append(_result_step(event, name, hidden))
        hidden = _hidden_after(event, name, hidden)
    return steps, hidden


@dataclass(frozen=True, slots=True)
class _Pairs:
    # `names` gives the name of the call each result answers, by the
    # result's seq. `by_a_tool` holds each call a tool answered, by its
    # reply's seq and its place in the reply.
    names: Mapping[int, str]
    by_a_tool: frozenset[tuple[int, int]]


def _pairs(run: Sequence[Event]) -> _Pairs:
    # A result answers the first call of its id among the calls of the
    # newest whole reply not answered yet, as the harness pairs them: an id
    # is only unique inside one reply, and may come twice even there. A
    # result the harness wrote, not a tool, is marked `harness`. A call of
    # a name no tool has gets such a result, so only a call some tool
    # answered is sure to name a tool and not to carry words in its name.
    names: dict[int, str] = {}
    by_a_tool: set[tuple[int, int]] = set()
    waiting: list[tuple[int, int, ToolCallPart]] = []
    for event in run:
        if event.type == MODEL_RESPONSE:
            reply = from_stored(Reply, event.payload)
            if is_whole(reply):
                calls = enumerate(tool_calls(reply))
                waiting = [(event.seq, place, call) for place, call in calls]
        elif event.type == TOOL_RESULT:
            call_id = event.payload.get("call_id")
            match = next((one for one in waiting if one[2].id == call_id), None)
            if match is None:
                continue
            waiting.remove(match)
            names[event.seq] = match[2].name
            if "harness" not in event.payload:
                by_a_tool.add((match[0], match[1]))
    return _Pairs(names, frozenset(by_a_tool))


def _hidden_after(event: Event, name: str | None, hidden: str | None) -> str | None:
    # Outside text is the stronger reason, so it takes the place of memory.
    if holds_outside(event):
        return AFTER_OUTSIDE
    if hidden is not None:
        return hidden
    recalled = event.type == TOOL_RESULT and name == RECALL
    # A snapshot's text is put before the model on every call of the run.
    indexed = event.type == MEMORY_SNAPSHOT and bool(event.payload.get("text"))
    return AFTER_MEMORY if recalled or indexed else None


def _reply_step(reply: Reply, calls: Sequence[ToolCallPart]) -> JsonObject:
    text = "".join(p.text for p in reply.message.parts if isinstance(p, TextPart))
    return {"reply": _cut(text, REPLY_CHARS), "calls": [_call(call) for call in calls]}


def _hidden_reply(
    seq: int,
    calls: Sequence[ToolCallPart],
    by_a_tool: Collection[tuple[int, int]],
    note: str,
) -> JsonObject:
    shown = [
        _cut(call.name, NAME_CHARS) if (seq, place) in by_a_tool else NOT_A_TOOL
        for place, call in enumerate(calls)
    ]
    return {"calls": shown, "note": note}


def _call(call: ToolCallPart) -> JsonObject:
    name = _cut(call.name, NAME_CHARS)
    if call.name in _MEMORY_TOOLS:
        return {"name": name, "arguments": MEMORY}
    # Saved as the reply was, since a model's arguments may hold a float,
    # which the canonical form refuses.
    arguments = (
        call.raw_arguments or ""
        if call.arguments is None
        else saved_json(call.arguments)
    )
    return {"name": name, "arguments": _cut(arguments, ARGUMENTS_CHARS)}


def _status(payload: JsonObject) -> JsonValue:
    # Each is one fixed word: the failure's kind when a tool failed, the
    # harness's word when it answered in a tool's place.
    for key in ("failure_kind", "harness"):
        word = payload.get(key)
        if isinstance(word, str):
            return word
    return "error" if payload.get("is_error") is True else "ok"


def _result_step(event: Event, name: str | None, hidden: str | None) -> JsonObject:
    status = _status(event.payload)
    if name in _MEMORY_TOOLS:
        return {"result": status, "note": MEMORY}
    text = event.payload.get("text")
    chars = len(text) if isinstance(text, str) else 0
    if hidden is not None:
        return {"result": status, "chars": chars, "note": hidden}
    if holds_outside(event) or not isinstance(text, str):
        return {"result": status, "chars": chars, "text": OUTSIDE}
    return {"result": status, "chars": chars, "text": _cut(text, RESULT_CHARS)}


def _within_limit(whole: JsonObject, steps: list[JsonValue]) -> JsonObject:
    # The first steps and the last, with the count of those between. Past
    # the limit, the step next to the gap goes first, from the longer side.
    # Once every step is gone the rest is well under the limit: the texts
    # are cut, a failure type is at most 40 characters by the rollout
    # ledger's rule, and the statuses and the end's reason are fixed words.
    if len(steps) > FIRST_STEPS + LAST_STEPS:
        head, tail = steps[:FIRST_STEPS], steps[-LAST_STEPS:]
    else:
        head, tail = steps[: len(steps) // 2], steps[len(steps) // 2 :]
    while True:
        left = len(steps) - len(head) - len(tail)
        gap: list[JsonValue] = [f"[{left} steps left out]"] if left else []
        found: JsonObject = {**whole, "steps": [*head, *gap, *tail]}
        if len(canonical_json(found)) <= MOST_PACKET_CHARS or not (head or tail):
            return found
        if len(tail) >= len(head):
            tail = tail[1:]
        else:
            head = head[:-1]
