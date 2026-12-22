"""Carries a sub-run's child on, inside its parent's pass, and saves its report.

A call whose intent holds a brief is carried on every pass until its
report is saved: with a stop pending, with new settings, with the time
up. So a child is never started twice and its call is never answered
while the child's run is open. The child's run is carried by the same
loop as any run, on its own session, with the tools its kind is given.
"""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.approval_step import Waiting
from lamplighter.core.child_spec import child_spec
from lamplighter.core.event_types import TOOL_INTENT, TOOL_RESULT
from lamplighter.core.hold_step import Holding
from lamplighter.core.next_move import CarryChild
from lamplighter.core.not_taken import late_notice
from lamplighter.core.observers import ToolCallEnded, notify
from lamplighter.core.reply_footer import above_footer
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, RunView, view_of
from lamplighter.core.sub_run_brief import SubRunBrief, brief_of
from lamplighter.core.sub_run_kinds import KINDS, RESEARCH, sub_run_entries
from lamplighter.core.sub_run_start import PARENT_SENDER, brief_row
from lamplighter.core.tool_step import harness_result, tool_payload
from lamplighter.core.tools_gone import ToolsGone
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    SUB_RUN_CHANNEL,
    ChildStart,
    Event,
    Failure,
    Inbound,
    JsonValue,
    SubRunOrigin,
    ToolProvider,
    ToolResult,
    ToolResultPart,
    event_id_for,
    from_stored,
    utc_text,
)

_SOURCE = "sub_run_carry"
# The ends of the native ids of a child's two stops: the parent's own, and
# the one that says the child's tools could not be built again.
_STOP = "#stop"
_TOOLS_GONE = "#tools_gone"

type RunTurn = Callable[
    [str, RunSpec, Deps], Awaitable[TurnEnd | Waiting | Holding | Failure | None]
]

# Said when a child's tools could not be built before its run began, and
# the pass that said why was cut off before it saved the call's result.
NOT_STARTED = "The sub-run could not start, and nothing was done in it."


@dataclass(frozen=True, slots=True)
class _Report:
    """What a child's ended run says, for its parent's result."""

    text: str
    is_error: bool
    plain: dict[str, JsonValue]
    ms: int


async def carry_child(
    session_id: str,
    view: RunView,
    move: CarryChild,
    spec: RunSpec,
    deps: Deps,
    run_turn: RunTurn,
) -> Waiting | Holding | Failure | None:
    """Carry the child of the call on, and save its report once its run ends.

    `run_turn` is the loop itself, passed in because the loop calls this.
    The child's message is put again first, which is a no-op when it is
    there, then a stop the parent has pending, so the child stops too.
    While the child runs, a stop that comes for the parent is passed on
    the same way. The child's question is the parent's: its `Waiting` is
    given back as it is, and so is its `Holding`, for a call it holds while
    you keep all work on this Mac.
    """
    call = move.call
    brief = _brief(call)
    if brief.kind not in KINDS:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"This code cannot carry a sub-run of kind {brief.kind}.",
            source=_SOURCE,
        )
    origin = _origin(session_id, view, call, brief)
    at = utc_text(deps.clock.now())
    first = await deps.inbox.accept(
        brief_row(session_id, origin, brief, view, spec, at)
    )
    if isinstance(first, Failure):
        return first
    events = await deps.log.read(brief.child, 0)
    if isinstance(events, Failure):
        return events
    if report_of(events) is not None:
        # The child ended before a kill. Run again, it would take a message
        # that came since as the start of a second run.
        return await _save_report(session_id, view, call, brief, spec, deps)
    stop = _stop_row(origin, brief, at, _STOP)
    if move.stop_pending:
        failed = await _pass_stop(stop, deps)
        if failed is not None:
            return failed
    started = any(event.type == RUN_STARTED for event in events)
    gone = _stop_row(origin, brief, at, _TOOLS_GONE)
    tools = await _tools_of(session_id, view, call, brief, started, gone, deps)
    if not isinstance(tools, _Opened):
        return tools
    child_deps = dataclasses.replace(deps, tools=tools.provider)
    turned = await _run_watched(
        session_id, brief.child, child_spec(spec, brief), child_deps, stop, run_turn
    )
    if isinstance(turned, (Waiting, Holding, Failure)):
        return turned
    return await _save_report(session_id, view, call, brief, spec, deps)


@dataclass(frozen=True, slots=True)
class _Opened:
    """The child's tools, opened."""

    provider: ToolProvider


