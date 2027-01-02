"""The loop: one call carries a session's run on, pass by pass, from what is saved."""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.account_calls import USE_ACCOUNT_TOOL
from lamplighter.core.account_step import not_picked_text
from lamplighter.core.approval_step import (
    Waiting,
    close_question,
    decide_and_run,
    decide_and_run_reads,
    enqueue_question,
    goes_by_the_line,
    make_way,
    save_answer,
)
from lamplighter.core.artifact_tools import (
    artifact_entries,
    job_artifact_entries,
    with_artifacts,
)
from lamplighter.core.asking import ASKING_TOOLS, HAND_OVER, with_asking
from lamplighter.core.asking_checks import Heard
from lamplighter.core.asking_tools import AskingRead, WithAsking
from lamplighter.core.attached_sheet import AttachedSheet, attached_sheet
from lamplighter.core.carried_over import carried_over
from lamplighter.core.check_step import run_check
from lamplighter.core.connect_app import (
    CONNECT_APP,
    ConnectRead,
    WithConnecting,
    with_connect_app,
)
from lamplighter.core.connector_grant import (
    app_opened_by,
    loaded_before_reply,
    loaded_sets,
)
from lamplighter.core.context_step import context_step
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.decision_mode import decision_mode
from lamplighter.core.effect_step import nothing_to_change, settle_effect
from lamplighter.core.files_here import FilesReader, WithFilesHere
from lamplighter.core.given_addresses import SEARCH_THE_WEB, texts_that_give
from lamplighter.core.handed_call import HANDED
from lamplighter.core.harness_texts import (
    kept_here_no_model_notice,
    no_key_notice,
    no_model_notice,
    private_no_model_notice,
)
from lamplighter.core.heard import (
    heard_in,
    look_elsewhere_refusal,
    unknown_address_refusal,
    wrong_day_refusal,
    wrong_moment_refusal,
)
from lamplighter.core.hold_step import Holding, hold
from lamplighter.core.job_ending import END_JOB, WithJobEnd, with_end_job
from lamplighter.core.job_sends import (
    HeldBefore,
    RunFellShort,
    Sending,
    held_before,
    sending_of,
)
from lamplighter.core.live_path import live_path
from lamplighter.core.look_ending import (
    END_LOOK,
    END_LOOK_ENTRY,
    answer_look,
    look_tools,
)
from lamplighter.core.model_choice import Choice, Keep, NoModel
from lamplighter.core.model_wait import AwaitingModel, awaiting
from lamplighter.core.next_move import (
    AnswerCall,
    AwaitSignIn,
    CallModel,
    CarryChild,
    CloseRun,
    DropPress,
    DropStops,
    DropTakenBack,
    EndRun,
    Escalate,
    Expire,
    FinishRouting,
    FinishUndo,
    Hold,
    Idle,
    LapseHold,
    MakeWay,
    MarkWorkspace,
    Move,
    RunCall,
    RunCheck,
    RunReads,
    SaveAnswer,
    SaveSignedIn,
    SaveWorkspace,
    ScreenResults,
    SetAside,
    SettleEffect,
    StartRun,
    TakeMessages,
    UseUp,
    Wait,
    WakeTest,
    calls_after,
    ends_the_open_run,
    next_move,
    starts_work,
)
from lamplighter.core.not_taken import drop_press, use_up
from lamplighter.core.open_account import WithOpenings, request_tools, run_entries
from lamplighter.core.page_given import page_given
from lamplighter.core.policy import Decision
from lamplighter.core.proofs_taken import ProofsNow
from lamplighter.core.questions_in_a_row import questions_in_a_row
from lamplighter.core.rehearsals import rehearsal_tools
from lamplighter.core.right_of_way import (
    GaveWay,
    another_was_answered,
    is_paused,
    may_call_here,
)
from lamplighter.core.route_step import is_private, profiles, route_step
from lamplighter.core.routing import (
    finish_routing,
    start_run,
    take_messages,
    use_up_with_no_run,
)
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_ending import close_run, end_run
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_tools import run_tools
from lamplighter.core.run_view import OpenCall, RunView, view_of
from lamplighter.core.save_step import mark_workspace, save_workspace
from lamplighter.core.screen_move import screen_results
from lamplighter.core.second_reading import (
    is_read_again,
    not_asked_refusal,
    read_again,
)
from lamplighter.core.send_back_step import send_back
from lamplighter.core.send_step import read_before_sending
from lamplighter.core.shared_card import NextCall
from lamplighter.core.shared_words import Leaving, leaving
from lamplighter.core.sign_in_step import (
    await_sign_in,
    save_signed_in,
    sign_ins_now,
)
from lamplighter.core.sign_in_wait import AwaitingSignIn
from lamplighter.core.sub_run_carry import carry_child
from lamplighter.core.tests_check import run_tests_check
from lamplighter.core.tool_descriptions import described
from lamplighter.core.tool_step import answer_call
from lamplighter.core.turned import Turned
from lamplighter.core.undo_step import finish_undo
from lamplighter.core.wake_step import wake_test
from lamplighter.ports import (
    TESTS_PREFIX,
    Event,
    Failure,
    InboxEntry,
    ToolEntry,
    ToolResult,
    ToolSpec,
    utc_text,
    visible_within,
)
from lamplighter.ports.owner_records import PermissionMode

