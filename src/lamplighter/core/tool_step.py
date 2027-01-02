"""Carries out reads, or answers a call in the harness's own words.

Every result a tool gave passes through `tool_payload`: the one cut of a
text that is too long, with its whole text saved as a blob first, and the
wrapper around text from outside this machine.
"""

import asyncio
import json
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass, replace
from typing import Any

from lamplighter.core import harness_texts
from lamplighter.core.accounts import is_account_of, is_connector_name, server_of
from lamplighter.core.action import action_hash
from lamplighter.core.arguments_check import problems
from lamplighter.core.changed_call import CHANGED_BY_YOU, read_may_change
from lamplighter.core.connector_grant import app_it_opens, open_name, opens_account
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.harness_texts import (
    HarnessKind,
    with_refusals_note,
    with_repeat_warning,
)
from lamplighter.core.interruptible import (
    CutShort,
    Finished,
    NotStarted,
    Raced,
    interruptible,
)
from lamplighter.core.limits import MOST_CALLS_OF_A_REPLY, time_left_ms
from lamplighter.core.observers import ToolCallEnded, ToolCallStarted, notify
from lamplighter.core.refusal import was_refused
from lamplighter.core.refusal_rule import deserves_note
from lamplighter.core.repeat_rule import deserves_warning
from lamplighter.core.result_fit import fit
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import elapsed_ms, in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView, answered
from lamplighter.core.sent_out_things import with_your_yes, yes_for_own_job
from lamplighter.core.session_images import with_named_file
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    NewEvent,
    ServerQuestion,
    ToolCallPart,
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


@dataclass(frozen=True, slots=True)
class DecidedRead:
    """A read that may run: its call, its tool's entry, and what let it run.

    `decision` holds the fields of the decision, which are saved with the
    intent. One that holds `confirmed`, your yes to a server's question,
    gives it to the tool.
    """

    call: OpenCall
    entry: ToolEntry
    decision: JsonObject


