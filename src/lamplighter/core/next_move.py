"""Picks the one next move of a session from its view and its waiting messages.

The checks run in a fixed order, and the first whose condition holds wins.
Checks that finish something a kill may have cut in half come before every
check that ends a run, and a stop comes before every check that spends.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from lamplighter.core.arguments_check import problems
from lamplighter.core.asking import (
    ASK_YOU,
    ASKED,
    ASKING_TOOLS,
    Asked,
    asked_in,
    asked_text,
)
from lamplighter.core.button_answers import (
    NotTaken,
    has_buttons,
    is_code,
    is_typed_yes_or_no,
)
from lamplighter.core.changed_call import changed_hash
from lamplighter.core.connect_app import CONNECT_APP, AppAsk, app_asked_in
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.disagreement_question import AskedAtTheEnd, asked_at_the_end
from lamplighter.core.handed_call import HANDED
from lamplighter.core.harness_texts import (
    CONFIG_CHANGED_NOTICE,
    CONFIG_REVERTED_NOTICE,
    CUT_REPLY_LINE,
    EMPTY_REPLY_NOTICE,
    GOES_IN_CIRCLES_NOTICE,
    NEWER_RUN_ASKS,
    REFUSED_NOTICE,
    RETRYABLE_KINDS,
    SHADOW_BUDGET_NOTICE,
    STOPPED_NOTICE,
    SUMMARY_CALLED_A_TOOL,
    SUMMARY_CUT_OFF,
    SUMMARY_EMPTY,
    YOUR_MESSAGE_ALONE,
    YOUR_MESSAGE_FIRST,
    HarnessKind,
    calls_refused_notice,
    compaction_failed_notice,
    context_too_large_notice,
    daily_dollars_notice,
    daily_runs_notice,
    job_too_large_notice,
    limit_notice,
    repeated_call_notice,
    reply_cut_notice,
)
from lamplighter.core.job_ending import JobQuestion, job_ending
from lamplighter.core.job_run_before import JOB_TRIGGERS
from lamplighter.core.ladder_share import share_used
from lamplighter.core.limits import (
    MOST_CALLS_OF_A_REPLY,
    MOST_READS_AT_ONCE,
    LimitHit,
    first_limit_reached,
    must_report,
    seconds_hit,
    time_is_up,
)
from lamplighter.core.model_choice import Signal, has_model_above
from lamplighter.core.proofs_taken import NO_KEY, ProofsNow, saved_proof_holds
from lamplighter.core.put_aside import FOLLOW_UP, NEWER_RUN, YOUR_MESSAGE
from lamplighter.core.refusal_rule import refused_too_often
from lamplighter.core.repeat_rule import ends_the_run, goes_in_circles
from lamplighter.core.reply import Reply
from lamplighter.core.reply_places import MAC_CHANNEL
from lamplighter.core.reply_shape import (
    final_text,
    is_cut,
    is_empty,
    is_refused,
    is_stopped,
    is_whole,
    may_be_cut,
    tool_calls,
)
from lamplighter.core.route_signals import ending_signal
from lamplighter.core.route_step import is_kept, next_call_is_free, profiles
from lamplighter.core.run_spec import RunSpec, WakePages
from lamplighter.core.run_view import (
    Answer,
    ContextTooLarge,
    Ending,
    FailedCompaction,
    LastReply,
    MessageKind,
    OpenCall,
    Request,
    RunReason,
    RunView,
    WorkspaceMark,
)
from lamplighter.core.screen_pending import UnscreenedResult
from lamplighter.core.shadow_report import SHADOW_BUDGET
from lamplighter.core.sign_in_wait import SignInState
from lamplighter.core.signed_texts import always_text, question_text, read_only_text
from lamplighter.core.told_again import without_what_comes_again
from lamplighter.core.typed_answer import typed_answer
from lamplighter.core.undo_pending import PendingUndo
from lamplighter.ports import (
    JOBS_CHANNEL,
    AskedAbout,
    CheckRef,
    ErrorEvent,
    Failure,
    Inbound,
    InboxEntry,
    SavedProof,
    ToolEntry,
    inbound_event_id,
)

STOP_COMMAND = "stop"
_NO_SIGN_INS: Mapping[str, SignInState] = {}


# The replies in a row cut at the output limit that end a run.
CUTS_IN_A_ROW = 3


@dataclass(frozen=True, slots=True)
class FinishRouting:
    """Mark each inbox row whose message is already in the log: (inbox id, seq)."""

    routes: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class FinishUndo:
    """Carry out the saved undo to its end, from its saved plan."""

    pending: PendingUndo


@dataclass(frozen=True, slots=True)
class Idle:
    """Nothing to do: no open run, and no waiting row this turn can take.

    A session's first message that asks for a copy is taken only by a
    turn with one, so it waits when the turn has none.
    """


@dataclass(frozen=True, slots=True)
class WakeTest:
    """Run the job's wake test before its message starts a run, and save its answer."""

    row: InboxEntry
    test: CheckRef | WakePages


@dataclass(frozen=True, slots=True)
class DropStops:
    """Use up the stops at the front of the queue, with no run to stop."""

    stops: tuple[InboxEntry, ...]
    new_session: bool


@dataclass(frozen=True, slots=True)
class DropTakenBack:
    """Use up the messages you took back, with no run and no event of theirs."""

    rows: tuple[InboxEntry, ...]
    new_session: bool


@dataclass(frozen=True, slots=True)
class DropPress:
    """Use up a press that came with no run open: its notice, then route it."""

    row: InboxEntry
    new_session: bool


@dataclass(frozen=True, slots=True)
class UseUp:
    """Use up a waiting row as no answer: its notice, then `answer_not_taken`.

    `open_id` is the question open now, if any.
    """

    row: InboxEntry
    open_id: str | None
    reason: NotTaken


@dataclass(frozen=True, slots=True)
class StartRun:
    """Start a run with the messages at the front of the queue."""

    messages: tuple[InboxEntry, ...]
    new_session: bool


@dataclass(frozen=True, slots=True)
class CloseRun:
    """Use up the pending stops, enqueue the ending, and save `run_end`.

    A rehearsal's ending is not enqueued: nobody is sent it.
    """

    ending: Ending
    stops: tuple[InboxEntry, ...]


@dataclass(frozen=True, slots=True)
class AnswerCall:
    """Save a result for the call that the loop writes itself."""

    call: OpenCall
    harness: HarnessKind


@dataclass(frozen=True, slots=True)
class EndRun:
    """Save the end batch of a run: why it ended, and what you are told.

    `repair` says a repair of the job's attempt follows this end, and
    `held` that the reply is saved and not sent, since that repair answers
    instead. `question` is what a job's run asks you, which its end leaves
    open, and `asked_about` the cells you wrote that it is about. `asked_instead`
    are the calls of a follow-up, by seq, that a newer run of the job asks about.
    """

    reason: RunReason
    detail: str
    kind: MessageKind
    text: str
    limit: LimitHit | None = None
    repair: bool = False
    held: bool = False
    question: JobQuestion | None = None
    asked_about: tuple[AskedAbout, ...] = ()
    asked_instead: tuple[int, ...] = ()