_SOURCE = "run_turn"
# Room in a record for what `reply_ready` holds besides the reply: the
# footer and the run's detail. The same room a tool's result is given.
_REPLY_ROOM = 65_536
CUT_REPLY = "\n[Cut here: the reply grew as its hidden characters were shown.]"


async def run_turn(session_id: str, spec: RunSpec, deps: Deps) -> Turned:
    """Carry the session on until a run ends, waits for you, or nothing is left to do.

    Callers can rely on this:

    - With no open run, no pending undo and no pending inbox row for the
      session, it returns None and appends nothing. It also returns None,
      once the stops and presses ahead are used up, when the session has
      had no run and its first message asks for a copy that `spec` has
      not got: that message is left for a turn with one. A job's brief is
      left so by the spec of your chats, and your message by a job's.
    - A pending undo is carried out to its end before anything else, so
      no run starts while one is pending.
    - A message you changed ends the open run as a stop does, and then
      starts a run of its own. That run's requests hold nothing of the
      message it replaces or of what came after it, and the log keeps both.
    - A message you took back is used up before any other row, with no
      run: routed to the session's newest event, or to its
      `session_started` when it had none. No run, question or copy reads it.
    - It ends at most one run, and returns that run's `TurnEnd` as soon as
      its `run_end` is saved. If more messages wait, the caller calls again.
    - It returns `Waiting` when a question to you is open and nothing has
      answered it, once the question is in the outbox. The caller shows it
      and calls again when a message arrives or the question closes. A
      trial never waits: the bench answers each question as it is put.
    - It returns `Holding` when you keep all work on this Mac and the run's
      next call would send something off it, once the hold is saved. The
      call has not run, and no question was put for it. The caller calls
      again when you switch the hold off, when a message arrives, or at
      the hold's `until`, when a job's held call is given up. A rehearsal,
      which never waits, gives such a call up at once. A caller whose
      `deps.keep_here` says no never gets it.
    - It returns `AwaitingModel` when no model can answer now, and one the
      run may use is on `deps.coming`. The caller calls again once that
      model is here or its download failed, or when a message arrives. A
      rehearsal never waits.
    - It returns `AwaitingSignIn` when a call was refused because the sign-in
      of its account ended, once the wait is saved. The caller calls again
      after you may have signed in, when a message arrives, or at the wait's
      `until`. Signed in, the model is told so and makes the call again; after
      a message, or at `until`, the run goes on without it. A rehearsal never
      waits, and nor does a caller with no `deps.sign_in_state`.
    - It returns `GaveWay` when a chat has the models of this Mac and the
      run's next call is of one of them, before anything of that call is
      saved. The caller calls again when the chat's turn is over. It returns
      it too before any move that starts work while you have all work paused,
      and what a stop or a saved change needs is still done. A chat's run
      returns it before such a move once you have answered another chat's
      question. A caller with no `deps.way` never gets it.
    - A rehearsal, a run whose spec's kind is `shadow`, never waits and
      puts nothing in the outbox: its questions are answered no as they are
      put, and its reply and notices stay in its log.
    - A `Failure` from a store ends the call and is returned as it is. What
      was saved stays saved, and the next call carries on from there.
    - After a kill at any moment, the next call carries on. A tool call that
      had started is never run again, and no message is lost or saved twice.
    - The same saved events, inbox rows, model replies, clock and ids give
      the same events, byte for byte.
    - A second call for a session this process is already running returns
      `conflict` and writes nothing.
    - Reads of one reply that wait on services outside run at the same time,
      while the reply has no change left. Their results are saved in the
      order the model asked. Every other call runs alone.
    - A run uses one config id from its start to its end.
    - A review's reply, a run in a copy of mode `review`, is sent with each
      hidden character shown as its code point. It is cut, with a note, only
      when the shown reply could outgrow a record of the store.
    - An exception out of it is a bug.
    """
    if not deps.running.begin(session_id):
        return Failure(
            kind="conflict",
            effect="none",
            message=f"Session {session_id} is already being run.",
            source=_SOURCE,
        )
    try:
        return await _passes(session_id, spec, deps)
    finally:
        if deps.folder_turns is not None:
            deps.folder_turns.let_go(session_id)
        deps.running.end(session_id)