async def run_reads(
    session_id: str,
    view: RunView,
    reads: Sequence[DecidedRead],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save each read's `tool_intent`, run them at the same time, and save the results.

    The intents are saved first, all in one batch. Each carries the tool's
    class, its target, whether it is outward and seen by others, and the
    decision that let it run, so after a kill a read may be run once more on
    that same decision. A stop that is already known keeps a tool from
    starting. A stop, or the end of the run's time, cuts every running tool
    short. A tool that ends with a result inside the cancel bound has that
    result saved. The results are saved in one batch too, in the order the
    model made the calls, so what it reads next never depends on which
    service answered first.
    """
    at = utc_text(deps.clock.now())
    intents = [_intent(view, read, at, deps) for read in reads]
    last_seq = await deps.log.append(session_id, intents, view.last_seq)
    if isinstance(last_seq, Failure):
        return last_seq
    run_id = open_run_id(view)
    for read in reads:
        started = ToolCallStarted(session_id, run_id, view.step, read.call.call)
        await notify(deps.observers.before_tool, started, deps.clock)
    start = deps.clock.monotonic()
    ended = await _all_of(
        [_raced(session_id, view, read, spec, deps) for read in reads]
    )
    waited_ms = elapsed_ms(start, deps.clock.monotonic())
    results = await _results(session_id, view, reads, ended, waited_ms, last_seq, deps)
    saved = await deps.log.append(session_id, results, last_seq)
    if isinstance(saved, Failure):
        return saved
    for read, end, result in zip(reads, ended, results, strict=True):
        if end.duration_ms is not None:
            shown = from_stored(ToolResultPart, result.payload)
            part, ms = read.call.call, end.duration_ms
            told = ToolCallEnded(session_id, run_id, view.step, part, shown, ms)
            await notify(deps.observers.after_tool, told, deps.clock)
    return None


@dataclass(frozen=True, slots=True)
class _Ended:
    """How a read's race ended, and when. `duration_ms` is None for one never begun."""

    raced: Raced[ToolResult | ServerQuestion | Failure]
    at: str
    duration_ms: int | None


async def _results(
    session_id: str,
    view: RunView,
    reads: Sequence[DecidedRead],
    ended: Sequence[_Ended],
    waited_ms: int,
    last_seq: int,
    deps: Deps,
) -> list[NewEvent]:
    # `last_seq` is the last intent's, so each result names its own intent.
    results: list[NewEvent] = []
    for place, (read, end) in enumerate(zip(reads, ended, strict=True)):
        payload = await _payload_of(view, read, end.raced, deps)
        view = _with_result(view, read.call, payload)
        if len(reads) > 1:
            # The run waited once for all of them, so one result carries that.
            payload = {**payload, "waited_ms": waited_ms if place == 0 else 0}
        cause = event_id_for(session_id, last_seq - len(reads) + 1 + place)
        results.append(
            in_run(view, end.at, TOOL_RESULT, payload, cause, end.duration_ms)
        )
    return results


def _intent(view: RunView, read: DecidedRead, at: str, deps: Deps) -> NewEvent:
    part = read.call.call
    payload: JsonObject = {
        "call_id": part.id,
        "name": part.name,
        "action_class": read.entry.action_class,
        # What the policy read, saved so the account of what left this
        # Mac says where a read went.
        "target": deps.tools.target(part.name, _arguments(part)),
        "outward": read.entry.outward,
        "seen_by_others": read.entry.seen_by_others,
        **read.decision,
    }
    return in_run(view, at, TOOL_INTENT, payload, cause=read.call.reply_id)


def _arguments(part: ToolCallPart) -> JsonObject:
    if part.arguments is None:
        raise ValueError("a call whose arguments did not parse is never run")
    return part.arguments


async def _raced(
    session_id: str, view: RunView, read: DecidedRead, spec: RunSpec, deps: Deps
) -> _Ended:
    part = read.call.call
    start = deps.clock.monotonic()
    raced = await interruptible(
        deps.tools.call(
            part.name,
            with_your_yes(
                part.name,
                with_named_file(part.name, _arguments(part), view.images, view.files),
                {**view.sent_out, **yes_for_own_job(spec.own_job_sent_out)},
            ),
            confirmed_of(read.decision),
        ),
        deps.running.signal_for(session_id),
        deps.clock,
        allowance_s=time_left_ms(view, spec) / 1000,
        bound_s=spec.cancel_bound_ms / 1000,
    )
    duration_ms = elapsed_ms(start, deps.clock.monotonic())
    ran = not isinstance(raced, NotStarted)
    return _Ended(raced, utc_text(deps.clock.now()), duration_ms if ran else None)


async def _all_of[T](calls: Sequence[Coroutine[Any, Any, T]]) -> list[T]:
    """Run the calls at the same time, and give their values in the order given.

    An exception from one is a bug and is raised as it is. The others are
    cancelled then, as they are when the run itself is.
    """
    running = [asyncio.ensure_future(call) for call in calls]
    try:
        return await asyncio.gather(*running)
    finally:
        for each in running:
            each.cancel()
        await asyncio.gather(*running, return_exceptions=True)


async def _payload_of(
    view: RunView,
    read: DecidedRead,
    raced: Raced[ToolResult | ServerQuestion | Failure],
    deps: Deps,
) -> JsonObject:
    match raced:
        case NotStarted():
            text = harness_texts.not_run(read.call.call.name)
            return harness_result(read.call, "not_run", text)
        case CutShort():
            return _cut_short(read.call, raced)
        case Finished():
            return await tool_payload(view, read.call, read.entry, raced.value, deps)


def _with_result(view: RunView, call: OpenCall, payload: JsonObject) -> RunView:
    # The view as it will be once this result is saved, so the next result of
    # the batch is warned of a repeat as it would be if it came later.
    calls = list(view.calls)
    text = str(payload["text"])
    calls[call.index] = answered(calls[call.index], text, payload, call.intents)
    return replace(view, calls=tuple(calls))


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
        noted_if_refused(view, call, harness_result(call, harness, text)),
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
    `Failure` with a detail saves it too, as `failure_detail`, and one that
    only your new sign-in helps names its server, as `sign_in_to`. What a tool
    found of the tests is saved as `tests`, for the footer. A call the tool
    refused is marked `refused`, for the rule that counts them. A server's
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
    payload: dict[str, JsonValue] = {
        "call_id": call.call.id,
        "is_error": is_error,
        **_your_changes(call),
    }
    if was_refused(entry.action_class, outcome):
        payload["refused"] = True
    if isinstance(outcome, Failure):
        payload.update(_failure_fields(name, outcome))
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
    payload.update(_kept_beside(name, outcome))
    payload["text"] = warned_if_repeated(view, call, shown)
    return noted_if_refused(view, call, payload)


def _kept_beside(name: str, result: ToolResult | Failure) -> dict[str, JsonValue]:
    # What a result holds beside its text.
    if isinstance(result, Failure):
        return _failure_fields(name, result)
    fields: dict[str, JsonValue] = {}
    if result.tests is not None:
        fields["tests"] = to_plain(result.tests)
    if result.images:
        fields["images"] = [to_plain(image) for image in result.images]
        # An image from anywhere may hold words that nobody has read.
        fields["tainted"] = True
    if result.others_skill is not None:
        fields["others_skill"] = result.others_skill
    if result.left_out:
        # For your eyes only: a request to the model is made from the text.
        fields["left_out"] = [to_plain(thing) for thing in result.left_out]
    if result.use is not None:
        fields["use"] = to_plain(result.use)
    if result.pages:
        fields["pages"] = [to_plain(page) for page in result.pages]
    if _folder_kept(result.undo):
        fields["undo_kept"] = True
    return fields


def _folder_kept(undo: JsonObject | None) -> bool:
    # A command counts as a change no undo puts back, until a copy of the folder
    # shows that it can be. One that changed nothing has nothing to put back.
    return (
        undo is not None
        and undo.get("kind") == "restore_tree"
        and undo.get("changes") == "kept"
    )


def _failure_fields(name: str, failure: Failure) -> dict[str, JsonValue]:
    # The kind is saved as a word of its own, so a reader never has to
    # find it inside the sentence for the model.
    fields: dict[str, JsonValue] = {"failure_kind": failure.kind}
    # The detail is for logs, and this event is the call's log: without
    # it, why a server refused a call is known only by calling again.
    # The model is given only `text`, so it never sees the detail, which
    # may be another program's own words.
    if failure.detail:
        fields["failure_detail"] = failure.detail
    # The port says what this kind means from an account's tool. The server
    # is named, so the run can wait until you have signed in to it.
    if failure.kind == "needs_user" and is_connector_name(name):
        fields["sign_in_to"] = server_of(name)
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
        payload = {**payload, **call.request.named}
    return {**payload, **_your_changes(call)}


def _your_changes(call: OpenCall) -> JsonObject:
    # Kept beside the text and not in it, which other code reads as the tool
    # gave it. The model is told of it as its next request is built.
    changed = None if call.request is None else call.request.changed
    if call.request is None or changed is None:
        return {}
    may = read_may_change(call.request.may_change)
    names = {} if may is None else {each.id: each.name for each in may.accounts}
    moved: JsonObject = (
        {} if changed.account is None else {"account": names.get(changed.account)}
    )
    return {CHANGED_BY_YOU: {"arguments": changed.arguments, **moved}}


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
    "after_question": harness_texts.after_question,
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
            | "after_question"
        ):
            return _NAMED_TEXTS[harness](name)
        case (
            "unconfirmed"
            | "denied"
            | "expired"
            | "superseded"
            | "sub_run_no_budget"
            | "sub_run_cannot_ask"
            | "sub_run_no_change"
            | "shadow_skipped"
            | "server_asks"
            | "late_yes"
            | "put_aside"
        ):
            # The effect step writes the first, with the tool's own failure,
            # the approval step the next three, the ask a child may not
            # make, the rehearsal's skip and the call a late yes was for,
            # with the rule or the question,
            # a sub-run's start the budget and a review with no change, with
            # the save, and the tool step a server's question, with the
            # question.
            raise ValueError(f"a call is never answered {harness} by the loop")


def _opened_with(name: str, tools: tuple[ToolSpec, ...]) -> str | None:
    # The tool that describes the tools of the account `name` is of, if the
    # model has it. Those of an account given at start are in the request.
    if not is_connector_name(name):
        return None
    server = server_of(name)
    opens = [tool.name for tool in tools if opens_account(tool.name)]
    # A server you added may have the name an app's second account would have.
    if open_name(server) in opens:
        return open_name(server)
    return next(
        (each for each in opens if is_account_of(server, app_it_opens(each))), None
    )


def warned_if_repeated(view: RunView, call: OpenCall, text: str) -> str:
    """Add the repeat warning to a result's text when the call deserves it."""
    if deserves_warning(view, call.index, text):
        return with_repeat_warning(text)
    return text


def noted_if_refused(view: RunView, call: OpenCall, payload: JsonObject) -> JsonObject:
    """Add the note on refusals to a whole result when the call deserves it."""
    if deserves_note(view, call.index, payload):
        return {**payload, "text": with_refusals_note(str(payload["text"]))}
    return payload