# The detail of a run ended for calling the same tool the same way again.
REPEATED_CALL = "repeated_call"
_FOR_YOUR_MESSAGE = EndRun("cancelled", YOUR_MESSAGE, "notice", YOUR_MESSAGE_FIRST)
_LEFT_FOR_YOUR_MESSAGE = replace(_FOR_YOUR_MESSAGE, text=YOUR_MESSAGE_ALONE)
_FOR_A_NEWER_RUN = EndRun("cancelled", NEWER_RUN, "notice", NEWER_RUN_ASKS)
# The detail of a run ended for calling a tool on that kept refusing it.
CALLS_REFUSED = "calls_refused"
# The end of a run you stopped before it wrote you anything.
STOPPED = EndRun("cancelled", "", "notice", STOPPED_NOTICE)


@dataclass(frozen=True, slots=True)
class RunCheck:
    """Check the run whose whole reply would end it as `end`, and save the verdict.

    `stop_pending` says a stop of yours waits in the inbox, or a message you
    changed, which ends the run as a stop does. The claim check
    runs all the same, as the reply is whole; a check by the tests runs
    none, since your stop would cut them at once. `may_send_back` says the
    run can still make a model call, so a reply its record does not bear
    out may be given back to the model instead.
    """

    end: EndRun
    stop_pending: bool
    may_send_back: bool


@dataclass(frozen=True, slots=True)
class SettleEffect:
    """Answer a change whose intent is saved from its ledger row, without a run."""

    call: OpenCall


@dataclass(frozen=True, slots=True)
class RunCall:
    """Decide one tool call and run it, or run a read once more after a kill.

    `approved` is the question you said yes to, whose action the call must
    still be. `messages_waiting` says a message waits, which a call that
    would ask makes way for.
    """

    call: OpenCall
    approved: Request | None
    messages_waiting: bool


@dataclass(frozen=True, slots=True)
class RunReads:
    """Decide the next reads of a reply, and run them at the same time.

    `calls` are two or more, in the order the model made them. Nothing was
    asked about any of them, and none has started. `messages_waiting` is as
    for `RunCall`.
    """

    calls: tuple[OpenCall, ...]
    messages_waiting: bool


@dataclass(frozen=True, slots=True)
class CarryChild:
    """Carry on the child of a call whose intent holds a sub-run's brief.

    `stop_pending` says a stop waits for the parent, or a message you
    changed, and the child is given a stop too.
    """

    call: OpenCall
    stop_pending: bool


@dataclass(frozen=True, slots=True)
class MarkWorkspace:
    """Put `mark` on the copy's record, then save `workspace_marked`."""

    mark: WorkspaceMark


@dataclass(frozen=True, slots=True)
class SaveWorkspace:
    """Save the copy as a snapshot, then `workspace_saved`.

    Before the run ends, and before a call of a tool that saves first.
    """


@dataclass(frozen=True, slots=True)
class SaveAnswer:
    """Save the waiting message `row` as your answer to the call's question.

    `proof` is what a yes was confirmed with: a press's own proof, or the
    question's code when it was typed. None for a yes that needed none.
    """

    row: InboxEntry
    call: OpenCall
    answer: Answer
    proof: SavedProof | None


@dataclass(frozen=True, slots=True)
class SetAside:
    """Close a question a message came before, with the reply's open calls."""

    calls: tuple[OpenCall, ...]
    request: Request


@dataclass(frozen=True, slots=True)
class Expire:
    """Close the call's question, which nobody answered in time."""

    call: OpenCall


@dataclass(frozen=True, slots=True)
class Wait:
    """Put the call's question in the outbox, and wait for an answer until `until`."""

    call: OpenCall
    until: str


@dataclass(frozen=True, slots=True)
class Hold:
    """Hold the call, which would send something off this Mac, while work stays on it.

    Its hold is saved once, as `outward_held`, and the run then waits.
    `until` is when the hold lapses, for a job's run, and None for one
    that waits until you switch it off or send a message.
    """

    call: OpenCall
    until: str | None


@dataclass(frozen=True, slots=True)
class LapseHold:
    """Answer the held call `lapsed`: its run cannot wait for the hold to end.

    A job's run waits until its time to catch up ends, and a rehearsal not
    at all.
    """

    call: OpenCall


@dataclass(frozen=True, slots=True)
class MakeWay:
    """Answer the reply's open calls `superseded`: a row came while one was held."""


@dataclass(frozen=True, slots=True)
class AwaitSignIn:
    """Wait for you to sign in again to `accounts`, before the model is asked.

    Each is a server with the time its newest call was refused. Nothing the
    refused calls would have done was done. `until` is when the wait lapses,
    for a job's run, and None for one that waits until you sign in or send a
    message.
    """

    accounts: tuple[tuple[str, str], ...]
    until: str | None


@dataclass(frozen=True, slots=True)
class SaveSignedIn:
    """Save that you signed in again to `servers`, so the model makes its calls."""

    servers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class TakeMessages:
    """Add the waiting messages to the open run."""

    messages: tuple[InboxEntry, ...]


@dataclass(frozen=True, slots=True)
class ScreenResults:
    """Have the screen read the tainting results no model has seen yet."""

    results: tuple[UnscreenedResult, ...]


@dataclass(frozen=True, slots=True)
class CallModel:
    """Ask the model for the next reply, after moving up on `signal` when one is given.

    The signal stands only for this move. When no model above is up or
    fits, the run's model is asked as it would have been.

    `spent` is set once the day's money is used up and the run goes on for
    free, on a model on this Mac. No paid model is asked then, and the run
    ends as `spent` says when none on this Mac is up.
    """

    signal: Signal | None = None
    spent: EndRun | None = None


@dataclass(frozen=True, slots=True)
class Escalate:
    """Move the run up its ladder on this signal, or end it as `end` if none is up."""

    signal: Signal
    end: EndRun


type Move = (
    FinishRouting
    | FinishUndo
    | Idle
    | WakeTest
    | DropStops
    | DropTakenBack
    | DropPress
    | StartRun
    | CloseRun
    | AnswerCall
    | EndRun
    | RunCheck
    | SettleEffect
    | RunCall
    | RunReads
    | CarryChild
    | MarkWorkspace
    | SaveWorkspace
    | SaveAnswer
    | UseUp
    | SetAside
    | Expire
    | Wait
    | Hold
    | LapseHold
    | MakeWay
    | AwaitSignIn
    | SaveSignedIn
    | TakeMessages
    | ScreenResults
    | CallModel
    | Escalate
)


def starts_work(move: Move) -> bool:
    """Say whether a move begins something, which waits while all work is paused.

    What it leaves out only saves, answers, closes or settles what has begun.
    A sub-run is carried on, since your answer may be for its question, and
    its own steps wait as any run's do. With a stop waiting, a check is only
    carried to its end.
    """
    if isinstance(move, RunCheck):
        return not move.stop_pending
    return isinstance(
        move,
        WakeTest | StartRun | CallModel | Escalate | ScreenResults | RunCall | RunReads,
    )