def _listed(spec: RunSpec, deps: Deps) -> tuple[ToolEntry, ...]:
    # The tools a run's model is told of, which are the ones it can call.
    # A rehearsal lists no sub-run's tool: a child is a run of its own,
    # which writes your store and whose changes no rehearsal skips.
    shadow = spec.kind == "shadow"
    if spec.look is not None:
        # A look has its own few reads and nothing beside them.
        listed = look_tools(deps.tools.list_tools(), spec, spec.look)
        return described(listed, dict(spec.tool_descriptions))
    provided = run_tools(
        deps.tools.list_tools(),
        spec.memory,
        () if shadow else spec.sub_runs,
        spec.sub_run_output_cap,
        spec.site_names,
    )
    if spec.for_job:
        provided = with_end_job(provided)
    if spec.for_job and not shadow:
        provided = with_connect_app(provided)
    if spec.artifact_types:
        entries = job_artifact_entries if spec.for_job else artifact_entries
        provided = with_artifacts(provided, entries(spec.artifact_types))
    if spec.kind != "chat" or not spec.asks_you:
        provided = tuple(filter(_needs_no_chat_with_you, provided))
    if spec.asks_you and not shadow:
        # A rehearsal has no one to answer.
        provided = with_asking(provided)
    listed = described(provided, dict(spec.tool_descriptions))
    return rehearsal_tools(listed) if shadow else listed


def _needs_no_chat_with_you(entry: ToolEntry) -> bool:
    # Only a chat with you changes Lamplighter itself. Anything else may look, what
    # goes on with a change a job put aside too: no message of yours is there.
    changes_it = entry.own_pages and entry.action_class != "read"
    return not changes_it and not entry.only_with_you


def tools_of_a_new_chat(spec: RunSpec, deps: Deps) -> tuple[ToolSpec, ...]:
    """Give the tools that the first request of a chat on `spec` lists."""
    loaded = loaded_sets(spec.connector_sets, spec.preloaded_sets, ())
    return request_tools(run_entries(_listed(spec, deps), spec, loaded), spec)


async def _passes(session_id: str, spec: RunSpec, deps: Deps) -> Turned:
    listed = _listed(spec, deps)
    events: list[Event] = []
    while True:
        read = await _read_pass(session_id, events, spec.private, deps)
        if isinstance(read, Failure):
            return read
        view, rows, now, read_limits = read
        # An opened account's tools can be called from the next reply on, so
        # what may be called is worked out again each pass. The newest reply's
        # calls are checked against what its request offered.
        granted = spec.connector_sets, spec.preloaded_sets
        live = live_path(events)
        shown = _by_name(run_entries(listed, spec, loaded_before_reply(*granted, live)))
        entries = _by_name(run_entries(listed, spec, loaded_sets(*granted, live)))
        caps, out_of_use, keep_here, proofs = read_limits
        sign_ins = await sign_ins_now(view.sign_in_need, deps)
        move = next_move(
            view,
            rows,
            spec,
            shown,
            now,
            caps,
            out_of_use,
            keep_here,
            proofs=proofs,
            sign_ins=sign_ins,
        )
        if isinstance(move, Idle):
            return None
        _let_the_folder_go(session_id, move, deps)
        steps_aside = await _steps_aside(session_id, move, deps)
        if steps_aside is not None:
            return steps_aside
        if isinstance(move, CloseRun):
            return await close_run(
                session_id, view, move.ending, move.stops, spec, deps
            )
        if isinstance(move, Wait | Hold | AwaitSignIn):
            return await _wait_for_you(session_id, view, move, spec, deps)
        if isinstance(move, CarryChild):
            # The child's question is this run's: its wait is given back.
            carried = await carry_child(session_id, view, move, spec, deps, run_turn)
            if carried is not None:
                return carried
            continue
        stopped = await _carry_out(
            session_id, view, move, tuple(events), listed, shown, entries, spec, deps
        )
        if stopped is not None:
            return stopped


async def _steps_aside(
    session_id: str, move: Move, deps: Deps
) -> GaveWay | Failure | None:
    # Only before work begins: what has begun is saved and settled first.
    if not starts_work(move):
        return None
    if is_paused(deps.way):
        return GaveWay(session_id, "you_resume")
    answered = await another_was_answered(deps.way)
    if isinstance(answered, Failure):
        return answered
    return GaveWay(session_id, "your_answer_is_taken") if answered else None