async def _tools_of(
    session_id: str,
    view: RunView,
    call: OpenCall,
    brief: SubRunBrief,
    started: bool,
    gone: Inbound,
    deps: Deps,
) -> _Opened | Failure | None:
    """Open the child's tools, or say what to do when they cannot be built.

    None says the call is answered. Before the child's run began, nothing
    ran in it: the call is answered, and the child's rows are used up with
    it, at the seq its result is saved at. A pass after a kill between the
    two finds the brief used up, and answers the same. Once the run has
    begun, the call is never answered while the run is open, and a pass
    failure would come back on every pass: the child is stopped instead,
    by the stop row `gone`, and carried to its end on tools that are gone.
    The row is how its report knows why, after a kill too.
    """
    if not started:
        native_id = event_id_for(session_id, call.intents[0].seq)
        routed = await deps.inbox.session_of(SUB_RUN_CHANNEL, native_id)
        if isinstance(routed, Failure):
            return routed
        if routed == session_id:
            # A stop passed on this pass is used up with the brief.
            used = await _use_up_rows(
                brief.child, session_id, (session_id, view.last_seq + 1), (), deps
            )
            if used is not None:
                return used
            return await _not_started(session_id, view, call, NOT_STARTED, deps)
    start = ChildStart(
        child_session_id=brief.child,
        kind=brief.kind,
        depth=brief.depth,
        settings=brief.settings,
    )
    tools = await deps.child_tools.open(start)
    if not isinstance(tools, Failure):
        return _Opened(tools)
    if started:
        failed = await _pass_stop(gone, deps)
        return failed if failed is not None else _Opened(ToolsGone(tools))
    used = await _use_up_rows(
        brief.child, session_id, (session_id, view.last_seq + 1), (), deps
    )
    if used is not None:
        return used
    text = harness_texts.tool_failed(call.call.name, tools.kind, tools.message)
    return await _not_started(session_id, view, call, text, deps)


def first_native_id(origin: SubRunOrigin) -> str:
    """Give the native id of a child's one message: its parent's intent's event id."""
    return event_id_for(origin.session_id, origin.intent_seq)


def _brief(call: OpenCall) -> SubRunBrief:
    found = brief_of(call.intents[0]) if call.intents else None
    if found is None:
        raise ValueError("only a call whose intent holds a brief is carried")
    return found


def _origin(
    session_id: str, view: RunView, call: OpenCall, brief: SubRunBrief
) -> SubRunOrigin:
    return SubRunOrigin(
        session_id=session_id,
        run_id=open_run_id(view),
        intent_seq=call.intents[0].seq,
        kind=brief.kind,
        depth=brief.depth,
    )


def _stop_row(origin: SubRunOrigin, brief: SubRunBrief, at: str, why: str) -> Inbound:
    # It names the call too, so a stop that a kill left before the child's
    # message still starts the child's session as a child's.
    return Inbound(
        channel=SUB_RUN_CHANNEL,
        native_id=f"{first_native_id(origin)}{why}",
        conversation=brief.child,
        sender=PARENT_SENDER,
        kind="command",
        text="stop",
        sent_at=at,
        received_at=at,
        command="stop",
        sub_run=origin,
    )


async def _pass_stop(stop: Inbound, deps: Deps) -> Failure | None:
    # The row first and the flag after, as every stop is given.
    put = await deps.inbox.accept(stop)
    if isinstance(put, Failure):
        return put
    deps.running.ask_stop(stop.conversation)
    return None


async def _run_watched(
    session_id: str,
    child: str,
    spec: RunSpec,
    deps: Deps,
    stop: Inbound,
    run_turn: RunTurn,
) -> TurnEnd | Waiting | Holding | Failure | None:
    """Run the child's turn, passing on a stop the parent gets meanwhile.

    The child is never cancelled as a task: its own loop stops it, within
    its cancel bound, after it settles any change whose intent is saved.
    """

    async def watch() -> Failure | None:
        await deps.running.wait_for_stop(session_id)
        return await _pass_stop(stop, deps)

    watcher = asyncio.ensure_future(watch())
    try:
        turned = await run_turn(child, spec, deps)
    finally:
        watcher.cancel()
        await asyncio.wait([watcher])
    if not watcher.cancelled() and watcher.result() is not None:
        return watcher.result()
    return turned


