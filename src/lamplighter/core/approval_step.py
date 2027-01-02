"""Decides each tool call before it runs, and carries out the moves of a question.

The decision comes before a change is planned, so a change that asks
saves no undo copy and no ledger row until you say yes. A standing call,
and one its tool checks first, is planned before it is asked about too,
and once more after your yes: its tool may refuse it at once, and then
no question is put. The notice that
closes a question goes into the outbox before the event that closes it,
under the question's one closing id, so a kill between the two makes the
same closing on the next pass and the outbox keeps one copy.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from lamplighter.core import harness_texts
from lamplighter.core.accounts import is_connector_name
from lamplighter.core.action import action_for, question_bound_hash, save_bound_hash
from lamplighter.core.artifact_call import run_artifact_call
from lamplighter.core.artifact_tools import ARTIFACT_TARGET, ARTIFACT_TOOL_NAMES
from lamplighter.core.attached_sheet import AttachedSheet, attached_of
from lamplighter.core.authentication import gives_more
from lamplighter.core.changed_call import may_change, read_may_change, your_version
from lamplighter.core.claim_check import SHELL
from lamplighter.core.deletes import deletes_for_good
from lamplighter.core.effect_step import nothing_to_change, run_change
from lamplighter.core.event_types import (
    APPROVAL_ANSWERED,
    APPROVAL_ASKED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
    TOOL_RESULT,
)
from lamplighter.core.goes_to import goes_to
from lamplighter.core.handed_call import HANDED, always_asked
from lamplighter.core.harness_texts import ASKED_BY_SUB_RUN
from lamplighter.core.job_sends import HeldBefore, RunFellShort, Sending, line_of
from lamplighter.core.kept_yes import command_to_allow
from lamplighter.core.kind_of_yes import AskedCall, yes_needed
from lamplighter.core.late_yes import looked_at_first
from lamplighter.core.memory_call import run_memory_call
from lamplighter.core.memory_tools import MEMORY_TARGET, MEMORY_TOOL_NAMES
from lamplighter.core.next_move import (
    Expire,
    RunCall,
    RunReads,
    SaveAnswer,
    SetAside,
)
from lamplighter.core.policy import (
    APPROVAL_MISMATCH,
    CARRIED_OVER,
    HELD_SEND,
    JOB_LINE,
    LEFT_OUT,
    LOOK_ELSEWHERE,
    LOOK_NEVER_ASKS,
    MODE_READ_ONLY,
    NOT_ASKED_FOR,
    OWN_PAGE,
    POLICY_ERROR,
    PRIVATE_DETAIL,
    PUT_ASIDE,
    READ_ONLY_REASON,
    REPEATED_CHANGE,
    SECRET_DETAIL,
    STANDING_RULES,
    TELLS_MORE,
    TOO_LONG_TO_SHOW,
    UNKNOWN_ADDRESS,
    WRONG_DAY,
    WRONG_MOMENT,
    Decision,
    PolicyContext,
    decide,
    needs_an_undo,
    no_undo,
    with_marks,
)
from lamplighter.core.put_aside import (
    FOLLOW_UP,
    is_of_a_job,
    put_aside_of,
    puts_aside,
)
from lamplighter.core.question import (
    MOST_SUMMARY_CHARS,
    child_question_text,
    closed_text,
    escaped,
    question_text,
    server_asks_decision,
    server_lines,
    set_aside_text,
    summary_within,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_events import in_run, open_run_id
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import OpenCall, Request, RunView, SavedCopy
from lamplighter.core.saved_change_text import saved_change_text
from lamplighter.core.shared_card import (
    Change,
    NextCall,
    may_share,
    shared_fields,
    that_fit,
)
from lamplighter.core.shared_words import Leaving
from lamplighter.core.sub_run_kinds import (
    KINDS,
    kind_of_tool,
    sub_run_target,
)
from lamplighter.core.sub_run_start import start_sub_run
from lamplighter.core.tool_step import (
    DecidedRead,
    harness_result,
    noted_if_refused,
    run_reads,
    warned_if_repeated,
)
from lamplighter.core.undo_only import WithUndoOnly, held_to_an_undo
from lamplighter.ports import (
    Action,
    ApprovalAsk,
    Failure,
    JsonObject,
    NewEvent,
    Outbound,
    Plan,
    ToolEntry,
    automatic_answer_id,
    closed_out_id,
    event_id_for,
    inbound_event_id,
    out_id_for,
    to_plain,
    utc_text,
)
from lamplighter.ports.owner_records import PermissionMode

_log = logging.getLogger(__name__)
# The fields of a decision that a read run once more after a kill copies
# from its first intent, so it is not decided a second time.
_DECISION_FIELDS = ("decision", "rule_id", "approval_id", "approval_place")
# How much longer the question about a call put aside may be in its follow-up,
# which may say another reason, or which account of two it goes to.
_MORE_IN_A_FOLLOW_UP = 300
# What a question about a saved copy keeps free for the copy's paths and its diff,
# when the call has a long text of its own.
_ROOM_FOR_A_SAVE = 1_500
# The refusals after which the model may do the same thing in another way.
_REFUSED_TEXTS = {
    PRIVATE_DETAIL: harness_texts.private_detail,
    SECRET_DETAIL: harness_texts.secret_detail,
    REPEATED_CHANGE: harness_texts.repeated_change,
    LOOK_NEVER_ASKS: harness_texts.look_never_asks,
    LOOK_ELSEWHERE: harness_texts.look_elsewhere,
    WRONG_DAY: harness_texts.wrong_day,
    UNKNOWN_ADDRESS: harness_texts.unknown_address,
    HELD_SEND: harness_texts.held_send,
    LEFT_OUT: harness_texts.left_out,
    WRONG_MOMENT: harness_texts.wrong_moment,
    NOT_ASKED_FOR: harness_texts.not_asked_for,
}


@dataclass(frozen=True, slots=True)
class Waiting:
    """The run waits for your answer to one question until `until`.

    `question` is the notice in the outbox that asks it. `portable_config_id`
    is the stored config the run is on, so the worker can wake the run when
    that config is taken out of use.
    """

    until: str
    question: Outbound
    portable_config_id: str | None


async def decide_and_run(
    session_id: str,
    view: RunView,
    move: RunCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
    leaving: Leaving,
    slip: Decision | None = None,
    following: Sequence[NextCall] = (),
    sending: Sending | HeldBefore | RunFellShort | None = None,
    attached: AttachedSheet | None = None,
) -> Failure | None:
    """Run an approved call, or decide a new one: run it, refuse it, or ask.

    `mode` is the session's permission mode in force, and `leaving` the
    private details the call would send to the web. A read run once more
    after a kill keeps the decision its first intent saved. An approved
    call runs only when its action is the one the question was put for,
    byte for byte, and with your yes to the server's question the question
    showed, if it showed one. An approved change is refused while the mode
    is read only, so a mode tightened while its question was open still
    holds; your yes stays in the record as given. A yes that came hours after
    its question does not run a change others see: the model looks first, and
    the same call made after a look runs on that yes, where the policy would
    run it or ask. A call whose server
    asked you a question that no yes has answered asks, where the policy
    would run it or ask: only a refusal stands. `slip` is the refusal of
    a call that names a day that looks wrong or an address nobody gave, and
    takes the place of a run or a question. A change of a job's own run is put
    aside where it would ask. `following` are the calls right after it in the
    reply that may be asked about in the same question. `sending` is how a line
    of the job covers the call, with its text read already, or why its text was
    held earlier. A standing call goes on with its session's marks in its
    arguments, which the model is not asked for, and a call that names a sheet
    with the file in `attached`.
    """
    call = as_made = move.call
    if call.intents:
        first = call.intents[0].payload
        fields = {name: first[name] for name in _DECISION_FIELDS if name in first}
        return await _read(session_id, view, call, entry, spec, deps, fields)
    move = _as_code_completes_it(session_id, move, entry, view, spec, attached)
    call = move.call
    action = _action(session_id, call, entry, spec, deps)
    if move.approved is not None:
        if _looks_first(view, entry, action, move.approved, deps):
            return await _look_first(session_id, view, call, move.approved, deps)
        return await _on_your_yes(session_id, view, call, entry, spec, deps, mode)
    decision = _decided(action, entry, view, spec, mode, leaving, sending)
    decision = await _if_it_can_be_undone(decision, call, view, spec, deps)
    may_run = decision.decision in ("allow", "ask")
    if may_run and slip is not None:
        target = action.target
        return await deny(session_id, view, (call, target), slip, deps)
    late = _late_yes_for(move, _asked_hash(action, entry, view, spec), view, deps)
    if may_run and late is not None:
        call = replace(call, request=late)
        return await _on_your_yes(session_id, view, call, entry, spec, deps, mode)
    server_asks = may_run and _server_waits(decision, action, view, spec)
    if (server_asks or decision.decision == "ask") and puts_aside(view, spec):
        shown = _shown(decision, action, view)
        return await _put_aside(session_id, view, (as_made, action), entry, shown, deps)
    if server_asks:
        return await _asked(session_id, view, move, action, entry, decision, spec, deps)
    decision = await _freed_by_plan(action, entry, decision, mode, deps)
    changes: tuple[Change, ...] = ()
    if may_share(entry, decision) and not move.messages_waiting:
        first = _change(call, action, entry, decision, view)
        changes = that_fit(
            _with_joining(session_id, view, first, following, spec, deps, mode)
        )
    if len(changes) > 1:
        return await ask_together(session_id, view, changes, spec, deps)
    return await _as_decided(
        session_id, view, (move, action), entry, decision, spec, deps
    )


async def _if_it_can_be_undone(
    decision: Decision, call: OpenCall, view: RunView, spec: RunSpec, deps: Deps
) -> Decision:
    # A call that goes ahead only with an undo asks when its plan has none. One the
    # tool refuses goes on to its refusal. A job's run has nobody to ask, so its
    # command is refused where no copy fits.
    name, arguments = call.call.name, call.call.arguments
    alone = is_of_a_job(view, spec) or _only_in_its_copy(name, spec)
    needs_one = needs_an_undo(name, decision.rule_id, spec.rules)
    if decision.decision != "allow" or alone or not needs_one:
        return decision
    if arguments is None:
        raise ValueError("a call whose arguments did not parse is never decided")
    planned = await deps.tools.plan(name, held_to_an_undo(name, arguments))
    if isinstance(planned, Plan) and planned.undo is None:
        return no_undo(name)
    return decision


def _only_in_its_copy(name: str, spec: RunSpec) -> bool:
    # A coding session's commands change a copy of its own, whose wall keeps its git
    # files. Its jobs and skills are those of every chat.
    return name == SHELL and spec.workspace is not None


def _looks_first(
    view: RunView, entry: ToolEntry, action: Action, approved: Request, deps: Deps
) -> bool:
    # A yes to a call on a saved copy is bound to that save, which no night
    # changes. A handed call has no model to look, and you just read the card.
    if entry.saves_first or view.trigger == HANDED:
        return False
    return looked_at_first(action, approved.at, deps.clock.now())


def _server_waits(
    decision: Decision, action: Action, view: RunView, spec: RunSpec
) -> bool:
    # Whether the call's server asked for a yes that you have not given. In a job's
    # run it gets the one you gave the job, where the policy lets the call run and
    # nobody else sees what it does.
    if action.action_hash not in view.server_questions:
        return False
    allowed = decision.decision == "allow" and not action.seen_by_others
    return not (allowed and is_of_a_job(view, spec))


def goes_by_the_line(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    sending: Sending,
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
) -> bool:
    """Say whether the policy lets a call go that a line of the job covers.

    Asked before its text is read, so no model reads one that you will see, or
    that a rule refuses.
    """
    action = _action(session_id, call, entry, spec, deps)
    unread = replace(sending, read=None)
    found = _decided(action, entry, view, spec, mode, Leaving(), unread)
    return found.rule_id == HELD_SEND


def _with_joining(
    session_id: str,
    view: RunView,
    first: Change,
    following: Sequence[NextCall],
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
) -> tuple[Change, ...]:
    # The first change with those after it that would each be asked about in
    # its turn, up to the first call that would not. The same call made twice
    # is most often a slip, so its twin is asked about alone. A trial, a
    # rehearsal and a helper have nobody at the card, so nothing is joined.
    joined = [first]
    if spec.kind != "chat" or spec.sub_run_kind is not None:
        return (first,)
    for each in following:
        action = _action(session_id, each.call, each.entry, spec, deps)
        decision = _decided(action, each.entry, view, spec, mode, each.leaving)
        if (
            each.slip is not None
            or not may_share(each.entry, decision)
            or action.action_hash in view.server_questions
            or action.action_hash in view.late_yeses
            or action.action_hash in {one.action.action_hash for one in joined}
        ):
            break
        joined.append(_change(each.call, action, each.entry, decision, view))
    return tuple(joined)


def _change(
    call: OpenCall, action: Action, entry: ToolEntry, decision: Decision, view: RunView
) -> Change:
    needed = yes_needed(_asked_call(action, entry, view, plan=None))
    return Change(call, action, entry, decision, needed.reason)


def _gives_power(plan: Plan | None) -> bool:
    # A page of Lamplighter's own says itself which of its changes do.
    if plan is None:
        return False
    return plan.page_yes == "strong" or gives_more(plan.whole)


def _asked_call(
    action: Action, entry: ToolEntry, view: RunView, plan: Plan | None
) -> AskedCall:
    return AskedCall(
        action_class=action.action_class,
        seen_by_others=action.seen_by_others,
        standing=entry.standing,
        tainted=view.tainted,
        press_is_enough=plan is not None and plan.press_is_enough,
        only_tells=entry.only_tells,
        page_yes=plan.page_yes if entry.own_pages and plan is not None else None,
    )


async def _freed_by_plan(
    action: Action,
    entry: ToolEntry,
    decision: Decision,
    mode: PermissionMode,
    deps: Deps,
) -> Decision:
    # A change that can only make a check tell you more is made at once, and you can
    # undo it. In a session you set to ask before each change it asks like any other.
    asks = decision.decision == "ask" and decision.rule_id in STANDING_RULES
    if not (entry.only_tells and asks and mode == "auto"):
        return decision
    planned = await deps.tools.plan(action.tool, action.args)
    if not isinstance(planned, Plan) or not planned.needs_no_yes:
        return decision
    return Decision("allow", TELLS_MORE, "it can only make a check tell you more")


async def _as_decided(
    session_id: str,
    view: RunView,
    asked: tuple[RunCall, Action],
    entry: ToolEntry,
    decision: Decision,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # Does what the policy decided about a call that no yes of yours is for.
    move, action = asked
    call = move.call
    match decision.decision:
        case "allow":
            if entry.own_pages and entry.action_class != "read":
                return await _as_its_page_asks(
                    session_id, view, asked, entry, decision, spec, deps
                )
            fields: JsonObject = {"decision": "allow", "rule_id": decision.rule_id}
            asked_too = view.server_questions.get(action.action_hash)
            if asked_too is not None:
                fields = {
                    **fields,
                    "confirmed": asked_too.hash,
                    "confirmed_action": action.action_hash,
                }
            return await _run(session_id, view, call, entry, spec, deps, fields)
        case "deny":
            return await deny(session_id, view, (call, action.target), decision, deps)
        case "skipped":
            return await skip(session_id, view, call, decision, deps)
        case "ask":
            return await _asked(
                session_id, view, move, action, entry, decision, spec, deps
            )


async def _as_its_page_asks(
    session_id: str,
    view: RunView,
    asked: tuple[RunCall, Action],
    entry: ToolEntry,
    decision: Decision,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # Runs a change on one of Lamplighter's own pages at once where the page
    # does, and puts the question to you where the page asks for a yes.
    move, action = asked
    call = move.call
    planned = await deps.tools.plan(call.call.name, action.args)
    if not isinstance(planned, Plan):
        return await nothing_to_change(session_id, view, call, entry, planned, deps)
    after_outside = view.tainted and planned.asks_after_outside
    if planned.page_yes == "none" and not after_outside:
        fields: JsonObject = {"decision": "allow", "rule_id": decision.rule_id}
        return await _run(session_id, view, call, entry, spec, deps, fields)
    asks = Decision("ask", OWN_PAGE, harness_texts.page_asks(planned.page_yes))
    return await _asked(session_id, view, move, action, entry, asks, spec, deps)


def _late_yes_for(
    move: RunCall, asked_hash: str, view: RunView, deps: Deps
) -> Request | None:
    # The late yes a call made again runs on, now that the model has looked.
    # A message that waits may take that yes back, so the call then goes the
    # way of any other that has to ask.
    found = view.late_yeses.get(asked_hash)
    if found is None or move.messages_waiting:
        return None
    request, late = found
    return request if late.holds_for(move.call.reply_seq, deps.clock.now()) else None


async def _on_your_yes(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
) -> Failure | None:
    # Runs a call whose own question you said yes to.
    request = call.request
    if request is None:
        raise ValueError("only a call with a question runs on your yes")
    action = _action(session_id, call, entry, spec, deps)
    refused = _refused_after_yes(action, (entry, view, spec), request, mode)
    if refused is not None:
        return await deny(session_id, view, (call, action.target), refused, deps)
    fields: JsonObject = {
        "decision": "allow",
        "rule_id": request.rule_id,
        **request.named,
    }
    if request.question_hash is not None:
        # The action, so the yes drops its own question and no other
        # action's that has the same words.
        answered = {
            "confirmed": request.question_hash,
            "confirmed_action": action.action_hash,
        }
        fields = {**fields, **answered}
    if request.changed is None:
        return await _run(session_id, view, call, entry, spec, deps, fields)
    yours = _your_version(call, request, spec, deps)
    if isinstance(yours, Decision):
        return await deny(session_id, view, (call, action.target), yours, deps)
    call, entry = yours
    # The rules are asked again, since your version may touch something else.
    # What they would ask, you have said yes to.
    action = _action(session_id, call, entry, spec, deps)
    decision = _decided(action, entry, view, spec, mode, Leaving())
    if decision.decision not in ("allow", "ask"):
        return await deny(session_id, view, (call, action.target), decision, deps)
    ran: JsonObject = {"name": action.tool, "arguments": action.args}
    return await _run(session_id, view, call, entry, spec, deps, {**fields, "ran": ran})


def _your_version(
    call: OpenCall, request: Request, spec: RunSpec, deps: Deps
) -> tuple[OpenCall, ToolEntry] | Decision:
    # The call with your changes in it and its tool's entry, or why it can't be
    # run: the link checked the changes, and an account can go since then.
    changed = request.changed
    if changed is None:
        raise ValueError("only a call you changed has a version of yours")
    part = your_version(call.call, read_may_change(request.may_change), changed)
    if isinstance(part, str):
        return Decision("deny", APPROVAL_MISMATCH, part)
    gone = is_connector_name(part.name) and not any(
        part.name in each.tools for each in spec.connector_sets
    )
    entry = next(
        (each for each in deps.tools.list_tools() if each.spec.name == part.name), None
    )
    if entry is None or gone:
        return Decision("deny", APPROVAL_MISMATCH, harness_texts.ACCOUNT_IS_GONE)
    return replace(call, call=part), entry


async def decide_and_run_reads(
    session_id: str,
    view: RunView,
    move: RunReads,
    entries: Mapping[str, ToolEntry],
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
    leaving: Sequence[Leaving],
) -> Failure | None:
    """Decide each read, and run at the same time those that need no word of yours.

    `leaving` holds what each call would send, in the calls' order. Each read
    is decided as if the ones before it had already brought in outside text,
    so none runs here that would be asked about after them. The first that
    is not simply allowed, and all after it, wait for a later pass, which
    decides them with the results in place. With fewer than two left, the
    first call goes the way of any other call.
    """
    allowed: list[DecidedRead] = []
    seen = view
    for call, sends in zip(move.calls, leaving, strict=True):
        entry = entries[call.call.name]
        action = _action(session_id, call, entry, spec, deps)
        decision = _decided(action, entry, seen, spec, mode, sends)
        asked = action.action_hash in view.server_questions
        if decision.decision != "allow" or asked:
            break
        fields: JsonObject = {"decision": "allow", "rule_id": decision.rule_id}
        allowed.append(DecidedRead(call, entry, fields))
        seen = replace(seen, tainted=seen.tainted or entry.taints)
    if len(allowed) > 1:
        return await run_reads(session_id, view, allowed, spec, deps)
    first = move.calls[0]
    alone = RunCall(first, None, move.messages_waiting)
    entry = entries[first.call.name]
    return await decide_and_run(
        session_id, view, alone, entry, spec, deps, mode, leaving[0]
    )


def _as_code_completes_it(
    session_id: str,
    move: RunCall,
    entry: ToolEntry,
    view: RunView,
    spec: RunSpec,
    attached: AttachedSheet | None,
) -> RunCall:
    # With what the model is not asked for: the marks of a standing call, or the
    # file of the sheet it named. The saved reply keeps the call as it was made.
    if attached is not None:
        return replace(move, call=attached.put_in(move.call))
    return _with_session_marks(session_id, move, entry, view, spec)


def _with_session_marks(
    session_id: str, move: RunCall, entry: ToolEntry, view: RunView, spec: RunSpec
) -> RunCall:
    # Only what a standing call sets up outlasts the session. The saved reply
    # keeps the arguments the model gave. The marks are part of the action, so
    # a yes is bound to them and the question shows them.
    if not (entry.standing or entry.own_pages):
        return move
    part = move.call.call
    if part.arguments is None:
        raise ValueError("a call whose arguments did not parse is never decided")
    if entry.own_pages:
        # What you call "this chat" is told by the harness and never by the model.
        arguments: JsonObject = {**part.arguments, "from_chat": session_id}
        call = replace(move.call, call=replace(part, arguments=arguments))
        return replace(move, call=call)
    marked = with_marks(
        part.name,
        part.arguments,
        (session_id, open_run_id(view)),
        _message_before(view, move.call.reply_seq),
        _is_kept(view, spec),
        view.tainted,
    )
    call = replace(move.call, call=replace(part, arguments=marked))
    return replace(move, call=call)


def _message_before(view: RunView, reply_seq: int) -> int | None:
    # Your newest message the reply could answer. One sent since the call was
    # made is not it, or a yes would be to another action than the one asked.
    return max((seq for seq, _ in view.your_words if seq < reply_seq), default=None)


def _is_kept(view: RunView, spec: RunSpec) -> bool:
    return spec.kept_here or view.kept_here


def _refused_after_yes(
    action: Action,
    found: tuple[ToolEntry, RunView, RunSpec],
    request: Request,
    mode: PermissionMode,
) -> Decision | None:
    # Your yes holds only for the action it was given for, and never past a
    # mode that has since become read only.
    if _asked_hash(action, *found) != request.action_hash:
        return Decision("deny", APPROVAL_MISMATCH, harness_texts.CHANGED_AFTER_YES)
    if mode == "read_only" and action.action_class != "read":
        return Decision("deny", MODE_READ_ONLY, READ_ONLY_REASON)
    return None


async def _asked(
    session_id: str,
    view: RunView,
    move: RunCall,
    action: Action,
    entry: ToolEntry,
    decision: Decision,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # A run that is no child asks you; a child asks only if its kind may.
    call = move.call
    kind = spec.sub_run_kind
    if kind is not None and not KINDS[kind].may_ask:
        shown = _shown(decision, action, view)
        return await cannot_ask(session_id, view, call, shown, spec, deps)
    if move.messages_waiting:
        # You wrote first: the reply's calls make way for the message, and
        # no question was put, so none is closed.
        return await make_way(session_id, view, deps)
    if entry.standing or entry.checked_first or entry.own_pages:
        return await _planned_then_asked(
            session_id, view, call, action, entry, decision, spec, deps
        )
    return await ask(
        session_id, view, call, (action, entry), (decision, None), spec, deps
    )


def _shown(policy: Decision, action: Action, view: RunView) -> Decision:
    # What a question shows: the server's own, when the call's server asked.
    if action.action_hash in view.server_questions:
        return server_asks_decision(policy)
    return policy


def _asked_all_the_same(view: RunView, decision: Decision) -> Decision:
    if view.trigger == HANDED:
        return always_asked(decision)
    # What the job's run was told waits for your yes, such as a change made
    # twice, is asked about, also when no rule asks here. Before its first model
    # request, a follow-up has only the calls that code made again.
    put_aside = view.trigger == FOLLOW_UP and view.step == 0
    if decision.decision != "allow" or not put_aside:
        return decision
    return Decision("ask", PUT_ASIDE, "it was put aside for your yes")


def _never_asked(
    action: Action, view: RunView, spec: RunSpec, decision: Decision
) -> Decision:
    # A look has no one to ask, and its session is shown nowhere, so a question
    # there would wait where nobody sees it. Your yes to the check covers its reads
    # as a job's does, so only a server's question can still need you.
    asks = decision.decision == "ask" or _server_waits(decision, action, view, spec)
    if spec.look is None or not asks:
        return decision
    return Decision("deny", LOOK_NEVER_ASKS, "a look asks for no yes")


async def _put_aside(
    session_id: str,
    view: RunView,
    asked: tuple[OpenCall, Action],
    entry: ToolEntry,
    shown: Decision,
    deps: Deps,
) -> Failure | None:
    # The call is as the model made it, with no marks of this run: the follow-up
    # that makes it again puts its own. One its tool would refuse is refused
    # now, while the model can still do something else.
    call, action = asked
    if entry.standing or entry.checked_first:
        planned = await deps.tools.plan(call.call.name, action.args)
        if not isinstance(planned, Plan):
            return await nothing_to_change(session_id, view, call, entry, planned, deps)
    server_asked = view.server_questions.get(action.action_hash)
    after = () if server_asked is None else (server_lines(server_asked.question),)
    most = MOST_SUMMARY_CHARS - _MORE_IN_A_FOLLOW_UP - _length(after)
    if len(summary_within(most, action, shown, call.pick).text) > most:
        return await _too_long(session_id, view, call, action, deps)
    found = await line_of(session_id, call, entry, deps)
    if isinstance(found, Failure):
        return found
    say = harness_texts.put_aside(call.call.name)
    if found is not None:
        say = harness_texts.put_aside_to_send(call.call.name, found[0].name)
    text = warned_if_repeated(view, call, say)
    payload = {
        **harness_result(call, "put_aside", text),
        "decision": "ask",
        "rule_id": shown.rule_id,
        "reason": shown.reason,
        "target": action.target,
        **put_aside_of(call, action.target),
    }
    return await _append(session_id, view, (_result(view, call, payload, deps),), deps)


async def _planned_then_asked(
    session_id: str,
    view: RunView,
    call: OpenCall,
    action: Action,
    entry: ToolEntry,
    decision: Decision,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # A call its tool would refuse, such as a fourth skill in a day or a
    # press on a part the page does not hold, is answered with no question
    # put. Planning changes nothing, so the plan is made again after your
    # yes.
    planned = await deps.tools.plan(call.call.name, action.args)
    if not isinstance(planned, Plan):
        return await nothing_to_change(session_id, view, call, entry, planned, deps)
    return await ask(
        session_id, view, call, (action, entry), (decision, planned), spec, deps
    )


def _action(
    session_id: str, call: OpenCall, entry: ToolEntry, spec: RunSpec, deps: Deps
) -> Action:
    return action_for(
        session_id,
        call,
        entry.action_class,
        target_of(call, spec, deps),
        entry.outward,
        entry.seen_by_others,
    )


def target_of(call: OpenCall, spec: RunSpec, deps: Deps) -> str:
    """Give the one short text that names what the call touches, as the policy reads it.

    Only a call whose arguments parsed is ever decided or held.
    """
    arguments = call.call.arguments
    if arguments is None:
        raise ValueError("a call whose arguments did not parse is never decided")
    if _is_memory(call, spec):
        return MEMORY_TARGET
    if _is_artifact(call, spec):
        return ARTIFACT_TARGET
    kind = kind_of_tool(call.call.name, spec.sub_runs)
    if kind is not None:
        return sub_run_target(kind)
    return deps.tools.target(call.call.name, arguments)


def _asked_hash(action: Action, entry: ToolEntry, view: RunView, spec: RunSpec) -> str:
    # A call that works on the copy as saved is asked about with that save,
    # and one whose server asked with the server's question, so the yes is
    # bound to them as well as to the action.
    saved = _saved_for(entry, view, spec)
    bound = action.action_hash
    if saved is not None:
        bound = save_bound_hash(bound, saved.commit)
    asked = view.server_questions.get(action.action_hash)
    if asked is not None:
        bound = question_bound_hash(bound, asked.hash)
    return bound


def _saved_for(entry: ToolEntry, view: RunView, spec: RunSpec) -> SavedCopy | None:
    # The save made right before the call, which the question shows. A run
    # always saves before such a call, so there is one: the next move reads
    # `saves_first` from the tools the reply was given, as `entry` is.
    if not entry.saves_first or spec.workspace is None:
        return None
    if view.saved_copy is None:
        raise ValueError("a call that saves first is decided after its save")
    return view.saved_copy


def _decided(
    action: Action,
    entry: ToolEntry,
    view: RunView,
    spec: RunSpec,
    mode: PermissionMode,
    leaving: Leaving,
    sending: Sending | HeldBefore | RunFellShort | None = None,
) -> Decision:
    if leaving.unread is not None:
        # A name may be in it, and you are told of no name here, so neither
        # the policy nor your yes can answer for it.
        _log.warning("No names were looked for: %s", leaving.unread.message)
        return Decision("deny", POLICY_ERROR, harness_texts.SAFETY_CHECK_FAILED)
    in_job = is_of_a_job(view, spec)
    agreed_skills = view.jobs_skills if in_job else frozenset[str]()
    context = PolicyContext(
        tainted=view.tainted,
        others_skill=bool(view.others_skills - agreed_skills),
        kept_here=_is_kept(view, spec),
        work_dir=spec.work_dir,
        protected=spec.protected,
        standing=entry.standing,
        own_pages=entry.own_pages,
        frozen=spec.frozen,
        started_by_mail=spec.started_by_mail,
        sub_run_kind=spec.sub_run_kind,
        shadow=spec.kind == "shadow",
        reads_off_mac=spec.reads_off_mac,
        mode=mode,
        private_details=leaving.details,
        held_back=leaving.held_back,
        repeat=view.repeats.of(action.target, action.reply_seq),
        job_line=isinstance(sending, Sending | RunFellShort),
        in_job=in_job,
        page_given=leaving.page_given,
        carried_over=leaving.carried_over is not None,
        # Nobody is there to see what a trial or a rehearsal changes.
        steered=spec.kind != "chat" or _is_steered(action, view, agreed_skills),
    )
    try:
        found = decide(action, context, spec.rules)
        if isinstance(sending, Sending) and found.rule_id == JOB_LINE:
            return sending.answer(found)
        decision = _asked_all_the_same(view, found)
        if isinstance(sending, HeldBefore):
            return sending.answer(decision)
        if isinstance(sending, RunFellShort) and found.rule_id == JOB_LINE:
            # No reading looked for what it carries over, so that is said below.
            decision = sending.answer(found)
        decision = _never_asked(action, view, spec, decision)
    except Exception:
        # The one place a bug becomes a value: a policy that raises must
        # mean the action does not run, and the run goes on to say so.
        _log.exception("The safety policy raised, so %s is refused.", action.tool)
        return Decision("deny", POLICY_ERROR, harness_texts.SAFETY_CHECK_FAILED)
    if leaving.carried_over is None or decision.decision != "ask":
        return decision
    # It asks anyway, and this is the reason you need to see.
    return replace(decision, rule_id=CARRIED_OVER, reason=leaving.carried_over)


def _is_steered(action: Action, view: RunView, agreed: frozenset[str]) -> bool:
    # A skill somebody else wrote may ask for a change of another one. That it is
    # loaded to be changed itself is what you asked for.
    its_own = action.target.removeprefix("skill:")
    return view.steered or bool(view.others_skills - agreed - {its_own})


async def _run(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    fields: JsonObject,
) -> Failure | None:
    if entry.action_class == "read":
        return await _read(session_id, view, call, entry, spec, deps, fields)
    unseen = "approval_id" not in fields
    held = unseen and needs_an_undo(call.call.name, str(fields["rule_id"]), spec.rules)
    if held and not _only_in_its_copy(call.call.name, spec):
        deps = replace(deps, tools=WithUndoOnly(deps.tools))
    return await run_change(session_id, view, call, entry, spec, deps, fields)


async def _read(
    session_id: str,
    view: RunView,
    call: OpenCall,
    entry: ToolEntry,
    spec: RunSpec,
    deps: Deps,
    fields: JsonObject,
) -> Failure | None:
    # The memory tools, the artifact tools and the tools that start a sub-run
    # run in core, and never through the tool provider.
    if _is_memory(call, spec):
        return await run_memory_call(session_id, view, call, entry, spec, deps, fields)
    if _is_artifact(call, spec):
        return await run_artifact_call(
            session_id, view, call, entry, spec, deps, fields
        )
    kind = kind_of_tool(call.call.name, spec.sub_runs)
    if kind is not None:
        return await start_sub_run(
            session_id, view, call, entry, kind, spec, deps, fields
        )
    read = DecidedRead(call, entry, fields)
    return await run_reads(session_id, view, (read,), spec, deps)


def _is_memory(call: OpenCall, spec: RunSpec) -> bool:
    return spec.memory is not None and call.call.name in MEMORY_TOOL_NAMES


def _is_artifact(call: OpenCall, spec: RunSpec) -> bool:
    return bool(spec.artifact_types) and call.call.name in ARTIFACT_TOOL_NAMES


async def deny(
    session_id: str,
    view: RunView,
    refused: tuple[OpenCall, str],
    decision: Decision,
    deps: Deps,
) -> Failure | None:
    """Save the `denied` result of a call, with its rule and reason. Nothing runs.

    `refused` is the call and what it would have touched, as the rules read
    it, which the result keeps so a client can name what was refused: no
    intent is saved for a refused call, and the target is not in its
    arguments' words.
    """
    call, target = refused
    say = _REFUSED_TEXTS.get(decision.rule_id, harness_texts.denied)
    text = say(call.call.name, decision.reason)
    if decision.others_words:
        text = f"{text}\n{harness_texts.what_a_reading_said(decision.others_words)}"
    said = harness_result(call, "denied", warned_if_repeated(view, call, text))
    payload = {
        **noted_if_refused(view, call, said),
        "decision": "deny",
        "rule_id": decision.rule_id,
        "reason": decision.reason,
        "target": target,
        **_details_kept(decision),
    }
    return await _append(session_id, view, (_result(view, call, payload, deps),), deps)


async def _too_long(
    session_id: str, view: RunView, call: OpenCall, action: Action, deps: Deps
) -> Failure | None:
    decision = Decision("deny", TOO_LONG_TO_SHOW, harness_texts.TOO_LONG_TO_READ)
    return await deny(session_id, view, (call, action.target), decision, deps)


def _details_kept(decision: Decision) -> JsonObject:
    # Saved so that the next call with one of them is known as the second,
    # and so that a yes to one lets it go out for the rest of the chat.
    if not decision.private_details:
        return {}
    return {"private_details": list(decision.private_details)}


async def _look_first(
    session_id: str, view: RunView, call: OpenCall, request: Request, deps: Deps
) -> Failure | None:
    # Nothing runs on a late yes until the model has looked again. The
    # result names the question, which is how the yes is found after it.
    waited = deps.clock.now() - datetime.fromisoformat(request.at)
    hours = round(waited / timedelta(hours=1))
    text = harness_texts.late_yes(call.call.name, hours)
    if request.changed is not None:
        text = f"{text} {harness_texts.LATE_YES_CHANGED}"
    payload = {**harness_result(call, "late_yes", text), "name": call.call.name}
    return await _append(session_id, view, (_result(view, call, payload, deps),), deps)


async def cannot_ask(
    session_id: str,
    view: RunView,
    call: OpenCall,
    decision: Decision,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Answer a child's call that would ask, when its kind may not ask. Nothing runs.

    The rule that asked is saved with the result, as a refusal's is, so
    the child's log says why the call did not run.
    """
    kind = spec.sub_run_kind
    if kind is None:
        raise ValueError("only a child's call is answered in place of a question")
    text = harness_texts.sub_run_cannot_ask(kind)
    payload = {
        **harness_result(
            call, "sub_run_cannot_ask", warned_if_repeated(view, call, text)
        ),
        "decision": "ask",
        "rule_id": decision.rule_id,
        "reason": decision.reason,
    }
    return await _append(session_id, view, (_result(view, call, payload, deps),), deps)