def _let_the_folder_go(session_id: str, move: Move, deps: Deps) -> None:
    # A change that waited for its turn in the work folder is decided again
    # with the turn kept for it. Any other step needs no turn, and one such
    # as a model call would hold up the others' changes for minutes.
    if deps.folder_turns is not None and not isinstance(move, RunCall):
        deps.folder_turns.let_go(session_id)


async def _read_pass(
    session_id: str, events: list[Event], kept: bool, deps: Deps
) -> tuple[RunView, list[InboxEntry], str, "_Limits"] | Failure:
    """Read what one pass decides on: the view, the rows, the time and the limits.

    New events are added to `events`, which the loop keeps across passes.
    `kept` says that the turn's run is kept on this Mac.
    """
    # Cleared before the inbox is read: a stop saved before this finds
    # its row in the read, and one saved after sets the flag again.
    deps.running.clear_stop(session_id)
    known = events[-1].seq if events else 0
    new = await deps.log.read(session_id, known)
    if isinstance(new, Failure):
        return new
    events.extend(new)
    pending = await deps.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    is_open = view.run_id is not None
    rows = [
        row
        for row in pending
        if row.inbound.conversation == session_id
        and (kept or _needs_no_model(row, is_open))
    ]
    # Read once for the pass, so every check of it sees one time.
    now = utc_text(deps.clock.now())
    limits = await _limits(deps)
    if isinstance(limits, Failure):
        return limits
    return view, rows, now, limits


def _needs_no_model(row: InboxEntry, is_open: bool) -> bool:
    # A message kept on this Mac is left for a run that is kept here too. One you
    # took back is used up with no model reading it, and one that replaces an
    # earlier message first ends the open run, as a stop does.
    ends_it = is_open and ends_the_open_run(row.inbound)
    return row.taken_back or ends_it or not row.inbound.private


# What a pass reads once: the caps reached, the configs out of use, the
# hold of all work on this Mac, and the proofs a strong yes is taken with.
type _Limits = tuple[CapsReached, frozenset[str], bool, ProofsNow]


async def _limits(deps: Deps) -> _Limits | Failure:
    # Read each pass, so a cap reached, a config taken out of use, the
    # hold switched on or off, or a key anchored while the run waits is
    # seen before its next step.
    caps = await deps.daily_cap()
    if isinstance(caps, Failure):
        return caps
    out_of_use = await deps.out_of_use()
    if isinstance(out_of_use, Failure):
        return out_of_use
    return caps, out_of_use, deps.keep_here(), deps.proofs()


async def _carry_out(
    session_id: str,
    view: RunView,
    move: Move,
    events: tuple[Event, ...],
    listed: tuple[ToolEntry, ...],
    shown: Mapping[str, ToolEntry],
    entries: Mapping[str, ToolEntry],
    spec: RunSpec,
    deps: Deps,
) -> AwaitingModel | GaveWay | Failure | None:
    # `listed` is every tool's entry, `shown` the ones the newest reply could
    # call, and `entries` the ones the next can.
    tools = request_tools(tuple(entries.values()), spec)
    match move:
        case (
            FinishRouting()
            | DropStops()
            | DropTakenBack()
            | WakeTest()
            | StartRun()
            | TakeMessages()
        ):
            return await _routing_move(session_id, view, move, spec, deps)
        case CallModel() | Escalate() | ScreenResults() | SaveSignedIn():
            return await _model_move(session_id, view, move, events, tools, spec, deps)
        case RunCall() | RunReads() | SettleEffect():
            return await _tool_move(
                session_id, view, move, events, listed, shown, spec, deps
            )
        case SaveAnswer() | SetAside() | Expire() | MakeWay() | LapseHold():
            return await _question_move(session_id, view, move, deps)
        case UseUp() | DropPress():
            return await _row_move(session_id, view, move, events, deps)
        case AnswerCall():
            # An unknown tool's answer names the tools its reply could see.
            seen = tuple(entry.spec for entry in shown.values())
            return await answer_call(
                session_id, view, move.call, move.harness, seen, deps
            )
        case RunCheck() | FinishUndo() | EndRun():
            return await _closing_move(session_id, view, move, events, spec, deps)
        case MarkWorkspace() | SaveWorkspace():
            return await _copy_move(session_id, view, move, spec, deps)
        case Idle() | CloseRun() | Wait() | Hold() | AwaitSignIn() | CarryChild():
            raise ValueError("the loop itself handles this move")