def is_stop(inbound: Inbound) -> bool:
    """Say whether an inbox row is a stop: the command named `stop`."""
    return inbound.kind == "command" and inbound.command == STOP_COMMAND


def ends_the_open_run(inbound: Inbound) -> bool:
    """Say whether an inbox row ends the run it finds open, as a stop does.

    A message you changed replaces all that came after the one it is sent
    in place of, and the open run is always part of that. So the run ends
    as at a stop, and the message then starts a run of its own.
    """
    return is_stop(inbound) or inbound.replaces is not None


def next_move(
    view: RunView,
    rows: Sequence[InboxEntry],
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    now: str,
    caps: CapsReached,
    out_of_use: frozenset[str],
    keep_here: bool = False,
    *,
    proofs: ProofsNow = NO_KEY,
    sign_ins: Mapping[str, SignInState] = _NO_SIGN_INS,
) -> Move:
    """Pick the next move. `rows` are the session's pending inbox rows, oldest first.

    `entries` are the tools listed now, by name, `now` the wall clock in
    the log's time form, and `caps` the daily caps reached, both read once
    for the pass. `out_of_use` are the stored configs a revert or a
    withdrawal took out of use: an open run on one ends before its next
    model call or effect step, once an effect it began has settled.
    `keep_here` says you keep all work on this Mac, read once for the pass:
    a call that would send something off it is held, not run. `proofs`
    say what a yes to a strong question from the app is taken with now,
    read once for the pass, and check a signature it carries. `sign_ins`
    say of each account the view's `sign_in_need` names whether you have
    signed in since, read once for the pass.

    Raises ValueError for a row that is not a message, a stop or a press,
    because the intake lets nothing else in, so such a row is a bug.
    """
    for row in rows:
        if row.inbound.kind == "command" and not is_stop(row.inbound):
            raise ValueError(
                f"inbox row {row.inbox_id} is not a message, a stop or a press"
            )
    routes = _already_saved(view, rows)
    if routes:
        return FinishRouting(routes)
    # A message you took back is used up before any other row is looked
    # at, so no run, question or copy ever reads it. Its side log already
    # says it was taken back.
    taken = tuple(row for row in rows if row.taken_back)
    if taken:
        return DropTakenBack(taken, new_session=not view.session_exists)
    # No run is open while an undo is pending: an undo is saved only with
    # no open run, and a pending one comes before any run can start.
    if view.pending_undo is not None:
        return FinishUndo(view.pending_undo)
    if view.run_id is None:
        return _with_no_run(view, rows, spec)
    if view.ending is not None:
        # The end batch decided what follows: a stop that came after it is
        # used up, and a repair it saved still runs.
        return CloseRun(view.ending, _stops_used_up(view.ending, rows))
    yours = _seen_by_the_run(view, rows)
    read = caps, out_of_use, proofs, keep_here
    move = _in_open_run(view, yours, spec, entries, now, read)
    move = _after_a_sign_in(move, view, spec, now, sign_ins)
    if keep_here:
        move = _kept_here(move, bool(yours), spec, entries, now)
    elif isinstance(move, RunCall):
        move = _with_reads_beside(view, move, yours, spec, entries, (now, proofs))
    return _in_copy(view, spec, entries, _with_you_first(view, move))


def _stops_used_up(
    ending: Ending, rows: Sequence[InboxEntry]
) -> tuple[InboxEntry, ...]:
    # A stop that a newer run of the job put is used up only by the follow-up
    # that it ended, as the end batch says. One that came later waits for the
    # next follow-up, so that closing a run again after a kill finds the same.
    return tuple(
        row
        for row in rows
        if is_stop(row.inbound)
        and (
            not _is_from_jobs(row)
            or bool(set(_asked_instead(row)) & set(ending.asked_instead))
        )
    )


def _stopped_by(view: RunView, rows: Sequence[InboxEntry]) -> EndRun:
    if not all(_is_from_jobs(row) for row in rows):
        return _stopped(view.said_before)
    taken = {seq: None for row in rows for seq in _asked_instead(row)}
    return replace(_FOR_A_NEWER_RUN, asked_instead=tuple(taken))


def _asked_instead(row: InboxEntry) -> tuple[int, ...]:
    return () if row.inbound.follow_up is None else row.inbound.follow_up.asks


def _seen_by_the_run(view: RunView, rows: Sequence[InboxEntry]) -> Sequence[InboxEntry]:
    # A job's brief, or a repair's, waits for a run of its own, so the open
    # run sees it as no message waiting: it sets no question aside. A stop that
    # a newer run of the job put for a follow-up waits for what you said, saved
    # or not, so no answer of yours is lost.
    yours = [row for row in rows if not _is_from_jobs(row)]
    if view.trigger != FOLLOW_UP:
        return yours
    if not view.open_calls:
        # Everything has its answer, so the follow-up goes on to say what was
        # done, and your message starts the run after it.
        return [row for row in yours if row.inbound.kind != "message"]
    # The calls of the first reply are the ones a newer run can ask about.
    if yours or view.step > 0:
        return yours
    if any(each.request and each.request.answer for each in view.open_calls):
        return ()
    return [row for row in rows if is_stop(row.inbound)]


def _with_you_first(view: RunView, move: Move) -> Move:
    # Your message starts a chat's run, with your chats' accounts and limits,
    # while a follow-up has its job's. So the follow-up ends, and you are asked
    # again after your run.
    gives_way = isinstance(move, SetAside | MakeWay | TakeMessages) or (
        # A message that came before any of its cards was put, as while the job
        # still ran.
        isinstance(move, RunCall)
        and move.messages_waiting
        and move.approved is None
        and view.step == 0
    )
    if view.trigger != FOLLOW_UP or not gives_way:
        return move
    # What it called for after its first reply was never put aside, so nothing
    # asks about that again.
    return _FOR_YOUR_MESSAGE if view.step == 0 else _LEFT_FOR_YOUR_MESSAGE


def _with_reads_beside(
    view: RunView,
    first: RunCall,
    rows: Sequence[InboxEntry],
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    read: tuple[str, ProofsNow],
) -> RunCall | RunReads:
    # The reads right after `first` that would each be the next move in its
    # turn, so a reply's reads wait for their services together. Only while
    # every call the reply has left is a read: a change always runs alone,
    # after the results of the calls before it are saved. A read run once
    # more after a kill, or on your yes, runs alone too.
    if first.call.intents or first.approved is not None:
        return first
    if not all(_is_read(call, entries) for call in view.open_calls):
        return first
    calls: list[OpenCall] = []
    for call in view.open_calls[:MOST_READS_AT_ONCE]:
        # A log tells two calls of one id apart only by the order of their
        # results, so they never run together.
        if call.call.id in {each.call.id for each in calls}:
            break
        if not entries[call.call.name].beside_others:
            break
        alone = _for_open_call(view, call, spec, entries, rows, read)
        if not isinstance(alone, RunCall) or alone.approved is not None:
            break
        calls.append(call)
    if len(calls) < 2:
        return first
    return RunReads(tuple(calls), first.messages_waiting)


