"""Carries out one read, or answers a call in the harness's own words.

Every result a tool gave passes through `tool_payload`: the one cut of a
text that is too long, with its whole text saved as a blob first, and the
wrapper around text from outside this machine.
"""

import json
from collections.abc import Callable

from lamplighter.core import harness_texts
from lamplighter.core.action import action_hash
from lamplighter.core.arguments_check import problems
from lamplighter.core.connector_grant import (
    is_connector_name,
    open_name,
    server_of,
)
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.harness_texts import HarnessKind, with_repeat_warning
from lamplighter.core.interruptible import CutShort, Finished, NotStarted, interruptible
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY, time_left_ms
from lamplighter.core.observers import ToolCallEnded, ToolCallStarted, notify
from lamplighter.core.repeat_rule import deserves_warning
from lamplighter.core.result_fit import fit
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.session_images import with_image_file
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    ServerQuestion,
    ToolEntry,
    ToolResult,
    ToolResultPart,
    ToolSpec,
    event_id_for,
    from_stored,
    output_id,
    question_hash,
    to_plain,
    utc_text,
)

# The media type of the whole text of a result that was cut.
SAVED_TEXT = "text/plain; charset=utf-8"


async def run_call(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    decision: JsonObject,
) -> Failure | None:
    """Save `tool_intent`, run the tool, and save its result.

    The intent is saved first and carries the tool's class, its target,
    whether it is outward and seen by others, and `decision`, the fields of
    the decision that let it run, so after a kill a read may be run once more on that
    same decision and anything else is never run again. A stop that is
    already known keeps the tool from starting. A stop, or the end of the
    run's time, cuts a running tool short. A tool that ends with a result
    inside the cancel bound has that result saved. A decision that holds
    `confirmed`, your yes to a server's question, gives it to the tool.
    """
    part = call.call
    if part.arguments is None:
        raise ValueError("a call whose arguments did not parse is never run")
    intent = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_INTENT,
        {
            "call_id": part.id,
            "name": part.name,
            "action_class": entry.action_class,
            # What the policy read, saved so the account of what left this
            # Mac says where a read went.
            "target": deps.tools.target(part.name, part.arguments),
            "outward": entry.outward,
            "seen_by_others": entry.seen_by_others,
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
    raced = await interruptible(
        deps.tools.call(
            part.name,
            with_image_file(part.name, part.arguments, view.images),
            confirmed_of(decision),
        ),
        deps.running.signal_for(session_id),
        deps.clock,
        allowance_s=time_left_ms(view, spec) / 1000,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    match raced:
        case NotStarted():
            payload = harness_result(call, "not_run", harness_texts.not_run(part.name))
        case CutShort():
            payload = _cut_short(call, raced)
        case Finished():
            payload = await tool_payload(view, call, entry, raced.value, deps)
    ran = not isinstance(raced, NotStarted)
    result = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_RESULT,
        payload,
        cause=event_id_for(session_id, intent_seq),
        duration_ms=duration_ms if ran else None,
    )
    saved = await deps.log.append(session_id, (result,), intent_seq)
    if isinstance(saved, Failure):
        return saved
    if ran:
        part_result = from_stored(ToolResultPart, payload)
        ended = ToolCallEnded(
            session_id, run_id, view.step, part, part_result, duration_ms
        )
        await notify(deps.observers.after_tool, ended, deps.clock)
    return None


async def answer_call(
    session_id: str,
    view: RunView,
    call: OpenCall,
    harness: HarnessKind,
    tools: tuple[ToolSpec, ...],
    deps: Deps,
) -> Failure | None:
    """Save the harness's own result for a call that is not run.

    The result is warned as a tool's result is, so a model that sends the
    same broken call again and again is warned and then stopped. The same
    holds for a call answered `interrupted`: the run goes on after it, and
    a run that ends a repeat must first have warned of it.
    """
    text = warned_if_repeated(view, call, _harness_text(call, harness, tools))
    result = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_RESULT,
        harness_result(call, harness, text),
        cause=call.intent_id or call.reply_id,
    )
    saved = await deps.log.append(session_id, (result,), view.last_seq)
    return saved if isinstance(saved, Failure) else None