async def _wait_for_you(
    session_id: str,
    view: RunView,
    move: Wait | Hold | AwaitSignIn,
    spec: RunSpec,
    deps: Deps,
) -> Waiting | Holding | AwaitingSignIn | Failure:
    # The moves after which the run can only wait: for your answer, for the
    # end of the hold, or for your sign-in.
    match move:
        case Wait():
            return await _wait(session_id, view, move, spec, deps)
        case Hold():
            return await hold(session_id, view, move, spec, deps)
        case AwaitSignIn():
            return await await_sign_in(session_id, view, move, deps)


async def _closing_move(
    session_id: str,
    view: RunView,
    move: RunCheck | FinishUndo | EndRun,
    events: tuple[Event, ...],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # The moves that close a piece of work: a run's check and end, or an undo.
    match move:
        case RunCheck():
            return await _check(session_id, view, move, events, spec, deps)
        case FinishUndo():
            return await finish_undo(session_id, view, move.pending, deps)
        case EndRun():
            return await _end_in_copy(session_id, view, move, spec, deps)


async def _check(
    session_id: str,
    view: RunView,
    move: RunCheck,
    events: tuple[Event, ...],
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # A reply that goes back to the model is not the run's last, so nothing
    # is checked yet.
    if move.may_send_back:
        sent = await send_back(session_id, view, move, events, spec, deps)
        if sent is not False:
            return sent if isinstance(sent, Failure) else None
    if view.check.name.startswith(TESTS_PREFIX):
        return await run_tests_check(session_id, view, move, spec, deps)
    return await run_check(session_id, view, move, deps)


async def _row_move(
    session_id: str,
    view: RunView,
    move: UseUp | DropPress,
    events: tuple[Event, ...],
    deps: Deps,
) -> Failure | None:
    # The moves that use up a waiting row that answers nothing.
    if isinstance(move, UseUp):
        return await use_up(session_id, view, move, events, deps)
    return await drop_press(session_id, view, move, events, deps)


async def _copy_move(
    session_id: str,
    view: RunView,
    move: MarkWorkspace | SaveWorkspace,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # Only a run in a copy is given these moves, so its spec has the copy.
    handle = spec.workspace
    if handle is None:
        raise ValueError("only a run in a copy saves or marks it")
    if isinstance(move, MarkWorkspace):
        return await mark_workspace(session_id, view, handle, move, deps)
    return await save_workspace(session_id, view, handle.workspace_id, deps)


async def _model_move(
    session_id: str,
    view: RunView,
    move: CallModel | Escalate | ScreenResults | SaveSignedIn,
    events: tuple[Event, ...],
    tools: tuple[ToolSpec, ...],
    spec: RunSpec,
    deps: Deps,
) -> AwaitingModel | GaveWay | Failure | None:
    if isinstance(move, Escalate):
        return await _escalate(session_id, view, move, spec, deps)
    if isinstance(move, SaveSignedIn):
        return await save_signed_in(session_id, view, move, deps)
    # The screen reads each new tainting result before any model sees it.
    if isinstance(move, ScreenResults):
        return await screen_results(session_id, view, move, spec, deps)
    # A new choice ends the move. The loop builds the view again, and the
    # next move calls the model it names. With no model above to move to,
    # a move on a share used carries on with the run's model.
    free_only = move.spent is not None
    answer = await route_step(session_id, view, spec, deps, move.signal, free_only)
    match answer:
        case Failure():
            return answer
        case Choice() | None:
            return None
        case NoModel():
            known = profiles(spec)
            wait = awaiting(session_id, view, spec, answer.ladder, known, deps)
            if wait is not None:
                return wait
            ending = move.spent or _no_model_end(view, spec, deps, answer)
            return await _end_in_copy(session_id, view, ending, spec, deps)
        case Keep():
            if _calls_here(view, spec) and not may_call_here(deps.way):
                return GaveWay(session_id, "the_chat_is_done")
            return await context_step(session_id, view, events, tools, spec, deps)


def _calls_here(view: RunView, spec: RunSpec) -> bool:
    if view.route is None:
        raise ValueError("a model is kept only after the run chose one")
    return spec.model(view.route.model).profile.stays_on_mac


def _no_model_end(view: RunView, spec: RunSpec, deps: Deps, answer: NoModel) -> EndRun:
    # A private session says so first: it stays private whatever the switch.
    if is_private(view, spec):
        notice = private_no_model_notice(len(answer.ladder))
        return EndRun("failed", "no_model", "notice", notice)
    if deps.keep_here():
        notice = kept_here_no_model_notice(len(answer.ladder))
        return EndRun("failed", "no_model", "notice", notice)
    # Only a hosted model ever has no client, and only for want of its key.
    keyless = [name for name in answer.ladder if name not in deps.models]
    if keyless and len(keyless) == len(answer.ladder):
        return EndRun("failed", "no_key", "notice", no_key_notice(len(keyless)))
    return EndRun("failed", "no_model", "notice", no_model_notice(len(answer.ladder)))


async def _escalate(
    session_id: str, view: RunView, move: Escalate, spec: RunSpec, deps: Deps
) -> Failure | None:
    # A choice ends the move, and the failed reply then leads to nothing.
    # With no model above that is up, the run ends as it would have.
    answer = await route_step(session_id, view, spec, deps, move.signal)
    if isinstance(answer, Failure):
        return answer
    if answer is None or isinstance(answer, Choice):
        return None
    return await _end_in_copy(session_id, view, move.end, spec, deps)


async def _end_in_copy(
    session_id: str, view: RunView, ending: EndRun, spec: RunSpec, deps: Deps
) -> Failure | None:
    # Every end of a run in this file goes through here. `next_move` puts a copy's save
    # before an end it gives, but the model step ends a run within its own
    # move, where it cannot. So a run in a copy saves it here, and the next
    # pass asks for a model again: it ends the run with the copy saved, or
    # goes on with a model that has come up since, for which the save
    # still holds, as no call has run after it.
    if spec.workspace is not None and not view.copy_saved:
        return await save_workspace(session_id, view, spec.workspace.workspace_id, deps)
    return await end_run(session_id, view, _shown(ending, spec), spec.tests, deps)


def _shown(ending: EndRun, spec: RunSpec) -> EndRun:
    # A review's reply may quote the pull request, which is someone else's,
    # so each hidden character in it is shown, as in what the review read.
    if not spec.shows_reply:
        return ending
    # A shown text saves as JSON to at most twice its bytes, as it keeps no
    # control character but a newline and a tab. So a reply within half the
    # record's room still fits. One larger than that is kept to its own
    # size, at which it saves no larger than the model's reply did.
    half = (spec.max_record_bytes - _REPLY_ROOM) // 2
    most = max(half, len(ending.text.encode("utf-8")))
    return replace(ending, text=visible_within(ending.text, most, CUT_REPLY))


# The moves that bring the inbox's rows into the log.
type _RoutingMove = (
    FinishRouting | DropStops | DropTakenBack | WakeTest | StartRun | TakeMessages
)


async def _routing_move(
    session_id: str,
    view: RunView,
    move: _RoutingMove,
    spec: RunSpec,
    deps: Deps,
) -> Failure | None:
    # The moves that bring the inbox's rows into the log, or, for a wake
    # test, decide whether one starts a run.
    match move:
        case FinishRouting():
            return await finish_routing(session_id, move.routes, deps)
        case DropStops():
            return await use_up_with_no_run(
                session_id, view, move.stops, move.new_session, deps
            )
        case DropTakenBack():
            return await use_up_with_no_run(
                session_id, view, move.rows, move.new_session, deps
            )
        case WakeTest():
            return await wake_test(session_id, view, move, spec, deps)
        case StartRun():
            return await start_run(
                session_id, view, move.messages, move.new_session, spec, deps
            )
        case TakeMessages():
            return await take_messages(session_id, view, move.messages, deps)


async def _question_move(
    session_id: str,
    view: RunView,
    move: SaveAnswer | SetAside | Expire | MakeWay | LapseHold,
    deps: Deps,
) -> Failure | None:
    # The moves that close what keeps a call from running: its question,
    # or its hold while all work is kept on this Mac.
    match move:
        case SaveAnswer():
            return await save_answer(session_id, view, move, deps)
        case SetAside() | Expire():
            return await close_question(session_id, view, move, deps)
        case MakeWay():
            return await make_way(session_id, view, deps)
        case LapseHold():
            return await answer_call(session_id, view, move.call, "lapsed", (), deps)


async def _tool_move(
    session_id: str,
    view: RunView,
    move: RunCall | RunReads | SettleEffect,
    events: tuple[Event, ...],
    listed: tuple[ToolEntry, ...],
    shown: Mapping[str, ToolEntry],
    spec: RunSpec,
    deps: Deps,
) -> GaveWay | Failure | None:
    # A change is settled from its saved intent, so it needs no entry.
    if isinstance(move, SettleEffect):
        return await settle_effect(session_id, view, move.call, deps)
    if deps.files_here is not None and spec.workspace is None:
        writer = _writer(session_id, view, spec)
        reader = FilesReader(writer, spec.private, _typed(view, events, spec))
        tools = WithFilesHere(deps.tools, deps.files_here, reader)
        deps = replace(deps, tools=tools)
    # Read at the decision, so a mode you changed while the run worked is
    # the one its next call is decided under.
    mode = await decision_mode(session_id, events, deps.log)
    if isinstance(mode, Failure):
        return mode
    if isinstance(move, RunReads):
        sends = [await _leaving(call, events, view, spec, deps) for call in move.calls]
        return await decide_and_run_reads(
            session_id, view, move, shown, spec, deps, mode, sends
        )
    call = move.call
    entry = shown[call.call.name]
    if is_read_again(call, entry, view, live_path(events)):
        asked = (call, entry)
        return await read_again(session_id, view, asked, live_path(events), spec, deps)
    deps = await _with_the_core_s_tools(view, call, events, listed, spec, deps)
    into, attached = shown[call.call.name].sheet_into, None
    if into is not None:
        attached = await attached_sheet(session_id, view, call, into, spec, deps)
    if isinstance(attached, ToolResult):
        entry = shown[call.call.name]
        return await nothing_to_change(session_id, view, call, entry, attached, deps)
    if isinstance(attached, Failure):
        return attached
    return await _decided_with_what_was_said(
        session_id, view, move, events, shown, spec, deps, mode, attached
    )


def _writer(session_id: str, view: RunView, spec: RunSpec) -> str:
    # Each run of a job has a session of its own and goes on with what the runs
    # before it wrote. On another model that takes your yes to send the job out.
    job = None if view.stamp is None else view.stamp.job_id
    if job is None or not (spec.private or spec.own_job_sent_out):
        return session_id
    return f"job {job}"


def _typed(view: RunView, events: Sequence[Event], spec: RunSpec) -> tuple[str, ...]:
    # Where you may have named a file. What a helper is asked, a model wrote, and
    # it may have written what a job is told to do.
    if spec.depth > 0:
        return ()
    told = {event.seq for event in events if event.payload.get("job_id") is not None}
    texts = (text for seq, text in view.your_words if seq not in told)
    return (*texts, *(file.name for file in view.files))


async def _leaving(
    call: OpenCall,
    events: tuple[Event, ...],
    view: RunView,
    spec: RunSpec,
    deps: Deps,
) -> Leaving:
    # Where the address of a page came from matters only when new mail started
    # the run, and finding it reads the whole session.
    sends = await leaving(call, events, view, spec, deps.name_finder)
    if not spec.started_by_mail or call.call.name != "web_fetch":
        return sends
    given = page_given((call.call.arguments or {}).get("url"), events)
    return replace(sends, page_given=given)


async def _decided_with_what_was_said(
    session_id: str,
    view: RunView,
    move: RunCall,
    events: tuple[Event, ...],
    shown: Mapping[str, ToolEntry],
    spec: RunSpec,
    deps: Deps,
    mode: PermissionMode,
    attached: AttachedSheet | None,
) -> GaveWay | Failure | None:
    # Holds the call, and those after it that may be asked about with it, against
    # what you said and what the run has read, and then decides it.
    def heard() -> Heard:
        return heard_in(events, view, spec, deps.clock.now(), deps.zone())

    def slip(call: OpenCall) -> Decision | None:
        if view.trigger == HANDED:
            # These are a model's mistakes, told to it so that it mends them.
            return None
        arguments, entry = call.call.arguments or {}, shown[call.call.name]
        return (
            wrong_moment_refusal(arguments, entry, view, heard)
            or wrong_day_refusal(arguments, entry, view, heard)
            or unknown_address_refusal(arguments, entry, spec, heard)
            or look_elsewhere_refusal(arguments, entry, spec, events)
            or not_asked_refusal(call, view)
        )

    async def with_carried(call: OpenCall, sends: Leaving) -> Leaving:
        told = (call, shown[call.call.name], events, view, spec)
        if attached is None or call is not move.call:
            return replace(sends, carried_over=carried_over(*told))
        # A big sheet takes seconds, and the service goes on meanwhile.
        found = await asyncio.to_thread(carried_over, *told, attached)
        return replace(sends, carried_over=found)

    sends = await _by_the_jobs_lines(session_id, view, move, shown, events, deps)
    if isinstance(sends, Failure):
        return sends
    call, wrong = move.call, slip(move.call)
    entry, first = shown[call.call.name], sends.first
    unread = first if isinstance(first, Sending) and first.read is None else None
    if (
        unread is not None
        and wrong is None
        and goes_by_the_line(session_id, view, call, entry, unread, spec, deps, mode)
    ):
        return await read_before_sending(
            session_id, view, call, unread, events, spec, deps
        )
    return await decide_and_run(
        session_id,
        view,
        move,
        entry,
        spec,
        deps,
        mode,
        await with_carried(call, await _leaving(call, events, view, spec, deps)),
        wrong,
        [
            NextCall(e, shown[e.call.name], slip(e), await with_carried(e, Leaving()))
            for e in sends.after
        ],
        first or sends.held,
        attached,
    )


async def _with_the_core_s_tools(
    view: RunView,
    call: OpenCall,
    events: tuple[Event, ...],
    listed: tuple[ToolEntry, ...],
    spec: RunSpec,
    deps: Deps,
) -> Deps:
    # The tools that the core answers itself, from the session's own events.
    name = call.call.name
    opens = app_opened_by(name, spec.connector_sets) is not None
    if opens or name == USE_ACCOUNT_TOOL:
        # The core answers it, from the session's events as read this pass.
        live = live_path(events)
        why = not_picked_text(call.call, call.reply_seq, live, spec)
        openings = WithOpenings(deps.tools, spec, live, listed, why)
        deps = replace(deps, tools=openings)
    if name == END_JOB:
        # Listed only for a job's run, and answered by the core as well.
        deps = replace(deps, tools=WithJobEnd(deps.tools))
    if name == END_LOOK and spec.look is not None:
        answer = answer_look(len(spec.look.topics))
        tools = WithJobEnd(deps.tools, END_LOOK_ENTRY, answer)
        deps = replace(deps, tools=tools)
    if name == CONNECT_APP:
        connected = {each.whose.service for each in spec.connector_sets}
        ask = ConnectRead(view.calls, connected, spec.go_without, spec.for_job)
        deps = replace(deps, tools=WithConnecting(deps.tools, ask))
    if name in ASKING_TOOLS:
        read = await _asking_read(view, call, events, spec, deps)
        deps = replace(deps, tools=WithAsking(deps.tools, read))
    return deps


@dataclass(frozen=True, slots=True)
class _Sends:
    # How a line of the job covers the call at hand, or None, and the calls after
    # it that may be asked about in the same question. `held` says why the text of
    # one that no line covers was held earlier.
    first: Sending | RunFellShort | None
    after: tuple[OpenCall, ...]
    held: HeldBefore | None = None


async def _by_the_jobs_lines(
    session_id: str,
    view: RunView,
    move: RunCall,
    shown: Mapping[str, ToolEntry],
    events: tuple[Event, ...],
    deps: Deps,
) -> _Sends | Failure:
    # With your answer in, nothing is left for a line to say.
    if move.approved is not None:
        return _Sends(None, ())

    async def covered(
        call: OpenCall,
    ) -> Sending | RunFellShort | None | Failure:
        waits, entry = move.messages_waiting, shown[call.call.name]
        return await sending_of(session_id, view, call, entry, events, waits, deps)

    first = await covered(move.call)
    if isinstance(first, Failure):
        return first
    held = held_before(move.call, shown[move.call.call.name], events)
    after: list[OpenCall] = []
    for call in calls_after(view, shown):
        found = await covered(call)
        if isinstance(found, Failure):
            return found
        held_then = held_before(call, shown[call.call.name], events)
        if isinstance(found, Sending) or held_then:
            # A send that goes by a line has no place in a question, and one that
            # was held is asked about alone, with the reasons.
            break
        after.append(call)
    return _Sends(first, () if held is not None else tuple(after), held)


async def _asking_read(
    view: RunView,
    call: OpenCall,
    events: tuple[Event, ...],
    spec: RunSpec,
    deps: Deps,
) -> AskingRead:
    # What a question or something handed over is held against. The words of a
    # search are checked as those of a web search are: opened, they reach it.
    private = False
    search = (call.call.arguments or {}).get("search")
    if call.call.name == HAND_OVER and isinstance(search, str):
        part = replace(call.call, name=SEARCH_THE_WEB, arguments={"query": search})
        sent = await leaving(
            replace(call, call=part), events, view, spec, deps.name_finder
        )
        private = bool(sent.details) or sent.unread is not None
    return AskingRead(
        calls=view.calls,
        heard=heard_in(events, view, spec, deps.clock.now(), deps.zone()),
        may_be_opened=texts_that_give(events),
        private_search=private,
        number=questions_in_a_row(events).next_number,
    )


async def _wait(
    session_id: str, view: RunView, move: Wait, spec: RunSpec, deps: Deps
) -> Waiting | Failure:
    # The question may not be in the outbox yet: a kill can land between
    # saving it and putting it there. A second enqueue is a no-op.
    request = move.call.request
    if request is None:
        raise ValueError("a call waits only for its own question")
    question = await enqueue_question(session_id, request, deps, spec.sub_run_kind)
    if isinstance(question, Failure):
        return question
    return Waiting(move.until, question, view.portable_config_id)


def _by_name(listed: tuple[ToolEntry, ...]) -> dict[str, ToolEntry]:
    return {entry.spec.name: entry for entry in listed}