def _is_read(call: OpenCall, entries: Mapping[str, ToolEntry]) -> bool:
    entry = entries.get(call.call.name)
    return entry is not None and entry.action_class == "read"


def _kept_here(
    move: Move,
    rows_waiting: bool,
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    now: str,
) -> Move:
    # A call that would send something off this Mac is held where it would
    # run: before the policy decides it, or after your yes. So once you
    # switch the hold off, it still meets its own rule and its own
    # question. A row that waits sets it aside, as it sets a question
    # aside, so a held run never keeps your next message waiting.
    if not isinstance(move, RunCall):
        return move
    entry = entries.get(move.call.call.name)
    if entry is None or not entry.outward:
        return move
    if rows_waiting:
        return MakeWay()
    # A rehearsal never waits, so its call is given up at once.
    lapses = spec.hold_lapses_at
    if spec.kind == "shadow" or (lapses is not None and now >= lapses):
        return LapseHold(move.call)
    return Hold(move.call, lapses)


def _after_a_sign_in(
    move: Move,
    view: RunView,
    spec: RunSpec,
    now: str,
    sign_ins: Mapping[str, SignInState],
) -> Move:
    # A run whose call was refused for want of a sign-in would go on without
    # what it was asked to look at, so it waits where it would ask its model.
    # A stop, a limit or a message comes first, and a message sets the wait
    # aside: the model then answers you, knowing the call was refused. A
    # rehearsal never waits, and a job's wait ends with its time to catch up.
    need = view.sign_in_need
    if need is None or not isinstance(move, CallModel | ScreenResults):
        return move
    if spec.kind == "shadow":
        return move
    waits = tuple(each for each in need.accounts if sign_ins[each[0]] == "needed")
    if waits:
        lapses = spec.hold_lapses_at
        lapsed = lapses is not None and now >= lapses
        return move if lapsed else AwaitSignIn(waits, lapses)
    made = tuple(name for name, _ in need.accounts if sign_ins[name] == "made")
    # An account you removed is not waited for, and the model is told nothing.
    return SaveSignedIn(made) if made else move


def is_answer(row: InboxEntry, request: Request, open_requests: int) -> Answer | None:
    """Say whether a waiting row answers the question, and how: yes, no, or None.

    The caller passes the first waiting row that is not a stop. Only a
    message from a verified sender, while exactly one question is open,
    received from when it was asked to before it closes, whose text is
    `yes` or `no` in ASCII in any case with spaces and tabs around it.
    """
    inbound = row.inbound
    if (
        inbound.kind != "message"
        or not inbound.sender.verified
        or open_requests != 1
        or not request.at <= inbound.received_at < request.expires_at
    ):
        return None
    return typed_answer(inbound.text)


def _already_saved(
    view: RunView, rows: Sequence[InboxEntry]
) -> tuple[tuple[int, int], ...]:
    # A stop is never saved as an event, so only a message can be found.
    routes: list[tuple[int, int]] = []
    for row in rows:
        seq = view.event_ids.get(_event_id(row.inbound))
        if seq is not None:
            routes.append((row.inbox_id, seq))
    return tuple(routes)


def _event_id(inbound: Inbound) -> str:
    return inbound_event_id(inbound.channel, inbound.native_id)


def _with_no_run(view: RunView, rows: Sequence[InboxEntry], spec: RunSpec) -> Move:
    if not rows:
        return Idle()
    if _is_press(rows[0]):
        # A press never starts a run.
        return DropPress(rows[0], new_session=not view.session_exists)
    if _is_job_brief(rows[0]):
        return _for_a_brief(view, rows[0], spec)
    leading_stop = is_stop(rows[0].inbound)
    if not leading_stop and spec.for_job and spec.kind != "shadow":
        # Your message starts a run on a chat's spec, and this turn has the
        # job's: the brief that was first when it was picked is used up, as
        # when its wake test found nothing new. It waits for its own turn.
        return Idle()
    front = _front(rows, leading_stop)
    if leading_stop:
        return DropStops(tuple(front), new_session=not view.session_exists)
    asks_a_copy = front[0].inbound.workspace is not None
    if asks_a_copy and not view.had_run and spec.workspace is None:
        # A coding session's first message came in while a chat's turn,
        # which has no copy, used up the session's earlier stop. It waits
        # for the coding lane's turn.
        return Idle()
    return StartRun(tuple(front), new_session=not view.session_exists)


def _front(rows: Sequence[InboxEntry], stops: bool) -> list[InboxEntry]:
    # The rows used up together: the stops the queue starts with, or the
    # messages that start one run.
    front: list[InboxEntry] = []
    for row in rows:
        if is_stop(row.inbound) != stops or _is_press(row) or _is_job_brief(row):
            break
        if front and row.inbound.replaces is not None:
            # A message you changed replaces the run it would join. That run
            # starts, ends with no model call, and stays in the log.
            break
        front.append(row)
    return front


def _config_end(
    view: RunView, spec: RunSpec, out_of_use: frozenset[str]
) -> EndRun | None:
    # A revert or a withdrawal ends the run on the config it took out of
    # use. It is checked before the change of config, as it says why the
    # config changed.
    if view.portable_config_id in out_of_use:
        return EndRun("failed", "config_reverted", "notice", CONFIG_REVERTED_NOTICE)
    if view.config_id != spec.config_id or view.first_attempt_config_id not in (
        None,
        spec.config_id,
    ):
        # A repair carries on its job's first attempt, so it too runs only
        # under the settings that attempt ran under.
        return EndRun("failed", "config_changed", "notice", CONFIG_CHANGED_NOTICE)
    return None


def _is_from_jobs(row: InboxEntry) -> bool:
    return row.inbound.channel == JOBS_CHANNEL


def _is_job_brief(row: InboxEntry) -> bool:
    return _is_from_jobs(row) and not is_stop(row.inbound)


def _for_a_brief(view: RunView, row: InboxEntry, spec: RunSpec) -> Move:
    # A job's brief, or a repair's, starts a run of its own.
    if spec.leaves_job_briefs or (row.inbound.follow_up and spec.for_job):
        # Your message that was first when this turn was picked is used up,
        # as when you took it back. The brief waits for a turn on its job's
        # spec, with the job's limits and check. So does a follow-up's row,
        # which starts no run of the job's.
        return Idle()
    wake = _wake_test(view, row, spec)
    if wake is not None:
        return wake
    return StartRun((row,), new_session=not view.session_exists)


def _wake_test(view: RunView, row: InboxEntry, spec: RunSpec) -> WakeTest | None:
    # Only the job's own message is tested, and only once: an answer of
    # nothing new uses the message up, and any other lets the run start. A
    # repair follows an attempt that ran, so it is never tested.
    inbound = row.inbound
    if spec.wake is None or inbound.repair is not None:
        return None
    if _event_id(inbound) in view.wake_checks:
        return None
    return WakeTest(row, spec.wake)


