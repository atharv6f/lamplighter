"""Starts a sub-run for a parent's call: the cap, the limits, the intent and the brief.

The start saves the call's intent with the brief first, then puts the
child's one message in the inbox. The next pass finds the intent and
carries the child on. A kill between the two leaves an intent whose
message the carry puts again, and a second put of one message is a
no-op, so a call never starts two children.
"""

from lamplighter.core import harness_texts
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.harness_texts import HarnessKind
from lamplighter.core.observers import ToolCallStarted, notify
from lamplighter.core.review_brief import review_brief, why_nothing_to_review
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView
from lamplighter.core.sub_run_brief import SubRunBrief, brief_payload, child_limits
from lamplighter.core.sub_run_kinds import (
    REVIEW,
    SubRunKind,
    brief_text,
    child_settings,
)
from lamplighter.core.tool_step import harness_result, warned_if_repeated
from lamplighter.ports import (
    SUB_RUN_CHANNEL,
    BlobHandle,
    Failure,
    Inbound,
    JsonObject,
    Sender,
    SubRunOrigin,
    ToolEntry,
    event_id_for,
    sub_session_id,
    utc_text,
)

# Who the child's message is from: its parent run, which code checked.
PARENT_SENDER = Sender(id="parent", verified=True)


async def start_sub_run(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    kind: SubRunKind,
    spec: RunSpec,
    deps: Deps,
    decision: JsonObject,
) -> Failure | None:
    """Save the call's intent with its brief, then put the child's message.

    A run at its cap of sub-runs, or with no time, tokens or money left
    for one, starts nothing: the harness answers the call. So does a
    reviewer's call when the save before it holds no change to read. The
    intent carries `decision`, as every call's does.
    """
    arguments = call.call.arguments
    if arguments is None:
        raise ValueError("a call whose arguments did not parse starts no sub-run")
    if kind.name == REVIEW:
        nothing = why_nothing_to_review(view.saved_copy)
        if nothing is not None:
            text = harness_texts.nothing_to_review(nothing)
            return await _answer(
                session_id, view, call, "sub_run_no_change", text, deps
            )
    if view.sub_runs_started >= spec.max_sub_runs:
        text = harness_texts.sub_run_cap(view.sub_runs_started)
        return await _answer(session_id, view, call, "sub_run_cap", text, deps)
    limits = child_limits(kind, view, spec)
    if 0 in limits:
        text = harness_texts.SUB_RUN_NO_BUDGET
        return await _answer(session_id, view, call, "sub_run_no_budget", text, deps)
    made = await _brief_text(kind, arguments, view, spec, deps)
    if isinstance(made, Failure):
        return made
    text, inputs = made
    intent_seq = view.last_seq + 1
    brief = SubRunBrief(
        child=sub_session_id(session_id, intent_seq),
        kind=kind.name,
        text=text,
        max_steps=limits[0],
        max_seconds=limits[1],
        max_tokens=limits[2],
        max_micro_dollars=limits[3],
        depth=spec.depth + 1,
        settings=child_settings(kind, arguments),
        inputs=inputs,
    )
    at = utc_text(deps.clock.now())
    intent = in_run(
        view,
        at,
        TOOL_INTENT,
        {
            "call_id": call.call.id,
            "name": call.call.name,
            "action_class": entry.action_class,
            "outward": entry.outward,
            "seen_by_others": entry.seen_by_others,
            **decision,
            "sub_run": brief_payload(brief),
        },
        cause=call.reply_id,
    )
    saved = await deps.log.append(session_id, (intent,), view.last_seq)
    if isinstance(saved, Failure):
        return saved
    origin = SubRunOrigin(
        session_id=session_id,
        run_id=open_run_id(view),
        intent_seq=saved,
        kind=kind.name,
        depth=brief.depth,
    )
    first = brief_row(session_id, origin, brief, view, spec, at)
    put = await deps.inbox.accept(first)
    if isinstance(put, Failure):
        return put
    started = ToolCallStarted(session_id, origin.run_id, view.step, call.call)
    await notify(deps.observers.before_tool, started, deps.clock)
    return None


async def _brief_text(
    kind: SubRunKind, arguments: JsonObject, view: RunView, spec: RunSpec, deps: Deps
) -> tuple[str, tuple[BlobHandle, ...]] | Failure:
    # A reviewer's brief is the harness's, from the save, with the diff it
    # names; the others carry the parent model's task and name no blob.
    if kind.name != REVIEW:
        return brief_text(kind, arguments), ()
    made = await review_brief(view, spec, deps)
    if isinstance(made, Failure):
        return made
    text, diff = made
    return text, (diff,)


def brief_row(
    session_id: str,
    origin: SubRunOrigin,
    brief: SubRunBrief,
    view: RunView,
    spec: RunSpec,
    at: str,
) -> Inbound:
    """Give the child's one message, keyed by the parent's intent.

    It is outside text when the parent had read outside text before the
    call, so a page the parent read never reaches the child as your words,
    and private when the parent's session is. Both are worked out from the
    saved log, so the carry puts the same row again.
    """
    tainted_from = view.tainted_from
    return Inbound(
        channel=SUB_RUN_CHANNEL,
        native_id=event_id_for(session_id, origin.intent_seq),
        conversation=brief.child,
        sender=PARENT_SENDER,
        kind="message",
        text=brief.text,
        sent_at=at,
        received_at=at,
        outside=tainted_from is not None and tainted_from < origin.intent_seq,
        private=spec.private or view.session_private,
        # A child of a run kept on this Mac is kept there too, so no call
        # of the parent's work leaves for a paid model.
        on_this_mac=view.on_this_mac,
        sub_run=origin,
    )


async def _answer(
    session_id: str,
    view: RunView,
    call: OpenCall,
    harness: HarnessKind,
    text: str,
    deps: Deps,
) -> Failure | None:
    payload = harness_result(call, harness, warned_if_repeated(view, call, text))
    result = in_run(
        view, utc_text(deps.clock.now()), TOOL_RESULT, payload, cause=call.reply_id
    )
    saved = await deps.log.append(session_id, (result,), view.last_seq)
    return saved if isinstance(saved, Failure) else None