def confirmed_of(decision: JsonObject) -> str | None:
    """Give the hash of the server's question a decision says yes to, if any."""
    confirmed = decision.get("confirmed")
    if confirmed is not None and not isinstance(confirmed, str):
        raise ValueError("a decision's confirmed hash is not a text")
    return confirmed


async def tool_payload(
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    outcome: ToolResult | ServerQuestion | Failure,
    deps: Deps,
) -> JsonObject:
    """Give the payload of the result a tool gave, cut to its entry's cap.

    A text over the cap is saved whole as a blob before the event that
    points at it. A failed save does not end the pass: the tool has run,
    so its result is written all the same, with a note that the rest is
    gone. Outside text is wrapped as one JSON object after the cut, and
    marked `outside`. A result from a tool that taints is marked `tainted`,
    whatever it says, failures included, and so is one with an image. A
    result the tool says is clean gets neither mark for its text. The
    images are saved as `images`. A `Failure` saves its kind as
    `failure_kind`, and this is the one place that writes the field. A
    `Failure` with a detail saves it too, as `failure_detail`. What a tool
    found of the tests is saved as `tests`, for the footer. A server's
    question is saved whole, for the question put to you, and the model is
    told only that the server asks.
    """
    name = call.call.name
    if isinstance(outcome, ServerQuestion):
        return _server_asks(view, call, entry, outcome, deps)
    if isinstance(outcome, Failure):
        text = harness_texts.tool_failed(name, outcome.kind, outcome.message)
        is_error = True
    else:
        text, is_error = outcome.text, outcome.is_error
    payload: dict[str, JsonValue] = {"call_id": call.call.id, "is_error": is_error}
    if isinstance(outcome, Failure):
        payload.update(_failure_fields(outcome))
    clean = isinstance(outcome, ToolResult) and outcome.clean
    shown, note = text, None
    cut = fit(text, entry.output_cap)
    if cut is not None:
        shown = cut.shown
        saved = await deps.blobs.put(text.encode("utf-8"), SAVED_TEXT)
        if isinstance(saved, Failure):
            note = harness_texts.lost_note(cut.total, cut.dropped, saved.kind)
        else:
            note = harness_texts.saved_note(cut.total, cut.dropped, output_id(saved))
            payload["full_output"] = to_plain(saved)
    if entry.outside and not clean:
        shown = outside_text(name, shown, note)
        payload["outside"] = True
    elif note is not None:
        shown = f"{shown}\n\n{note}"
    if entry.taints and not clean:
        payload["tainted"] = True
    if isinstance(outcome, ToolResult):
        payload.update(_kept_beside(outcome))
    payload["text"] = warned_if_repeated(view, call, shown)
    return payload


def _kept_beside(result: ToolResult) -> dict[str, JsonValue]:
    # What a result holds beside its text.
    fields: dict[str, JsonValue] = {}
    if result.tests is not None:
        fields["tests"] = to_plain(result.tests)
    if result.images:
        fields["images"] = [to_plain(image) for image in result.images]
        # An image from anywhere may hold words that nobody has read.
        fields["tainted"] = True
    return fields


def _failure_fields(failure: Failure) -> dict[str, JsonValue]:
    # The kind is saved as a word of its own, so a reader never has to
    # find it inside the sentence for the model.
    fields: dict[str, JsonValue] = {"failure_kind": failure.kind}
    # The detail is for logs, and this event is the call's log: without
    # it, why a server refused a call is known only by calling again.
    # The model is given only `text`, so it never sees the detail, which
    # may be another program's own words.
    if failure.detail:
        fields["failure_detail"] = failure.detail
    return fields


def _server_asks(
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    question: ServerQuestion,
    deps: Deps,
) -> JsonObject:
    # The action's hash is the one its decision looks the question up by:
    # the provider's own target, as for every call that reaches a tool.
    part = call.call
    if part.arguments is None:
        raise ValueError("a call whose arguments did not parse is never run")
    target = deps.tools.target(part.name, part.arguments)
    text = harness_texts.server_asks(part.name, question.server)
    asked = harness_result(call, "server_asks", warned_if_repeated(view, call, text))
    payload: dict[str, JsonValue] = {
        **asked,
        "server_question": {
            "server": question.server,
            "text": question.text,
            "yes": question.yes,
            "label": question.label,
            "hash": question_hash(question),
            "action_hash": action_hash(part.name, part.arguments, target),
        },
    }
    if entry.taints:
        payload["tainted"] = True
    return payload