def _in_open_run(
    view: RunView,
    rows: Sequence[InboxEntry],
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    now: str,
    read: tuple[CapsReached, frozenset[str], ProofsNow, bool],
) -> Move:
    # What the pass read once: the caps reached, the configs out of use, the
    # proofs taken now, and whether you keep all work on this Mac.
    caps, out_of_use, proofs, keep_here = read
    first = view.open_calls[0] if view.open_calls else None
    stop_pending = any(ends_the_open_run(row.inbound) for row in rows)
    if first is not None and first.intents:
        return _for_started_call(view, first, spec, entries, stop_pending, out_of_use)
    if first is None:
        ending = _after_the_context_step(view, spec) or _after_a_handed_call(view)
        if ending is None:
            ending = _what_the_reply_leads_to(view, spec)
        if ending is not None:
            read_now = caps, out_of_use, keep_here
            return _ending_move(view, spec, ending, stop_pending, read_now)
    config_end = _config_end(view, spec, out_of_use)
    if config_end is not None:
        return config_end
    if stop_pending:
        return _stopped_by(view, rows)
    if rows and _is_press(rows[0]) and (first is None or first.request is None):
        # No question is open, so the press answers nothing.
        return UseUp(rows[0], None, "closed")
    if first is not None:
        # A stop is a row too, and every stop has ended the run above.
        return _for_open_call(view, first, spec, entries, rows, (now, proofs))
    hit = first_limit_reached(view, spec)
    if hit is not None:
        return _limit_end(hit)
    return _before_the_call(view, rows, spec, caps, keep_here)


def _in_copy(
    view: RunView, spec: RunSpec, entries: Mapping[str, ToolEntry], move: Move
) -> Move:
    # Only the root of a coding session has a copy in its spec: a child
    # works in its parent's copy and cannot write it. An effect begun and a
    # child started are carried on first, as nothing may come before them.
    handle = spec.workspace
    if handle is None or isinstance(move, (SettleEffect, CarryChild)):
        return move
    # The record is marked before the next call can write the copy, so a
    # session that starts on it later knows what may have written it.
    if view.tainted and not handle.tainted and "tainted" not in view.workspace_marks:
        return MarkWorkspace("tainted")
    # Each run ends with a save of the copy as its last call left it, so a
    # stop or a failure still leaves a snapshot to look at. An end the
    # model step makes on its own saves first there, so every end batch
    # comes after a save, and a run's close needs neither a save nor a mark.
    if isinstance(move, EndRun) and not view.copy_saved:
        return SaveWorkspace()
    # A tool that works on the copy as it is, such as the tests, is given
    # a save made after the last call that may have written it.
    if (
        isinstance(move, RunCall)
        and _saves_first(move, entries)
        and not view.copy_saved
    ):
        return SaveWorkspace()
    return move


def _saves_first(move: RunCall, entries: Mapping[str, ToolEntry]) -> bool:
    entry = entries.get(move.call.call.name)
    return entry is not None and entry.saves_first


def _ending_move(
    view: RunView,
    spec: RunSpec,
    ending: EndRun,
    stop_pending: bool,
    read: tuple[CapsReached, frozenset[str], bool],
) -> Move:
    caps, out_of_use, keep_here = read
    # A run that ends with a question to you has not finished its work, so
    # there is nothing to check yet.
    asks = ending.detail == ASKED
    if ending.reason == "done" and view.verdict is None and not asks:
        # The check runs after the last action and before the reply is
        # final. A stop waits for it: the reply is already whole.
        kept_here = is_kept(view, spec) or keep_here
        may = not stop_pending and _may_send_back(
            view, spec, kept_here, caps, out_of_use
        )
        return RunCheck(ending, stop_pending, may)
    if stop_pending:
        # A stop asks for no more work, so no repair follows: the reply is
        # sent with its failed check, and the stop is used up by the end.
        # What a repair would have asked, or found out, is asked now.
        if ending.repair:
            asked = _asked_of_you(view, spec)
            ending = replace(ending, question=asked.question, asked_about=asked.about)
        ending = replace(ending, repair=False, held=False)
    return _or_escalate(view, spec, ending, stop_pending, caps, out_of_use)


def _may_send_back(
    view: RunView,
    spec: RunSpec,
    kept_here: bool,
    caps: CapsReached,
    out_of_use: frozenset[str],
) -> bool:
    # Once in a run: a second reply is sent whatever it says, so no model
    # is asked for ever. Whatever would end the run before its next model
    # call comes first, or a whole reply would be lost to a notice.
    # A handed call's reply is code's, and no model is there to take it back.
    return (
        not view.sent_back
        and view.trigger != HANDED
        and (_spent_end(spec, caps) is None or next_call_is_free(view, spec, kept_here))
        and _config_end(view, spec, out_of_use) is None
        and first_limit_reached(view, spec) is None
    )


def _for_started_call(
    view: RunView,
    first: OpenCall,
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    stop_pending: bool,
    out_of_use: frozenset[str],
) -> Move:
    # A sub-run is carried on until its report is saved, so its child is
    # never started twice, and never left open by its parent's end.
    if "sub_run" in first.intents[0].payload:
        return CarryChild(first, stop_pending)
    # A change that had its intent saved is settled before anything can end
    # the run: a stop, new settings, a revert or the time.
    if first.intents[0].action_class not in (None, "read"):
        return SettleEffect(first)
    if _may_read_again(view, first, spec, entries, stop_pending, out_of_use):
        return RunCall(first, None, messages_waiting=False)
    return AnswerCall(first, "interrupted")


def _may_read_again(
    view: RunView,
    first: OpenCall,
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    stop_pending: bool,
    out_of_use: frozenset[str],
) -> bool:
    # One intent only, so a read that kills the harness each time it runs
    # is started twice and then answered. The saved class says what the
    # tool was, and today's entry says what it is. A read is never run
    # again on a yes: it was asked about because it sends something off
    # this Mac, and a second run sends it twice.
    entry = entries.get(first.call.name)
    return (
        len(first.intents) == 1
        and first.intents[0].action_class == "read"
        and "approval_id" not in first.intents[0].payload
        and view.config_id == spec.config_id
        and view.portable_config_id not in out_of_use
        and entry is not None
        and entry.action_class == "read"
        and not stop_pending
        and not time_is_up(view, spec)
    )


def _going_nowhere(
    view: RunView, first: OpenCall, entries: Mapping[str, ToolEntry]
) -> EndRun | None:
    # How the run ends when the model only does again what it has done, or
    # calls on a tool that keeps refusing it. A name that is no tool's can be
    # any text a model was led to write, so it is not repeated to you.
    name = first.call.name if first.call.name in entries else None
    if ends_the_run(view, first.index):
        notice = repeated_call_notice(name)
        return EndRun("failed", REPEATED_CALL, "notice", notice)
    if goes_in_circles(view, first.index):
        return EndRun("failed", REPEATED_CALL, "notice", GOES_IN_CIRCLES_NOTICE)
    if refused_too_often(view, first.index):
        notice = calls_refused_notice(name)
        return EndRun("failed", CALLS_REFUSED, "notice", notice)
    return None