async def skip(
    session_id: str, view: RunView, call: OpenCall, decision: Decision, deps: Deps
) -> Failure | None:
    """Save the `shadow_skipped` result of a call in a rehearsal. Nothing runs.

    No ledger row is made, since no effect is begun.
    """
    text = warned_if_repeated(view, call, harness_texts.SHADOW_SKIPPED)
    payload = {
        **harness_result(call, "shadow_skipped", text),
        "decision": "skipped",
        "rule_id": decision.rule_id,
        "reason": decision.reason,
    }
    return await _append(session_id, view, (_result(view, call, payload, deps),), deps)


async def ask_together(
    session_id: str,
    view: RunView,
    changes: Sequence[Change],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save one question for several changes of a reply, in their order.

    It has the first one's fields, as a question for it alone would, and
    those of the others beside them. Its yes, no and closing are for all.
    """
    first = changes[0]
    # Together, since each may wait a few seconds for its service.
    places = await asyncio.gather(
        *(goes_to(each.action.tool, each.action.args, deps) for each in changes)
    )
    now = deps.clock.now()
    asked: JsonObject = {
        **_named(first.call, deps.ids.new_id()),
        "action_hash": first.action.action_hash,
        "expires_at": utc_text(now + timedelta(milliseconds=spec.approval_ms)),
        "only_on_mac": False,
        **_told(first.action, first.decision),
        **shared_fields(changes, places, spec),
    }
    cause = first.call.reply_id
    event = in_run(view, utc_text(now), APPROVAL_ASKED, asked, cause=cause)
    return await _append(session_id, view, (event,), deps)


def _named(call: OpenCall, approval_id: str) -> JsonObject:
    return {
        "reply_seq": call.reply_seq,
        "call_index": call.place,
        "call_id": call.call.id,
        "approval_id": approval_id,
    }


def _told(action: Action, shown: Decision) -> JsonObject:
    # Saved with the question so the question can be shown as it was asked,
    # before any intent of the call is saved.
    return {
        "rule_id": shown.rule_id,
        "reason": shown.reason,
        "action_class": action.action_class,
        "outward": action.outward,
        "seen_by_others": action.seen_by_others,
        # What the call would touch, as the rules read it, so a client can
        # title the question without the summary's argument lines.
        "target": action.target,
    }


async def ask(
    session_id: str,
    view: RunView,
    call: OpenCall,
    called: tuple[Action, ToolEntry],
    decided: tuple[Decision, Plan | None],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    """Save the question for a call. In a trial or a rehearsal, save its answer too.

    In a rehearsal the answer is no: nobody is there to answer, and only a
    read is ever asked about in one, since its changes are skipped. A
    call on the saved copy shows that save too, and the yes is bound to it.
    So does a call whose server asked a question, with the server's words.

    A long text is cut in the question, which is then answered in the app, where
    it is shown whole. One that is too long for what else it shows is not asked,
    and the call is refused. A question nobody has answered goes into the outbox on
    the next pass, which waits for it. `decided` is the policy's decision and the tool's
    plan, when it made one: what it shows whole is saved with the question.
    """
    action, entry = called
    decision, plan = decided
    # `decision` is the policy's own, which says what code may answer;
    # `shown` is what you are shown, the server's question when it asked.
    shown = _shown(decision, action, view)
    saved = _saved_for(entry, view, spec)
    server_asked = view.server_questions.get(action.action_hash)
    said = () if plan is None or plan.said is None else (f"  {escaped(plan.said)}",)
    asks = () if server_asked is None else (server_lines(server_asked.question),)
    most = MOST_SUMMARY_CHARS - _length((*said, *asks))
    kept = most if saved is None else most - _ROOM_FOR_A_SAVE
    card = summary_within(kept, action, shown, call.pick)
    save: tuple[str, ...] = ()
    if saved is not None:
        room = most - len(card.text) - 1
        lines = await _saved_shown(saved, action.target, spec, room, deps)
        if isinstance(lines, Failure):
            return lines
        save = (lines,)
    summary = "\n".join((card.text, *said, *save, *asks))
    if len(summary) > MOST_SUMMARY_CHARS:
        return await _too_long(session_id, view, call, action, deps)
    place = await goes_to(action.tool, action.args, deps)
    now = deps.clock.now()
    at = utc_text(now)
    approval_id = deps.ids.new_id()
    # A page the session read may have chosen what this call sends to
    # someone other than you.
    steered = action.seen_by_others and view.tainted
    needed = yes_needed(_asked_call(action, entry, view, plan))
    deletes = deletes_for_good(action, shown.rule_id)
    asked: JsonObject = {
        **_named(call, approval_id),
        "action_hash": _asked_hash(action, entry, view, spec),
        "summary": summary,
        "expires_at": utc_text(now + timedelta(milliseconds=spec.approval_ms)),
        "code_reason": needed.reason,
        "deletes": deletes,
        "sensitive": deletes or _gives_power(plan),
        # What the summary leaves out is shown whole in the app alone.
        "only_on_mac": needed.only_on_mac or not card.whole,
        **_told(action, shown),
        **place,
        **attached_of(call, entry),
        **_details_kept(decision),
    }
    if needed.reason is not None:
        asked = {**asked, **_rule_offered(action, shown, view, spec)}
    if plan is not None and plan.whole is not None:
        asked = {**asked, "whole": plan.whole}
    # Its server asked about the very call it was sent, so no other will do.
    if server_asked is not None:
        asked = {**asked, "question_hash": server_asked.hash}
    else:
        asked = {**asked, **_changeable(call, entry, spec)}
    batch = [in_run(view, at, APPROVAL_ASKED, asked, cause=call.reply_id)]
    refused = steered or server_asked is not None
    answered = _answered_at_once(approval_id, decision, refused, spec)
    if answered is not None:
        batch.append(
            in_run(
                view,
                at,
                APPROVAL_ANSWERED,
                answered,
                cause=event_id_for(session_id, view.last_seq + 1),
                event_id=automatic_answer_id(approval_id),
            )
        )
    return await _append(session_id, view, batch, deps)


def _length(lines: Sequence[str]) -> int:
    # With the line's end before each.
    return sum(len(line) + 1 for line in lines)


def _changeable(call: OpenCall, entry: ToolEntry, spec: RunSpec) -> JsonObject:
    changeable = may_change(call.pick, entry, spec)
    return {} if changeable is None else {"may_change": changeable}


def _rule_offered(
    action: Action, shown: Decision, view: RunView, spec: RunSpec
) -> JsonObject:
    """Give the rule an "Always allow" would add, or nothing where none is offered.

    A rule gives more power, so it is offered only where a press on the phone is
    not enough, and never where a page or someone else's skill may have chosen the
    command.
    """
    kept = command_to_allow(action, shown, spec.rules)
    if kept is None or view.tainted or view.others_skills:
        return {}
    return {"always": list(kept)}


async def _saved_shown(
    saved: SavedCopy, target: str, spec: RunSpec, room: int, deps: Deps
) -> str | Failure:
    # The diff is read from its blob; a store that fails is returned, and
    # the next pass asks again.
    diff: str | None = None
    if saved.diff is not None:
        got = await deps.blobs.get(saved.diff)
        if isinstance(got, Failure):
            return got
        diff = got.decode("utf-8", "replace")
    runner_files = () if spec.tests is None else spec.tests.runner_files
    return saved_change_text(saved, target, diff, runner_files, room)


def answered_payload(approval_id: str, answer: str, by: str) -> JsonObject:
    """Give the payload of an answer that came from no channel of yours.

    It came from no place, was not marked unexpected and brought no proof,
    so those are written empty.
    """
    return {
        "approval_id": approval_id,
        "answer": answer,
        "answered_by": by,
        "channel": None,
        "unexpected": False,
        "proof": None,
    }


def _answered_at_once(
    approval_id: str,
    decision: Decision,
    code_refuses: bool,
    spec: RunSpec,
) -> JsonObject | None:
    # The answer saved with the question when no person answers it.
    match spec.kind:
        # A comment's only tool is one its own table allows, so it asks nothing.
        case "chat" | "comment" | "handed":
            return None
        case "shadow":
            answer, by = "no", "shadow"
        case "trial":
            # Code is not a person: a yes from it to a call a page may have
            # steered would send the page's choice of data off this Mac,
            # whatever rule asked, and one to a job or a skill would leave the
            # trial's choice standing. Such a call is asked by a standing
            # rule, or as steered. A server's question is put to a person
            # only, since the server takes the yes as yours. A trial runs
            # under Auto, so with a table that allows reads, a page read, a
            # reader's start included, is not asked at all.
            # A private detail is yours alone to let out, or to carry over.
            yours = (*STANDING_RULES, PRIVATE_DETAIL, CARRIED_OVER)
            refused = code_refuses or decision.rule_id in yours
            answer, by = ("no" if refused else "yes"), "bench"
    return answered_payload(approval_id, answer, by)


async def enqueue_question(
    session_id: str, request: Request, deps: Deps, sub_run_kind: str | None
) -> Outbound | Failure:
    """Put the question in the outbox, under the id of its request. Again is a no-op.

    It goes with what a channel with buttons shows. A channel without
    them shows its text, which takes a typed yes or no. A question of a
    sub-run's child, whose kind is `sub_run_kind`, says first whose it is.
    """
    if sub_run_kind is None:
        summary = request.summary
        text = question_text(summary, request.expires_at)
    else:
        summary = f"{ASKED_BY_SUB_RUN.format(kind=sub_run_kind)}\n{request.summary}"
        text = child_question_text(sub_run_kind, request.summary, request.expires_at)
    ask = ApprovalAsk(
        approval_id=request.approval_id,
        summary=summary,
        code_reason=request.code_reason,
        expires_at=request.expires_at,
        message_sets_aside=sub_run_kind is None,
        only_on_mac=request.only_on_mac,
    )
    question = Outbound(
        out_id=out_id_for(session_id, request.seq),
        session_id=session_id,
        kind="approval_request",
        text=text,
        approval=ask,
    )
    queued = await deps.outbox.enqueue(question)
    return queued if isinstance(queued, Failure) else question


async def save_answer(
    session_id: str, view: RunView, move: SaveAnswer, deps: Deps
) -> Failure | None:
    """Save your answer, with the event id of the message it came from.

    It names the channel it came from, whether you said you did not expect
    the question, and the proof a yes came with.

    So the message's inbox row is marked as used on the next pass, as a
    message already in the log is, and it never reaches the model.
    """
    request = _request_of(move.call)
    inbound = move.row.inbound
    answered: JsonObject = {
        **answered_payload(request.approval_id, move.answer, "you"),
        "channel": inbound.channel,
        # Only a no can say the question was not expected.
        "unexpected": move.answer == "no" and inbound.unexpected,
        "proof": None if move.proof is None else to_plain(move.proof),
    }
    if inbound.changes:
        answered = {**answered, "changes": to_plain(inbound.changes)}
    event = in_run(
        view,
        utc_text(deps.clock.now()),
        APPROVAL_ANSWERED,
        answered,
        cause=event_id_for(session_id, request.seq),
        event_id=inbound_event_id(inbound.channel, inbound.native_id),
    )
    return await _append(session_id, view, (event,), deps)


async def close_question(
    session_id: str, view: RunView, move: SetAside | Expire, deps: Deps
) -> Failure | None:
    """Close a question with nothing run: its notice, then one closing batch.

    Both closings put their notice under the question's one closing id, so
    the outbox keeps whichever was put first and refuses the other. A pass
    that finds the other one there, after a kill between a notice and its
    batch, makes that closing instead, so you are told of one ending and it
    is the one saved.
    """
    queued = await deps.outbox.enqueue(_closing_notice(session_id, move))
    if isinstance(queued, Failure):
        if queued.kind != "conflict":
            return queued
        move = _other_closing(view, move)
    at = utc_text(deps.clock.now())
    match move:
        case SetAside():
            batch = _set_aside_batch(session_id, view, move, at)
        case Expire():
            batch = _expired_batch(session_id, view, move.call, at)
    return await _append(session_id, view, batch, deps)


def _closing_notice(session_id: str, move: SetAside | Expire) -> Outbound:
    match move:
        case SetAside():
            seq = move.request.seq
            text = set_aside_text(move.calls[0].call.name)
        case Expire():
            request = _request_of(move.call)
            seq = request.seq
            text = closed_text(move.call.call.name, request.expires_at)
    return Outbound(
        out_id=closed_out_id(session_id, seq),
        session_id=session_id,
        kind="notice",
        text=text,
    )


def _other_closing(view: RunView, move: SetAside | Expire) -> SetAside | Expire:
    # The asked call is the reply's first open call, in either move.
    match move:
        case SetAside():
            return Expire(move.calls[0])
        case Expire():
            return SetAside(view.open_calls, _request_of(move.call))


def _set_aside_batch(
    session_id: str, view: RunView, move: SetAside, at: str
) -> tuple[NewEvent, ...]:
    # The calls are answered `superseded`, so the message is taken into the
    # run on the next pass.
    request = move.request
    closing = in_run(
        view,
        at,
        APPROVAL_SUPERSEDED,
        {"approval_id": request.approval_id, "by": "message"},
        cause=event_id_for(session_id, request.seq),
    )
    return (closing, *_superseded(view, move.calls, at))


def _expired_batch(
    session_id: str, view: RunView, call: OpenCall, at: str
) -> tuple[NewEvent, ...]:
    # Every call that shares the question is answered with it.
    request = _request_of(call)
    results: list[NewEvent] = []
    for each in view.open_calls:
        if each.request is None or each.request.approval_id != request.approval_id:
            continue
        text = harness_texts.expired(each.call.name)
        payload = harness_result(each, "expired", warned_if_repeated(view, each, text))
        results.append(in_run(view, at, TOOL_RESULT, payload, cause=each.reply_id))
    return (
        in_run(
            view,
            at,
            APPROVAL_EXPIRED,
            {"approval_id": request.approval_id},
            cause=event_id_for(session_id, request.seq),
        ),
        *results,
    )


async def make_way(session_id: str, view: RunView, deps: Deps) -> Failure | None:
    """Answer each open call of the reply `superseded`, for a message that came first.

    It is the move of a call that would ask while a message waits, and of
    one held while you keep all work on this Mac when a row comes. No
    question was put, so there is none to close and no notice.
    """
    at = utc_text(deps.clock.now())
    return await _append(session_id, view, _superseded(view, view.open_calls, at), deps)


def _superseded(
    view: RunView, calls: tuple[OpenCall, ...], at: str
) -> tuple[NewEvent, ...]:
    results: list[NewEvent] = []
    for call in calls:
        text = harness_texts.superseded(call.call.name)
        payload = harness_result(
            call, "superseded", warned_if_repeated(view, call, text)
        )
        results.append(in_run(view, at, TOOL_RESULT, payload, cause=call.reply_id))
    return tuple(results)


def _request_of(call: OpenCall) -> Request:
    if call.request is None:
        raise ValueError(f"the call {call.call.id} has no question")
    return call.request


def _result(view: RunView, call: OpenCall, payload: JsonObject, deps: Deps) -> NewEvent:
    at = utc_text(deps.clock.now())
    return in_run(view, at, TOOL_RESULT, payload, cause=call.reply_id)


async def _append(
    session_id: str, view: RunView, batch: Sequence[NewEvent], deps: Deps
) -> Failure | None:
    saved = await deps.log.append(session_id, batch, view.last_seq)
    return saved if isinstance(saved, Failure) else None