async def _save_report(
    session_id: str,
    view: RunView,
    call: OpenCall,
    brief: SubRunBrief,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Use up the child's rows and let its tools go, then save the parent's result.

    Both come before the result: a kill before it carries the child again,
    whose loop then finds nothing to do, and the report is read again
    from its log. Once the result is saved, no pass carries the child, so
    tools let go after it would stay open after a kill there.
    """
    events = await deps.log.read(brief.child, 0)
    if isinstance(events, Failure):
        return events
    report = report_of(events)
    if report is None:
        return Failure(
            kind="fatal",
            effect="none",
            message=f"The sub-run {brief.child} has no ended run to report.",
            source=_SOURCE,
        )
    report = await _with_cause(session_id, call, report, deps)
    if isinstance(report, Failure):
        return report
    if brief.kind == RESEARCH and not report.is_error and not _read_a_page(events):
        text = f"{harness_texts.RESEARCH_READ_NO_PAGE}\n\n{report.text}"
        report = dataclasses.replace(report, text=text)
    routed = (brief.child, events[-1].seq)
    used = await _use_up_rows(brief.child, session_id, routed, events, deps)
    if used is not None:
        return used
    await deps.child_tools.close(brief.child)
    (entry,) = sub_run_entries((brief.kind,), spec.sub_run_output_cap, spec.site_names)
    outcome = ToolResult(text=report.text, is_error=report.is_error, effect="none")
    payload = dict(await tool_payload(view, call, entry, outcome, deps))
    payload["sub_run"] = {"child": brief.child, "kind": brief.kind, **report.plain}
    if report.plain["tainted"] is True:
        payload["tainted"] = True
    result = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_RESULT,
        payload,
        cause=call.intents[0].event_id,
        duration_ms=report.ms,
    )
    saved = await deps.log.append(session_id, (result,), view.last_seq)
    if isinstance(saved, Failure):
        return saved
    part = from_stored(ToolResultPart, payload)
    ended = ToolCallEnded(
        session_id, open_run_id(view), view.step, call.call, part, report.ms
    )
    await notify(deps.observers.after_tool, ended, deps.clock)
    return None


async def _with_cause(
    session_id: str, call: OpenCall, report: _Report, deps: Deps
) -> _Report | Failure:
    """Say in the report that the child was stopped because its tools were gone.

    A stop of the parent's own leaves the report as the child wrote it.
    """
    if report.plain["reason"] != "cancelled":
        return report
    native_id = f"{event_id_for(session_id, call.intents[0].seq)}{_TOOLS_GONE}"
    gone = await deps.inbox.session_of(SUB_RUN_CHANNEL, native_id)
    if isinstance(gone, Failure):
        return gone
    if gone is None:
        return report
    plain = {**report.plain, "detail": "tools_gone"}
    return dataclasses.replace(
        report, text=harness_texts.SUB_RUN_TOOLS_GONE, plain=plain
    )


async def _use_up_rows(
    child: str,
    session_id: str,
    routed: tuple[str, int],
    events: Sequence[Event],
    deps: Deps,
) -> Failure | None:
    # A row for a child that has ended, or never will start, answers nothing.
    # Your answer, the only row of yours routed to a child, is told so under
    # the parent first; a row from the parent is used up silently.
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    for row in pending:
        if row.inbound.conversation != child:
            continue
        notice = late_notice(session_id, row.inbound, events)
        told = None if notice is None else await deps.outbox.enqueue(notice)
        if isinstance(told, Failure):
            return told
        marked = await deps.inbox.mark_routed(row.inbox_id, *routed)
        if isinstance(marked, Failure):
            return marked
    return None


def report_of(events: Sequence[Event]) -> _Report | None:
    """Give the report of a child's last ended run, or None when none has ended.

    The run is read as it stood just before its `run_end`, while it was
    still open, so its reply, its use and its verdict are read the one way
    the loop reads them.
    """
    ends = [place for place, event in enumerate(events) if event.type == RUN_END]
    if not ends:
        return None
    last = ends[-1]
    view = view_of(events[:last])
    if isinstance(view, Failure) or view.ending is None:
        raise ValueError("a child's run ended without its reply")
    plain: dict[str, JsonValue] = {
        "reason": view.ending.run_reason,
        "detail": view.ending.run_detail,
        "check": view.verdict.outcome if view.verdict is not None else None,
        "steps": view.step,
        "tokens": view.used_tokens,
        "micro_dollars": view.used_micro_dollars,
        "ms": view.used_ms,
        "tainted": view.tainted,
    }
    return _Report(
        text=_without_notes(
            above_footer(view.ending.text, view.ending.footer), view.said_before
        ),
        is_error=view.ending.run_reason != "done",
        plain=plain,
        ms=view.used_ms,
    )


def _read_a_page(events: Sequence[Event]) -> bool:
    fetches = {
        event.event_id
        for event in events
        if event.type == TOOL_INTENT and event.payload.get("name") == "web_fetch"
    }
    return any(
        event.cause in fetches and event.payload.get("is_error") is False
        for event in events
        if event.type == TOOL_RESULT
    )


def _without_notes(text: str, said_before: Sequence[str]) -> str:
    # A run's reply starts with what the model wrote beside its calls. In a
    # child that is mostly notes to itself, such as "now I need the price",
    # and its parent pays to read them. But a child may also write its report
    # beside a last call and end with one line, so the notes go only when
    # what follows them is longer.
    notes = "\n\n".join(said_before)
    if not notes or not text.startswith(notes):
        return text
    last = text.removeprefix(notes).lstrip("\n")
    return last if len(last) > len(notes) else text


async def _not_started(
    session_id: str, view: RunView, call: OpenCall, text: str, deps: Deps
) -> Failure | None:
    # Nothing ran in the child, so the call was not run, and the text says why.
    payload = harness_result(call, "not_run", text)
    result = in_run(
        view,
        utc_text(deps.clock.now()),
        TOOL_RESULT,
        payload,
        cause=call.intents[0].event_id,
    )
    saved = await deps.log.append(session_id, (result,), view.last_seq)
    return saved if isinstance(saved, Failure) else None