def _for_open_call(
    view: RunView,
    first: OpenCall,
    spec: RunSpec,
    entries: Mapping[str, ToolEntry],
    rows: Sequence[InboxEntry],
    read: tuple[str, ProofsNow],
) -> Move:
    if time_is_up(view, spec):
        return _limit_end(seconds_hit(view, spec))
    going_nowhere = _going_nowhere(view, first, entries)
    if going_nowhere is not None:
        return going_nowhere
    not_run = why_never_run(view, first, entries)
    if not_run is not None:
        return AnswerCall(first, not_run)
    if first.request is not None:
        return _for_asked_call(view, first, first.request, rows, read)
    if must_report(view, spec):
        return AnswerCall(first, "must_report")
    if rows and _ends_with_an_ask(view, first.call.name):
        # Your message may be the answer, so it is read before you are asked.
        return MakeWay()
    return RunCall(first, None, messages_waiting=bool(rows))


def calls_after(
    view: RunView, entries: Mapping[str, ToolEntry]
) -> tuple[OpenCall, ...]:
    """Give the open calls after the first that could each be asked about next.

    They end at the first that would be answered without a decision. A log
    tells two calls of one id apart only by the order of their results, so
    they never share a question.
    """
    found: list[OpenCall] = []
    ids = {call.call.id for call in view.open_calls[:1]}
    for call in view.open_calls[1:]:
        name = call.call.name
        if call.call.id in ids or name in ASKING_TOOLS or name == CONNECT_APP:
            break
        if why_never_run(view, call, entries) is not None:
            break
        ids.add(call.call.id)
        found.append(call)
    return tuple(found)


def why_never_run(
    view: RunView, first: OpenCall, entries: Mapping[str, ToolEntry]
) -> HarnessKind | None:
    """Say what is wrong with the call itself or its place in the reply, or None."""
    if _asked_by(view, first.reply_seq) is not None:
        return "after_question"
    if first.asked_place >= MOST_CALLS_OF_A_REPLY:
        return "over_the_most"
    if first.cut:
        return "cut_off"
    if first.call.arguments is None:
        return "arguments_unparsed"
    entry = entries.get(first.call.name)
    if entry is None:
        return "unknown_tool"
    if problems(entry.spec.arguments_schema, first.call.arguments):
        return "arguments_invalid"
    return None


def _for_asked_call(
    view: RunView,
    first: OpenCall,
    request: Request,
    rows: Sequence[InboxEntry],
    read: tuple[str, ProofsNow],
) -> Move:
    # Expiry comes before any waiting message: once its notice may be out,
    # nothing that arrives later can run the call.
    now, proofs = read
    left_out = request.changed is not None and request.changed.left_out
    if request.answer == "no" or left_out:
        return AnswerCall(first, "declined")
    if request.answer == "yes":
        if request.shared and any(_stops_the_rest(row) for row in rows):
            # "Wait, not the second one" still stops those not started.
            return MakeWay()
        return RunCall(first, request, messages_waiting=bool(rows))
    if now >= request.expires_at:
        return Expire(first)
    if rows:
        return _for_waiting_row(view, first, request, rows[0], proofs)
    return Wait(first, request.expires_at)


def _stops_the_rest(row: InboxEntry) -> bool:
    # A yes typed twice still means yes.
    said = row.inbound.text.strip().lower()
    return row.inbound.kind == "message" and (row.inbound.outside or said != "yes")


def _for_waiting_row(
    view: RunView,
    first: OpenCall,
    request: Request,
    row: InboxEntry,
    proofs: ProofsNow,
) -> Move:
    # The first waiting row, which a stop would have ended the run before.
    if row.inbound.channel == MAC_CHANNEL:
        # The app answers only by a press, so a question is never answered
        # by words: its code, typed, says yes to nothing.
        if _is_press(row):
            return _for_mac_press(first, request, row, proofs)
        return SetAside(view.open_calls, request)
    if _is_press(row):
        return _for_press(first, request, row)
    if not has_buttons(row):
        answer = is_answer(row, request, view.open_requests)
        if answer is not None:
            return SaveAnswer(row, first, answer, None)
        return SetAside(view.open_calls, request)
    return _typed_with_buttons(view, first, request, row)


def _for_mac_press(
    first: OpenCall,
    request: Request,
    row: InboxEntry,
    proofs: ProofsNow,
) -> Move:
    # The link checked the press before it saved it. A yes that takes a proof
    # is checked again here, as it is taken: a key anchored while
    # it waited changes the proofs taken, and then it is used up unanswered.
    # A signature is checked again too, against the question as it was
    # asked, so a yes written into the store by hand is never acted on.
    inbound = row.inbound
    if inbound.approval_id != request.approval_id or not _in_time(row, request):
        return UseUp(row, request.approval_id, "closed")
    if inbound.answer is None:
        raise ValueError(f"inbox row {row.inbox_id} is a press with no answer")
    # The inbox takes a proof only with a yes.
    proof = inbound.proof
    level = proofs.level("strong" if request.sensitive else "press")
    needs_proof = level == "strong" and inbound.answer == "yes"
    shown = changed_hash(request.shown, inbound.changes)
    if needs_proof and (
        proof is None or not _proof_holds(proofs, proof, request, shown)
    ):
        return UseUp(row, request.approval_id, "no_proof")
    return SaveAnswer(row, first, inbound.answer, proof)


def _proof_holds(
    proofs: ProofsNow, proof: SavedProof, request: Request, shown: str
) -> bool:
    # The text a signature says yes to: the question's id, the hash of all it
    # shows with your changes to it, and its expiry. "Always allow" signs a text of
    # its own, and so does a yes that opens a folder only to read. Each says yes to
    # this call as well.
    asked = (request.approval_id, shown, request.expires_at)
    texts = [question_text(*asked)]
    if request.opens_folder:
        texts.append(read_only_text(*asked))
    if request.always is not None:
        texts.append(always_text(*asked, request.always))
    return any(saved_proof_holds(proofs, proof, text) for text in texts)


def _for_press(first: OpenCall, request: Request, row: InboxEntry) -> Move:
    # Only a channel with buttons makes a press, so one from any other is a
    # bug's, and like a press for another question it changes nothing.
    inbound = row.inbound
    if (
        not has_buttons(row)
        or inbound.approval_id != request.approval_id
        or not _in_time(row, request)
    ):
        return UseUp(row, request.approval_id, "closed")
    if inbound.answer is None:
        raise ValueError(f"inbox row {row.inbox_id} is a press with no answer")
    if inbound.answer == "yes" and _takes_more(request):
        return UseUp(row, request.approval_id, _what_it_needs(request))
    return SaveAnswer(row, first, inbound.answer, None)