def outside_text(name: str, shown: str, note: str | None) -> str:
    """Give text from outside this machine as the JSON object a model reads it in."""
    # The key order is fixed and the writer is named, so the size of a
    # wrapped text is known: a character outside ASCII stays itself.
    wrapper: dict[str, JsonValue] = {"from": name, "outside_text": shown}
    if note is not None:
        wrapper["note"] = note
    return json.dumps(wrapper, ensure_ascii=False)


def _cut_short(call: OpenCall, cut: CutShort) -> JsonObject:
    name = call.call.name
    if cut.reason == "stop":
        harness, text = "stopped", harness_texts.stopped(name)
    else:
        harness, text = "out_of_time", harness_texts.out_of_time(name)
    if cut.still_running:
        text = f"{text} {harness_texts.DID_NOT_STOP}"
    return harness_result(call, harness, text)


def harness_result(call: OpenCall, harness: HarnessKind, text: str) -> JsonObject:
    """Give the payload of a result the harness writes. It is always an error.

    The result of a call that a question was put for names the question.
    """
    payload: JsonObject = {
        "call_id": call.call.id,
        "text": text,
        "is_error": True,
        "harness": harness,
    }
    if call.request is not None:
        payload["approval_id"] = call.request.approval_id
    return payload


# The texts that need nothing of the call but the tool's name.
_NAMED_TEXTS: dict[HarnessKind, Callable[[str], str]] = {
    "cut_off": harness_texts.cut_off,
    "interrupted": harness_texts.interrupted,
    "stopped": harness_texts.stopped,
    "out_of_time": harness_texts.out_of_time,
    "not_run": harness_texts.not_run,
    "declined": harness_texts.declined,
    "lapsed": harness_texts.lapsed,
    "must_report": harness_texts.must_report,
}


def _harness_text(
    call: OpenCall, harness: HarnessKind, tools: tuple[ToolSpec, ...]
) -> str:
    name = call.call.name
    opens = _opened_with(name, tools)
    match harness:
        case "arguments_unparsed":
            return harness_texts.arguments_unparsed(name, call.call.parse_error or "")
        case "unknown_tool":
            if opens is not None:
                return harness_texts.unknown_account_tool(name, opens)
            return harness_texts.unknown_tool(name, [tool.name for tool in tools])
        case "over_the_most":
            return harness_texts.over_the_most(MOST_CALLS_OF_A_REPLY)
        case "arguments_invalid":
            (schema,) = [t.arguments_schema for t in tools if t.name == name]
            found = problems(schema, call.call.arguments or {})
            wrong = harness_texts.arguments_invalid(name, found)
            again = "" if opens is None else harness_texts.arguments_again(opens)
            return wrong + again
        case (
            "cut_off"
            | "interrupted"
            | "stopped"
            | "out_of_time"
            | "not_run"
            | "declined"
            | "lapsed"
            | "must_report"
        ):
            return _NAMED_TEXTS[harness](name)
        case (
            "unconfirmed"
            | "denied"
            | "expired"
            | "superseded"
            | "sub_run_cap"
            | "sub_run_no_budget"
            | "sub_run_cannot_ask"
            | "sub_run_no_change"
            | "shadow_skipped"
            | "server_asks"
        ):
            # The effect step writes the first, with the tool's own failure,
            # the approval step the next three, the ask a child may not
            # make and the rehearsal's skip, with the rule or the question,
            # a sub-run's start the cap, the budget and a review with no
            # change, with its count or the save, and the tool step a
            # server's question, with the question.
            raise ValueError(f"a call is never answered {harness} by the loop")


def _opened_with(name: str, tools: tuple[ToolSpec, ...]) -> str | None:
    # The tool that describes the tools of the account `name` is of, if the
    # model has it. Those of an account given at start are in the request.
    if not is_connector_name(name):
        return None
    opens = open_name(server_of(name))
    return opens if any(tool.name == opens for tool in tools) else None


def warned_if_repeated(view: RunView, call: OpenCall, text: str) -> str:
    """Add the repeat warning to a result's text when the call deserves it."""
    if deserves_warning(view, call.index, text):
        return with_repeat_warning(text)
    return text