def _typed_with_buttons(
    view: RunView, first: OpenCall, request: Request, row: InboxEntry
) -> Move:
    # Outside text is never an answer: a forwarded code sets the question
    # aside, as any other message does.
    needs_code = request.code_reason is not None
    if row.inbound.outside:
        return SetAside(view.open_calls, request)
    if needs_code and is_code(row, request.approval_id):
        if not _in_time(row, request):
            return UseUp(row, request.approval_id, "closed")
        if request.only_on_mac:
            # The code was never shown there, but it can be worked out.
            return UseUp(row, request.approval_id, "only_on_mac")
        return SaveAnswer(row, first, "yes", SavedProof(kind="code"))
    if is_typed_yes_or_no(row):
        reason = _what_it_needs(request) if _takes_more(request) else "typed"
        return UseUp(row, request.approval_id, reason)
    return SetAside(view.open_calls, request)


def _takes_more(request: Request) -> bool:
    # Whether the phone's button alone gives no yes.
    return request.code_reason is not None or request.only_on_mac


def _what_it_needs(request: Request) -> NotTaken:
    # What a yes that a channel with buttons brought was short of.
    return "only_on_mac" if request.only_on_mac else "needs_code"


def _in_time(row: InboxEntry, request: Request) -> bool:
    # From your verified account, from when it was asked to before it closes.
    inbound = row.inbound
    return (
        inbound.sender.verified
        and request.at <= inbound.received_at < request.expires_at
    )


def _is_press(row: InboxEntry) -> bool:
    return row.inbound.kind == "approval_answer"


def _limit_end(hit: LimitHit) -> EndRun:
    notice = limit_notice(hit.limit, hit.allowed)
    return EndRun("limit", hit.limit, "notice", notice, limit=hit)


def _spent_end(spec: RunSpec, caps: CapsReached) -> EndRun | None:
    # How a run ends at its next paid call once the day's money is used up, or
    # None before that. A rehearsal is held to half of the cap.
    if spec.kind == "shadow":
        return _SHADOW_BUDGET_END if caps.half_spent else None
    if caps.micro_dollars is None:
        return None
    notice = daily_dollars_notice(caps.micro_dollars, caps.zone)
    return EndRun("limit", "daily_cap", "notice", notice)


def _before_the_call(
    view: RunView,
    rows: Sequence[InboxEntry],
    spec: RunSpec,
    caps: CapsReached,
    keep_here: bool,
) -> Move:
    # Messages are taken first, so a message that came after the cap is
    # saved, and the notice answers it. Only a run with no model call yet
    # is held to the runs cap: it is the one that is one too many. The
    # dollars cap ends a run only where its next call would cost money: one
    # on a model on this Mac goes on, and asks no paid one. A rehearsal is
    # held to no runs cap. The screen reads after every row that ends the
    # run or takes a message, so its notes are in the first request that
    # holds a result.
    late = _late_answer(view, rows)
    if late is not None:
        return UseUp(late, None, "late")
    messages = tuple(row for row in rows if row.inbound.kind == "message")
    if messages:
        return TakeMessages(messages)
    kept_here = is_kept(view, spec) or keep_here
    # A kept run asks no paid model in any case, so it is told what any
    # kept run is when no model on this Mac is up.
    spent = None if kept_here else _spent_end(spec, caps)
    if spent is not None and not next_call_is_free(view, spec, kept_here):
        return spent
    if spec.kind == "shadow":
        return CallModel(spent=spent)
    # What you said yes to was done before the first request of a follow-up, and
    # its reply tells you so. A comment is held to none either: it isn't counted,
    # as a few of them would else use up the runs of your chats.
    held = view.trigger != FOLLOW_UP and spec.kind != "comment"
    if caps.runs is not None and view.step == 0 and held:
        notice = daily_runs_notice(caps.runs, caps.zone)
        return EndRun("limit", "daily_cap", "notice", notice)
    if spec.screen is not None and view.unscreened:
        return ScreenResults(view.unscreened)
    return CallModel("share_used" if share_used(view, spec) else None, spent)


def _late_answer(view: RunView, rows: Sequence[InboxEntry]) -> InboxEntry | None:
    # A child's run is opened by its parent's brief, and every other row
    # from the parent is a stop, so a message in its open run is your
    # answer. It was routed while the question was open, and once the
    # question has closed, as a second yes or one after the deadline,
    # it answers nothing and never reaches the child's model.
    if view.parent_session is None:
        return None
    return next((row for row in rows if row.inbound.kind == "message"), None)


_SHADOW_BUDGET_END = EndRun("limit", SHADOW_BUDGET, "notice", SHADOW_BUDGET_NOTICE)


def _or_escalate(
    view: RunView,
    spec: RunSpec,
    ending: EndRun,
    stop_pending: bool,
    caps: CapsReached,
    out_of_use: frozenset[str],
) -> EndRun | Escalate:
    # Only a run under its own settings moves up, so no ladder of other
    # settings is read. A stop, a limit, the day's spend or a config taken
    # out of use ends it as it would have ended, since moving up is a
    # model call.
    signal = ending_signal(ending.detail)
    if (
        signal is None
        or view.route is None
        or view.config_id != spec.config_id
        or view.portable_config_id in out_of_use
        or stop_pending
        or first_limit_reached(view, spec) is not None
    ):
        return ending
    kept_here = is_kept(view, spec)
    if not has_model_above(spec.routes, profiles(spec), kept_here, view.route.position):
        return ending
    # A rehearsal the budget kept from moving up ends on the budget, so the
    # shadow report does not hold the candidate to an end it did not reach.
    if spec.kind == "shadow" and caps.half_spent:
        return _SHADOW_BUDGET_END
    if caps.micro_dollars is not None:
        return ending
    return Escalate(signal, ending)


def _after_the_context_step(view: RunView, spec: RunSpec) -> EndRun | None:
    # These end a run as an ending reply does, so they come where endings
    # come: a failed summary with a stop pending still ends as failed.
    failure = view.context_failure
    if isinstance(failure, ContextTooLarge):
        return _too_large_end(view, spec, failure)
    if failure is None:
        return None
    end = failure.reply.end
    timed_out = isinstance(end, ErrorEvent) and end.failure.kind == "timeout"
    if timed_out and time_is_up(view, spec):
        # The summary call ran out of time because the run did.
        return _limit_end(seconds_hit(view, spec))
    notice = compaction_failed_notice(_why_no_summary(failure))
    return EndRun("failed", "compaction_failed", "notice", notice)


def _too_large_end(view: RunView, spec: RunSpec, failure: ContextTooLarge) -> EndRun:
    refused = view.last_reply.reply.end if view.last_reply is not None else None
    if failure.estimate <= failure.limit and isinstance(refused, ErrorEvent):
        # Only the server's refusal forces a reduction the estimate does not
        # ask for. With nothing to reduce, the run ends as that refusal
        # would have ended it before reductions.
        return _model_failed_end(refused.failure)
    # Only a job brings accounts' tools from its first request. Before its
    # first reply it has read nothing, so what does not fit is its own setup.
    at_the_start = view.last_reply is None and bool(spec.preloaded_sets)
    words = job_too_large_notice if at_the_start else context_too_large_notice
    notice = words(failure.limit, failure.estimate)
    return EndRun("failed", "context_too_large", "notice", notice)


def _why_no_summary(failure: FailedCompaction) -> str:
    reply: Reply = failure.reply
    if isinstance(reply.end, ErrorEvent):
        return reply.end.failure.message
    if reply.end.reason in ("max_output", "other"):
        return SUMMARY_CUT_OFF
    if tool_calls(reply):
        return SUMMARY_CALLED_A_TOOL
    return SUMMARY_EMPTY


def _done_end(view: RunView, spec: RunSpec, text: str) -> EndRun:
    # Only a job's own attempt is repaired, and not a run you started in its
    # session. An attempt that took a message of yours answers you, so its
    # reply is sent even when a repair follows.
    verdict = view.verdict
    repair = (
        view.trigger in ("job", "repair")
        and verdict is not None
        and verdict.outcome == "fail"
        and view.attempt < spec.max_repairs
    )
    held = repair and not view.took_yours
    # A repair may find the answer by itself, or asks for itself.
    asked = AskedAtTheEnd() if repair else _asked_of_you(view, spec)
    return EndRun(
        "done",
        "",
        "reply",
        text,
        repair=repair,
        held=held,
        question=asked.question,
        asked_about=asked.about,
    )


def _asked_of_you(view: RunView, spec: RunSpec) -> AskedAtTheEnd:
    # What a job's own run asks you, and not a run of yours in its session. A
    # look's questions go with what it found.
    if not spec.for_job or spec.look or view.trigger not in ("job", "repair"):
        return AskedAtTheEnd()
    said = job_ending(view.calls)
    own = None if said is None else said.question
    return asked_at_the_end(own, view.disagrees, view.asked_about)


def _after_a_handed_call(view: RunView) -> EndRun | None:
    # No model is asked what to do with the result. Whatever it is, the run is
    # over, and where you pressed shows how the call itself went.
    if view.trigger != HANDED or not view.calls:
        return None
    return EndRun("done", "", "notice", view.calls[-1].result or "")


def _what_the_reply_leads_to(view: RunView, spec: RunSpec) -> EndRun | None:
    last = view.last_reply
    if last is None:
        return None
    moved = view.route.seq if view.route is not None else 0
    if last.seq < max(moved, view.sent_back):
        # The run moved to another model since this reply, or gave it back
        # to the model, so it leads to nothing now.
        return None
    reply = last.reply
    if is_cut(reply):
        return _after_a_cut(view, reply)
    if isinstance(reply.end, ErrorEvent):
        if is_stopped(reply):
            # Saved only when your stop cut the call short, so the run ends
            # as stopped, also when a kill came before its end was saved.
            return _stopped((*view.said_before, final_text(reply)))
        if reply.end.failure.kind == "too_large" and (
            view.forced_compaction or view.newest_compaction > last.seq
        ):
            # The context step makes the forced compaction, or makes the
            # step again after it. A stop, new settings or a limit still
            # come first, by the rows below.
            return None
        some_arrived = bool(reply.message.parts)
        return _after_a_failed_call(view, spec, reply.end.failure, some_arrived)
    if is_whole(reply):
        return _after_a_whole_reply(view, spec, last)
    if is_refused(reply):
        return EndRun("failed", "refused", "notice", REFUSED_NOTICE)
    if is_empty(reply) and view.bad_streak >= 2:
        return EndRun("failed", "empty_reply", "notice", EMPTY_REPLY_NOTICE)
    return None


def _after_a_whole_reply(
    view: RunView, spec: RunSpec, last: LastReply
) -> EndRun | None:
    if tool_calls(last.reply):
        return _asked_end(view, last.seq)
    return _done_end(view, spec, _said(view, last.reply))


def _asked_end(view: RunView, reply_seq: int) -> EndRun | None:
    # What the model wrote on the way is told with the question: it often
    # answers the first half of what you asked.
    asked = _asked_by(view, reply_seq)
    if asked is None:
        return None
    told = "\n\n".join((*view.said_before, asked_text(asked)))
    return EndRun("done", ASKED, "reply", told)


def _asked_by(view: RunView, reply_seq: int) -> Asked | AppAsk | None:
    # What that reply ended the run with: a question to you, or an app to
    # connect. A job's own run asks for an app and goes on.
    question = asked_in(view.calls, reply_seq)
    if question is not None or view.trigger != "message":
        return question
    return app_asked_in(view.calls, reply_seq)


def _ends_with_an_ask(view: RunView, name: str) -> bool:
    return name == ASK_YOU or (name == CONNECT_APP and view.trigger == "message")


def _stopped(said: Sequence[str]) -> EndRun:
    # You read the words as they came, so a stop keeps them.
    text = "\n\n".join(said)
    return replace(STOPPED, kind="reply", text=text) if text else STOPPED


def _said(view: RunView, reply: Reply) -> str:
    # What the model wrote beside its calls on the way is part of what it
    # tells you: a reply may answer a question, then call a tool, and say
    # only what the tool did at the end.
    said, shown = view.said_before, _shown(reply)
    if view.trigger in JOB_TRIGGERS and not may_be_cut(reply):
        # A job's model is asked for its whole reply after it said how the job went,
        # and often had written it already. One that may be cut replaces nothing.
        said = without_what_comes_again(said, shown)
    return "\n\n".join(text for text in (*said, shown) if text)


def _shown(reply: Reply) -> str:
    # A reply that stopped for a reason the server did not name may be
    # whole or not, so it is sent with a line saying it may be cut.
    text = final_text(reply)
    if may_be_cut(reply):
        return f"{text}\n\n{CUT_REPLY_LINE}"
    return text


def _after_a_cut(view: RunView, reply: Reply) -> EndRun | None:
    # A reply cut at the output limit is no answer, so the model is asked
    # again, told it was cut, until the third cut in a row. That end moves
    # the run up when a model is above, as a model that cannot finish may.
    if view.cut_streak < CUTS_IN_A_ROW:
        return None
    notice = reply_cut_notice(final_text(reply))
    return EndRun("failed", "reply_cut", "notice", notice)


def _after_a_failed_call(
    view: RunView, spec: RunSpec, failure: Failure, some_arrived: bool
) -> EndRun | None:
    if failure.kind == "timeout" and time_is_up(view, spec):
        # The model call ran out of time because the run did.
        return _limit_end(seconds_hit(view, spec))
    if failure.kind in RETRYABLE_KINDS and some_arrived and view.bad_streak == 1:
        return None
    return _model_failed_end(failure)


def _model_failed_end(failure: Failure) -> EndRun:
    # The failure says in full what happened. What you can do about it is the
    # app's to offer.
    return EndRun("failed", f"model_{failure.kind}", "notice", failure.message)
