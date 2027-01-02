"""Works out what the open run of a session has done, from its saved events alone."""

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Literal

from lamplighter.core.account_picks import SavedPick, pick_of
from lamplighter.core.attempts import (
    Attempt,
    attempt_of,
    earlier_attempts,
    earlier_events,
)
from lamplighter.core.disagreement import (
    DISAGREES,
    Disagreement,
    FoundAgainstYours,
)
from lamplighter.core.disk_folders import folder_asked
from lamplighter.core.event_types import (
    ACCOUNT_PICKED,
    APPROVAL_ANSWERED,
    APPROVAL_ASKED,
    APPROVAL_EXPIRED,
    APPROVAL_SUPERSEDED,
    CHECK_VERDICT,
    COMPACTION,
    COMPACTION_REQUEST,
    CONTEXT_TOO_LARGE,
    MEMORY_CANDIDATE,
    MODEL_GAVE_WAY,
    MODEL_REQUEST,
    MODEL_RESPONSE,
    OUTWARD_HELD,
    READ_VERSION,
    REPLY_READY,
    REPLY_SENT_BACK,
    ROUTE_DECIDED,
    SCREEN_RESULT,
    SECOND_READING,
    SESSION_STARTED,
    SPEND_NOTED,
    TOOL_INTENT,
    TOOL_RESULT,
    WORKSPACE_MARKED,
    WORKSPACE_SAVED,
)
from lamplighter.core.harness_texts import without_warnings
from lamplighter.core.late_yes import LateYes, late_yeses, question_named
from lamplighter.core.live_path import live_path
from lamplighter.core.memory_snapshot import saved_indexes
from lamplighter.core.model_choice import LastChoice, Signal
from lamplighter.core.reductions import forced_compaction, summary_of
from lamplighter.core.refusal import UNRUN_ANSWERS, is_refusal
from lamplighter.core.repeated_change import Repeats, repeats_of
from lamplighter.core.reply import Reply
from lamplighter.core.reply_shape import (
    final_text,
    is_cut,
    is_whole,
    said_beside_calls,
    tool_calls,
)
from lamplighter.core.route_signals import standing_signal
from lamplighter.core.run_reads import reads_of
from lamplighter.core.run_spec import CLAIMS_REF
from lamplighter.core.screen_pending import UnscreenedResult, unscreened_results
from lamplighter.core.sent_out_things import sent_out_things
from lamplighter.core.server_questions import AskedQuestion, server_questions
from lamplighter.core.session_files import session_files
from lamplighter.core.session_images import session_images
from lamplighter.core.sign_in_wait import SignInNeed, sign_in_need
from lamplighter.core.skill_news import SkillsTold, skills_told
from lamplighter.core.steered import is_steered
from lamplighter.core.taint import holds_outside_text, others_skills, skills_of_the_job
from lamplighter.core.tick import ON_TIME
from lamplighter.core.undo_pending import PendingUndo, pending_undo
from lamplighter.core.user_message import before_of, is_typed
from lamplighter.ports import (
    RUN_END,
    RUN_STARTED,
    USER_MESSAGE,
    WAKE_CHECKED,
    AskedAbout,
    AttachedFile,
    BlobHandle,
    ChangedCall,
    ChangedFile,
    CheckRef,
    CheckVerdict,
    CodeReason,
    Event,
    Failure,
    FollowUp,
    ImagePart,
    JsonObject,
    JsonValue,
    Stamp,
    TestsOnTree,
    ToolCallPart,
    ToolReads,
    Usage,
    from_stored,
    saved_json,
    verdict_problems,
)

_SOURCE = "run_view"

type RunReason = Literal["done", "limit", "cancelled", "failed"]
type MessageKind = Literal["reply", "notice"]

type Answer = Literal["yes", "no"]
type WorkspaceMark = Literal["tainted", "kept_here"]

_REASONS: tuple[RunReason, ...] = ("done", "limit", "cancelled", "failed")
_KINDS: tuple[MessageKind, ...] = ("reply", "notice")
_MARKS: tuple[WorkspaceMark, ...] = ("tainted", "kept_here")
_ANSWERS: tuple[Answer, ...] = ("yes", "no")
_CLOSINGS = (APPROVAL_ANSWERED, APPROVAL_EXPIRED, APPROVAL_SUPERSEDED)
_CODE_REASONS = ("cannot_undo", "outside_text", "standing_change", "others_see")


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One tool call of the run's whole replies, for the rules that look back at them.

    `key` is the tool name with the arguments as saved text, or the raw text
    when they did not parse. `result` is the text of its result without the
    harness's warnings, or None while it has none, and `is_error` says that
    result is an error. `refused` says the tool or the harness turned the call
    down, `unrun` that it was never given to its tool for a reason that is no
    refusal, and `changed` that it changed something.
    """

    key: tuple[str, str, str]
    reply_seq: int
    result: str | None
    is_error: bool = False
    refused: bool = False
    unrun: bool = False
    changed: bool = False


@dataclass(frozen=True, slots=True)
class SavedIntent:
    """One saved `tool_intent`: its event id, its seq and its payload.

    `action_class` is None for an intent written before calls had a class.
    """

    event_id: str
    seq: int
    action_class: str | None
    payload: JsonObject


@dataclass(frozen=True, slots=True)
class Request:
    """One question put to you for one call: its `approval_asked`, and how it ended.

    `at` and `seq` are the time and the seq of the event. `answer` is your
    yes or no once it is saved, and `closed` is True once any event that
    ends a question names it. `changed` is what you changed in the call as
    you said yes, or None.
    """

    payload: JsonObject
    at: str
    seq: int
    answer: Answer | None
    closed: bool
    changed: ChangedCall | None = None

    @property
    def approval_id(self) -> str:
        """Give the id that the question's answer and its action are bound to."""
        return _field(self.payload, "approval_id")

    @property
    def action_hash(self) -> str:
        """Give the hash of the action the question was put for."""
        return _field(self.payload, "action_hash")

    @property
    def shown(self) -> str:
        """Give the hash your yes is bound to: the action's, or that of all it shows."""
        return _field(self.payload, "card_hash" if self.shared else "action_hash")

    @property
    def shared(self) -> bool:
        """Say whether the question was put for other calls of the reply too."""
        return "card_hash" in self.payload

    @property
    def named(self) -> JsonObject:
        """Give the fields that name the question in what its call saves.

        Calls that share a question are told apart by their place, so that a
        yes used by one is not used up for the rest.
        """
        if not self.shared:
            return {"approval_id": self.approval_id}
        place = self.payload["call_index"]
        return {"approval_id": self.approval_id, "approval_place": place}

    @property
    def expires_at(self) -> str:
        """Give the time the question closes, in the log's time form."""
        return _field(self.payload, "expires_at")

    @property
    def summary(self) -> str:
        """Give the summary harness code built from the call."""
        return _field(self.payload, "summary")

    @property
    def rule_id(self) -> str:
        """Give the id of the rule that asked."""
        return _field(self.payload, "rule_id")

    @property
    def question_hash(self) -> str | None:
        """Give the hash of the server's question it put, or None when it put none."""
        value = self.payload.get("question_hash")
        if value is not None and not isinstance(value, str):
            raise ValueError("approval_asked has a question hash that is not a text")
        return value

    @property
    def whole(self) -> JsonValue:
        """Give what the question showed whole of the change, or None for nothing."""
        return self.payload.get("whole")

    @property
    def may_change(self) -> JsonValue:
        """Give what was saved of how the call may be changed, or None if it may not."""
        return self.payload.get("may_change")

    @property
    def code_reason(self) -> CodeReason | None:
        """Give why only the question's code may say yes, or None when a press may."""
        value = self.payload.get("code_reason")
        if value is None:
            return None
        if value not in _CODE_REASONS:
            raise ValueError(f"approval_asked has no code reason {value}")
        return value

    @property
    def sensitive(self) -> bool:
        """Say whether its yes is a strong one, which your setting may ask a proof for.

        A question saved before this was kept is one when it needed its code.
        """
        saved = self.payload.get("sensitive")
        return saved if isinstance(saved, bool) else self.code_reason is not None

    @property
    def always(self) -> tuple[str, ...] | None:
        """Give the command "Always allow" would allow, None when not offered."""
        words = self.payload.get("always")
        return tuple(str(word) for word in words) if isinstance(words, list) else None

    @property
    def opens_folder(self) -> bool:
        """Say whether its yes opens a folder of the Mac."""
        return folder_asked(self.payload.get("whole")) is not None

    @property
    def only_on_mac(self) -> bool:
        """Say whether its yes is given on the Mac and nowhere else.

        A question saved before this was kept takes its code from anywhere.
        """
        return self.payload.get("only_on_mac") is True


@dataclass(frozen=True, slots=True)
class OpenCall:
    """A call of the newest whole reply that has no result yet.

    `index` is its place among the run's calls, and `place` its place among
    the calls of its reply, whose event is at `reply_seq` and was saved at
    `reply_at`. `asked_place` is its place among those the model made, where
    one look made in several accounts counts once. `intents` are the
    intents saved for it, oldest first: a call with one was started. `cut`
    says it is the last part of a reply that stopped at the output limit, so
    its arguments may be cut too. `request` is the question put for it, if
    one was: bound by the reply's seq and the call's place, never by the
    call id alone, since a later reply may use the same id. `held_at` is
    when it was held because you keep all work on this Mac, bound the
    same way, or None when it never was. `pick` is the account it was given,
    or None for a call of no account.
    """

    call: ToolCallPart
    index: int
    reply_id: str
    reply_seq: int
    reply_at: str
    place: int
    asked_place: int
    intents: tuple[SavedIntent, ...]
    cut: bool
    request: Request | None = None
    held_at: str | None = None
    pick: SavedPick | None = None

    @property
    def intent_id(self) -> str | None:
        """Give the event id of the newest intent, or None when it has none."""
        return self.intents[-1].event_id if self.intents else None


@dataclass(frozen=True, slots=True)
class LastReply:
    """The reply to the newest model request, and the event that holds it."""

    reply: Reply
    event_id: str
    seq: int


@dataclass(frozen=True, slots=True)
class RouteFact:
    """The run's last choice of a model: its route, its model, and its place.

    `position` is the model's place on the route's ladder as the settings
    write it, and `seq` the sequence number of the `route_decided` event.
    `step` and `used_ms` are the run's counted steps and milliseconds when the
    choice was made, so what the model has used since can be told.
    """

    route_id: str
    model: str
    position: int
    seq: int
    step: int
    used_ms: int


@dataclass(frozen=True, slots=True)
class Ending:
    """A saved `reply_ready` whose `run_end` is not saved yet."""

    seq: int
    text: str
    kind: MessageKind
    run_reason: RunReason
    run_detail: str
    held: bool = False
    footer: str | None = None
    # The calls, by seq, that a newer run of the job asks about instead.
    asked_instead: tuple[int, ...] = ()
    # Whether it asks you something, as a job's run does at its end.
    asks: bool = False


@dataclass(frozen=True, slots=True)
class FailedCompaction:
    """A summary call whose reply is no summary: what that reply was."""

    reply: Reply


@dataclass(frozen=True, slots=True)
class ContextTooLarge:
    """What must stay word for word did not fit: its estimate and the limit."""

    estimate: int
    limit: int


type ContextFailure = FailedCompaction | ContextTooLarge


@dataclass(frozen=True, slots=True)
class SavedCopy:
    """The newest save of the open run's copy, as its footer line and a
    question tell it.

    `commit` and `tree` are the snapshot's ids. `files` are the first
    changed paths the save lists, and `file_count` counts them all. `diff`
    holds the diff's text, or is None when there is none. `problem` says
    why the copy's tree was refused, and `failed` why no save could be
    made. With either there is no snapshot: `commit` and `tree` are None,
    there are no files and the counts are 0. `diff_cut` says the diff's
    text holds only the first part of the change.
    """

    workspace_id: str
    commit: str | None
    tree: str | None
    files: tuple[ChangedFile, ...]
    file_count: int
    added: int
    removed: int
    diff: BlobHandle | None
    problem: str | None
    failed: str | None
    diff_cut: bool = False


@dataclass(frozen=True, slots=True)
class RunView:
    """What the session's events say about its open run, and nothing else.

    With no open run, every field after `pending_undo` is empty. What the
    run has used is summed over its saved events, so a resumed run keeps
    counting from where it was.

    `kept_here` says the open run was kept here when it started. It keeps to that to
    its end: whether the session is kept here changes only between runs.
    `images` and `files` are the session's, in the order of their numbers. They, the
    `sent_out`, `session_size` and `your_words` leave out what a message you changed
    replaced, as the model's requests do; every other field counts it.
    `session_size` is the estimate saved on the session's newest model
    request that has one, in this run or an earlier one, or on a newer
    `context_too_large` of the open run, which says what did not fit. A
    run that has ended does not carry its `context_too_large` on, so a new
    run is not held to it. With none, it is
    the prompt plus the output of the session's last reply whose counts
    split the prompt. The estimate is on the safe side, so it may be above
    the next prompt's true count. It is None when neither is saved. A
    repair run reads only its own events for it, since its model is shown
    nothing of the attempt before it, and every other run reads none of a
    repair's, since a repair's requests held only its own run. After a
    repair it may then be below the next prompt, by the repair's own
    events, and the context step measures the prompt itself. `route`
    is the run's last choice, and `signal` the one standing since it.
    `bad_streak`, `cut_streak` and the repeat rule count only what came
    after that choice, so a model the run has just moved to starts with the
    chances the first one had. `cut_streak` counts the newest replies in a
    row that stopped at the output limit with no tool call.

    `step` numbers the run's model calls, and `gave_way` is how many of them
    were dropped so a chat could go first. Those are no steps the run used, so
    a limit is held to `counted_steps`.

    A summary call counts as a step, and its reply's time, tokens and cost
    are used as a step's are. `context_failure` is the run's newest event
    when it says the context step could not go on: a summary that failed,
    or `context_too_large`. Any later event clears it. `forced_compaction`
    says the open run's newest reply was refused as too large and no
    compaction has been made for it yet, and `newest_compaction` is the
    seq of the run's newest `compaction`, or 0.

    `tainted` says a tool result or a message of the session, in any run,
    holds text you did not type, such as a forwarded message, or a run of
    it started in a copy marked tainted, and `tainted_from` is the seq of
    the first such event, or None. `steered` says that some of it is text
    you didn't point the session to. `others_skills` are the skills
    someone else wrote that a result gave it, and `jobs_skills` those that its
    job's own briefs name. `workspace_marks` are the marks the
    session's `workspace_marked` events put on its copy. `tests` is the
    newest tests result a tool result of the session holds, in any run.
    `second_readings` say whether you asked for a change on Lamplighter's own
    pages, by the seq of the reply that wants it and the call's place in it. None
    is one the model gave no answer for.

    `your_words` are the seq and the text of each of your messages in the
    session, oldest first. `memory_indexes` says for which runs the
    session has saved a memory index: kept ones, others, or both.
    `skills` is what the session was told of the skills there are.
    `memory_count` is how many facts the open run has proposed for memory.
    `stamp` is when the open run's first message was sent and seen, for
    its reply. `open_requests` is the number of the session's questions
    that no event has closed yet. `check` is the check the open run saved
    at its start, which judges it, and `verdict` its saved
    `check_verdict`, which a run has at most one of. `pending_undo` is the
    undo saved at your yes whose `effects_undone` is not saved yet.
    `unscreened` are the session's tainting results that no model has seen
    and the screen has not read, oldest first.
    `had_run` says a run of the session has started, open or ended.
    `run_number` is the open run's place among the session's runs, counted
    from 1, as the footer and `undo` name it. `portable_config_id` is the
    stored config the open run started on, as its `run_started` saved it.
    `on_this_mac` says the open run was asked to use only the model on
    this Mac, so it is routed as a kept run is, though its session is
    not kept here.

    `wake_checks` are the ids of the job's messages whose wake test has
    been run, so a test whose answer is saved is never run again.
    `server_questions` are the questions tools' servers asked in the
    session, in any run, that no yes has answered yet, by the hash of the
    action each was asked for.

    `trigger` and `attempt` are what started the open run, as its
    `run_started` saved them: a job's brief is attempt 0, and a repair of
    it 1 or 2. `took_yours` says the run took a message of yours, which is
    no job's brief. `first_attempt_config_id` is, for a repair, the config
    id the job's first attempt saved, since a repair carries on that run
    and never one under other settings. It is None for any other run.
    `repaired_choice` is, for a repair, the last choice of a model of the
    attempt it repairs, from which its own first choice moves up, or None
    when that attempt made none. `earlier` are, for a repair, the chain's
    attempts before it, oldest first, which its reply reports and its
    footer covers. It is empty for any other run. `repeats` says, for
    a repair, which changes would be made a second time.

    `parent_session` is the session of the run whose call started this
    session, when it is a sub-run's child, and None otherwise.
    `session_job` is the job the session began for, and None for any other
    session, a rehearsal's too.
    The tokens and money of each child whose report is saved count in the open
    run's `used_tokens` and `used_micro_dollars`, so a parent's limits hold
    over its children too. `copy_saved` says the open run has a
    `workspace_saved` after its last result of a call that may have run,
    and `saved_copy` is the open run's newest save, or None.
    `said_before` is the visible text of each whole reply of the open run
    that also made calls, oldest first: what the model told you on its way,
    which its last reply alone would leave out. A reply that was given back with
    nothing wrong in it is among them. `sent_back` is the seq of
    the open run's `reply_sent_back`, or 0: the whole reply before it was
    given back to the model and answers nothing. `reads` says how often
    each tool that only reads worked and failed in the open run and, for a
    repair, in the attempts before it. `sign_in_need` names the
    accounts the open run's newest results asked you to sign in to again, or
    is None. `late_yeses` holds the questions of the open run you said yes to
    so late that the model looks first, each with the looks made since, until
    a call has used the yes, by the hash each yes is bound to. `put_aside`
    holds the seqs of the open run's results that put a change aside for you.
    `disagrees` is what the open run found that isn't what you wrote by hand, and
    `asked_about` what its job asked you about before.
    """

    last_seq: int
    session_exists: bool
    event_ids: Mapping[str, int]
    parent_session: str | None = None
    session_job: str | None = None
    wake_checks: frozenset[str] = frozenset()
    server_questions: Mapping[str, AskedQuestion] = dataclasses.field(
        default_factory=dict[str, AskedQuestion]
    )
    kept_here: bool = False
    images: tuple[ImagePart, ...] = ()
    files: tuple[AttachedFile, ...] = ()
    sent_out: Mapping[tuple[str, str], JsonObject] = dataclasses.field(
        default_factory=dict[tuple[str, str], JsonObject]
    )
    tainted: bool = False
    tainted_from: int | None = None
    steered: bool = False
    others_skills: frozenset[str] = frozenset()
    jobs_skills: frozenset[str] = frozenset()
    workspace_marks: frozenset[WorkspaceMark] = frozenset()
    tests: TestsOnTree | None = None
    your_words: tuple[tuple[int, str], ...] = ()
    open_requests: int = 0
    memory_indexes: frozenset[bool] = frozenset()
    skills: SkillsTold = SkillsTold({})
    session_size: int | None = None
    unscreened: tuple[UnscreenedResult, ...] = ()
    had_run: bool = False
    pending_undo: PendingUndo | None = None
    run_id: str | None = None
    run_number: int = 0
    config_id: str | None = None
    portable_config_id: str | None = None
    on_this_mac: bool = False
    check: CheckRef = CLAIMS_REF
    trigger: str = "message"
    attempt: int = 0
    took_yours: bool = False
    repaired_choice: LastChoice | None = None
    earlier: tuple[Attempt, ...] = ()
    repeats: Repeats = Repeats()
    first_attempt_config_id: str | None = None
    step: int = 0
    gave_way: int = 0
    second_readings: Mapping[tuple[int, int], bool | None] = MappingProxyType({})
    used_ms: int = 0
    used_tokens: int = 0
    used_micro_dollars: int = 0
    open_calls: tuple[OpenCall, ...] = ()
    last_reply: LastReply | None = None
    bad_streak: int = 0
    cut_streak: int = 0
    calls: tuple[CallRecord, ...] = ()
    ending: Ending | None = None
    route: RouteFact | None = None
    signal: Signal | None = None
    context_failure: ContextFailure | None = None
    forced_compaction: bool = False
    newest_compaction: int = 0
    memory_count: int = 0
    verdict: CheckVerdict | None = None
    stamp: Stamp | None = None
    copy_saved: bool = False
    saved_copy: SavedCopy | None = None
    said_before: tuple[str, ...] = ()
    sent_back: int = 0
    reads: tuple[ToolReads, ...] = ()
    sign_in_need: SignInNeed | None = None
    late_yeses: Mapping[str, tuple[Request, LateYes]] = dataclasses.field(
        default_factory=dict[str, tuple[Request, LateYes]]
    )
    put_aside: tuple[int, ...] = ()
    disagrees: tuple[Disagreement, ...] = ()
    asked_about: tuple[AskedAbout, ...] = ()

    @property
    def counted_steps(self) -> int:
        """The steps the run has used of its limit: its calls but the dropped ones."""
        return self.step - self.gave_way


@dataclass
class _Tally:
    run_id: str
    config_id: str | None
    step: int = 0
    gave_way: int = 0
    used_ms: int = 0
    used_tokens: int = 0
    used_micro_dollars: int = 0
    last_reply: LastReply | None = None
    whole_id: str = ""
    whole_seq: int = 0
    whole_at: str = ""
    whole: Reply | None = None
    bad_streak: int = 0
    cut_streak: int = 0
    first_call: int = 0
    # The accounts given to the calls of the newest whole reply, by the call's id.
    picks: dict[str, SavedPick] = dataclasses.field(
        default_factory=dict[str, SavedPick]
    )
    ending: Ending | None = None
    route: RouteFact | None = None
    after_route: int = 0
    newest_compaction: int = 0
    memory_count: int = 0
    verdict: CheckVerdict | None = None
    copy_saved: bool = False
    saved_copy: SavedCopy | None = None
    said_before: list[str] = dataclasses.field(default_factory=list[str])
    sent_back: int = 0
    put_aside: list[int] = dataclasses.field(default_factory=list[int])
    disagrees: list[Disagreement] = dataclasses.field(
        default_factory=list[Disagreement]
    )
    second_readings: dict[tuple[int, int], bool | None] = dataclasses.field(
        default_factory=dict[tuple[int, int], bool | None]
    )


def view_of(events: Sequence[Event]) -> RunView | Failure:
    """Work out the view of a session's events, in order from seq 1.

    Gives `needs_user` for a type or version this code cannot read, and
    `fatal` for a payload that does not fit its type.
    """
    for event in events:
        if READ_VERSION.get(event.type) != event.v:
            return Failure(
                kind="needs_user",
                effect="none",
                message=f"This code cannot read a {event.type} event at version"
                f" {event.v}, at seq {event.seq}.",
                source=_SOURCE,
            )
    try:
        # What the model is shown and what you still say. Text from outside
        # stays marked for the whole session: a file that a replaced run
        # wrote can hold it still.
        live = live_path(events)
        tainted_from = next(
            (event.seq for event in events if holds_outside_text(event)), None
        )
        start = _open_run_start(events)
        requests = _requests(events)
        base = RunView(
            last_seq=events[-1].seq if events else 0,
            session_exists=bool(events),
            event_ids={event.event_id: event.seq for event in events},
            parent_session=_parent_session(events),
            session_job=_session_job(events),
            wake_checks=_wake_checks(events),
            server_questions=server_questions(events),
            images=session_images(live),
            files=session_files(live),
            sent_out=sent_out_things(live),
            tainted=tainted_from is not None,
            tainted_from=tainted_from,
            steered=is_steered(events),
            others_skills=others_skills(events),
            jobs_skills=skills_of_the_job(events),
            workspace_marks=_workspace_marks(events),
            tests=_newest_tests(events),
            your_words=_your_words(live),
            open_requests=len(
                {each.approval_id for each in requests.values() if not each.closed}
            ),
            memory_indexes=saved_indexes(events),
            skills=skills_told(live),
            session_size=_session_size(*_outside_repairs(live)),
            had_run=any(event.type == RUN_STARTED for event in events),
            pending_undo=pending_undo(events),
            unscreened=unscreened_results(events),
        )
        if start is None:
            return base
        run = events[start:]
        # No run starts after the open one, so every start counts up to it.
        number = sum(1 for event in events if event.type == RUN_STARTED)
        view = _run_view(base, run, forced_compaction(events), requests)
        if view.trigger != "repair":
            return dataclasses.replace(view, run_number=number, reads=reads_of(run))
        # A repair's model reads only its own run, so the attempt's requests
        # say nothing of the size of the repair's.
        before = earlier_events(events, view.attempt)
        return dataclasses.replace(
            view,
            run_number=number,
            first_attempt_config_id=_first_attempt_config_id(events),
            session_size=_session_size(run, 0),
            repaired_choice=_repaired_choice(events, view.attempt - 1),
            earlier=earlier_attempts(events, view.attempt),
            repeats=repeats_of(before, run),
            reads=reads_of([*before, *run]),
        )
    except ValueError:
        return Failure(
            kind="fatal",
            effect="none",
            message="An event of the session does not fit its type.",
            source=_SOURCE,
        )


def _workspace_marks(events: Sequence[Event]) -> frozenset[WorkspaceMark]:
    return frozenset(
        _one_of(_MARKS, event, "mark")
        for event in events
        if event.type == WORKSPACE_MARKED
    )


def _newest_tests(events: Sequence[Event]) -> TestsOnTree | None:
    # Read with no rule on its texts' lengths: the log's scrub of secrets
    # can make a saved text longer, and the footer makes each one line.
    # `run_tests` keeps its result, and a job's tests check its verdict's.
    for event in reversed(events):
        if event.type == TOOL_RESULT and "tests" in event.payload:
            return from_stored(TestsOnTree, event.payload["tests"])
        if event.type == CHECK_VERDICT and event.payload["tests"] is not None:
            return from_stored(TestsOnTree, event.payload["tests"])
    return None


def _wake_checks(events: Sequence[Event]) -> frozenset[str]:
    found: set[str] = set()
    for event in events:
        if event.type == WAKE_CHECKED:
            row_event = event.payload.get("row_event")
            if not isinstance(row_event, str):
                raise ValueError("a wake check names no message")
            found.add(row_event)
    return frozenset(found)


def _outside_repairs(events: Sequence[Event]) -> tuple[list[Event], int | None]:
    # A repair's requests were built from its own run alone, so they say
    # nothing of the size of the whole log any other run is shown. Given
    # with the open run's start among the events kept.
    repairs = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") == "repair"
    }
    kept = [event for event in events if event.run_id not in repairs]
    return kept, _open_run_start(kept)


def _open_run_start(events: Sequence[Event]) -> int | None:
    for place in range(len(events) - 1, -1, -1):
        if events[place].type == RUN_END:
            return None
        if events[place].type == RUN_STARTED:
            return place
    return None


def _run_view(
    base: RunView,
    run: Sequence[Event],
    forced: bool,
    requests: Mapping[tuple[int, int], Request],
) -> RunView:
    first = run[0]
    config_id = first.payload.get("config_id")
    portable = first.payload.get("portable_config_id")
    tally = _Tally(
        run_id=first.run_id or "",
        config_id=config_id if isinstance(config_id, str) else None,
    )
    calls: list[CallRecord] = []
    intents: dict[int, list[SavedIntent]] = {}
    for place, event in enumerate(run[1:], start=1):
        _count(tally, calls, intents, event)
        if event.type == ROUTE_DECIDED:
            tally.after_route = place + 1
    return RunView(
        last_seq=base.last_seq,
        session_exists=base.session_exists,
        event_ids=base.event_ids,
        parent_session=base.parent_session,
        session_job=base.session_job,
        wake_checks=base.wake_checks,
        server_questions=base.server_questions,
        kept_here=first.payload.get("kept_here") is True,
        images=base.images,
        files=base.files,
        sent_out=base.sent_out,
        tainted=base.tainted,
        tainted_from=base.tainted_from,
        steered=base.steered,
        others_skills=base.others_skills,
        jobs_skills=base.jobs_skills,
        workspace_marks=base.workspace_marks,
        tests=base.tests,
        your_words=base.your_words,
        open_requests=base.open_requests,
        memory_indexes=base.memory_indexes,
        skills=base.skills,
        session_size=base.session_size,
        unscreened=base.unscreened,
        had_run=True,
        run_id=tally.run_id,
        config_id=tally.config_id,
        portable_config_id=portable if isinstance(portable, str) else None,
        on_this_mac=first.payload.get("on_this_mac") is True,
        check=_check_of(first),
        trigger=_text(first, "trigger"),
        attempt=attempt_of(first),
        took_yours=any(_is_yours(event) for event in run),
        step=tally.step,
        gave_way=tally.gave_way,
        second_readings=tally.second_readings,
        used_ms=tally.used_ms,
        used_tokens=tally.used_tokens,
        used_micro_dollars=tally.used_micro_dollars,
        open_calls=_open_calls(tally, calls, intents, (requests, _holds(run))),
        last_reply=tally.last_reply,
        bad_streak=tally.bad_streak,
        cut_streak=tally.cut_streak,
        calls=tuple(calls),
        ending=tally.ending,
        route=tally.route,
        signal=standing_signal(run[tally.after_route :]) if tally.route else None,
        context_failure=_context_failure(run[-1]),
        forced_compaction=forced,
        newest_compaction=tally.newest_compaction,
        memory_count=tally.memory_count,
        put_aside=tuple(tally.put_aside),
        disagrees=tuple(tally.disagrees),
        asked_about=_asked_about(run),
        verdict=tally.verdict,
        stamp=_stamp_of(run),
        copy_saved=tally.copy_saved,
        saved_copy=tally.saved_copy,
        said_before=tuple(tally.said_before),
        sent_back=tally.sent_back,
        sign_in_need=sign_in_need(run),
        late_yeses=_late_yeses(run, requests),
    )


def _asked_about(run: Sequence[Event]) -> tuple[AskedAbout, ...]:
    told = (before_of(each.payload) for each in run if each.type == USER_MESSAGE)
    return next((before.asked_about for before in told if before is not None), ())


def _late_yeses(
    run: Sequence[Event], requests: Mapping[tuple[int, int], Request]
) -> Mapping[str, tuple[Request, LateYes]]:
    # Of two questions for the same call only the newest counts, whatever came
    # of it: your no to the second takes back a late yes to the first.
    newest = {request.action_hash: request for request in requests.values()}
    unused = late_yeses(run)
    return {
        asked_hash: (request, unused[question_named(request.named)])
        for asked_hash, request in newest.items()
        if question_named(request.named) in unused
    }


def _check_of(started: Event) -> CheckRef:
    # Every `run_started` read holds its check, by the upcaster for older
    # ones, so one without is a bug.
    found = started.payload.get("check")
    if not isinstance(found, dict):
        raise ValueError("a run_started holds no check")
    name, hashed = found.get("name"), found.get("hash")
    if not isinstance(name, str) or not isinstance(hashed, str):
        raise ValueError("a run_started holds a check that is not a name and a hash")
    return CheckRef(name, hashed)


def _repaired_choice(events: Sequence[Event], attempt: int) -> LastChoice | None:
    # The attempt a repair repairs is the run of the job's chain one before
    # it. A run of yours in the session has attempt 0 too, but is no job's.
    runs = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED
        and event.payload.get("trigger") in ("job", "repair")
        and attempt_of(event) == attempt
    }
    found: LastChoice | None = None
    for event in events:
        if event.type == ROUTE_DECIDED and event.run_id in runs:
            found = LastChoice(_text(event, "route_id"), _whole(event, "position"))
    return found


def _first_attempt_config_id(events: Sequence[Event]) -> str:
    # A repair's row is put only after the job's first attempt ended, so a
    # repair with none before it is a broken log.
    for event in events:
        if event.type == RUN_STARTED and event.payload.get("trigger") == "job":
            found = event.payload.get("config_id")
            if isinstance(found, str):
                return found
    raise ValueError("a repair runs in a session with no first attempt")


def _is_yours(event: Event) -> bool:
    # A message of the run that is no job's brief came from you.
    return event.type == USER_MESSAGE and event.payload.get("job_id") is None


def _stamp_of(run: Sequence[Event]) -> Stamp | None:
    # A run on time is seen within the tick's own rule for on time.
    first = next((event for event in run if event.type == USER_MESSAGE), None)
    if first is None:
        return None
    sent_at = _text(first, "sent_at")
    seen_at = _text(first, "received_at")
    job_id = first.payload.get("job_id")
    late = datetime.fromisoformat(seen_at) - datetime.fromisoformat(sent_at)
    return Stamp(
        sent_at=sent_at,
        seen_at=seen_at,
        job_id=job_id if isinstance(job_id, str) else None,
        catch_up=late > ON_TIME,
    )


def _context_failure(newest: Event) -> ContextFailure | None:
    if newest.type == CONTEXT_TOO_LARGE:
        return ContextTooLarge(_whole(newest, "estimate"), _whole(newest, "limit"))
    if newest.type == COMPACTION:
        reply = from_stored(Reply, newest.payload)
        return FailedCompaction(reply) if summary_of(reply) is None else None
    return None


def _count(
    tally: _Tally,
    calls: list[CallRecord],
    intents: dict[int, list[SavedIntent]],
    event: Event,
) -> None:
    if event.type == MODEL_REQUEST:
        tally.step += 1
        tally.last_reply = None
    elif event.type == MODEL_RESPONSE:
        _count_reply(tally, calls, intents, event)
    elif event.type == COMPACTION_REQUEST:
        tally.step += 1
    elif event.type == MODEL_GAVE_WAY:
        tally.gave_way += 1
    elif event.type == COMPACTION:
        _count_use(tally, event, from_stored(Reply, event.payload))
        tally.newest_compaction = event.seq
    elif event.type == TOOL_INTENT:
        place = _unanswered(tally, calls, _text(event, "call_id"))
        if place is not None:
            intents.setdefault(place, []).append(_saved_intent(event))
    elif event.type == TOOL_RESULT:
        _count_result(tally, calls, intents, event)
    elif event.type == ACCOUNT_PICKED:
        pick = pick_of(event)
        tally.picks[pick.call_id] = pick
    else:
        _count_mark(tally, event)


def _count_result(
    tally: _Tally,
    calls: list[CallRecord],
    intents: dict[int, list[SavedIntent]],
    event: Event,
) -> None:
    # Reads that ran at the same time each keep their own length, and the
    # run's time went by only once.
    if "waited_ms" in event.payload:
        tally.used_ms += _whole(event, "waited_ms")
    else:
        tally.used_ms += event.duration_ms or 0
    # A result of a call that was not run is only ever written for a call
    # that never started, so it changed nothing. The end batch writes one
    # for each open call, after the save, which needs no second save.
    if event.payload.get("harness") != "not_run":
        tally.copy_saved = False
    if event.payload.get("harness") == "put_aside":
        tally.put_aside.append(event.seq)
    if DISAGREES in event.payload:
        found = from_stored(FoundAgainstYours, event.payload)
        tally.disagrees.extend(found.disagrees)
    _count_child(tally, event)
    place = _unanswered(tally, calls, _text(event, "call_id"))
    if place is not None:
        started = intents.get(place, ())
        text = _text(event, "text")
        calls[place] = answered(calls[place], text, event.payload, started)


def answered(
    call: CallRecord,
    text: str,
    payload: JsonObject,
    intents: Sequence[SavedIntent],
) -> CallRecord:
    """Give a call's record with the result it was saved with.

    `text` is the text of `payload`, and `intents` are the call's own.
    """
    is_error = payload.get("is_error") is True
    return dataclasses.replace(
        call,
        result=without_warnings(text),
        is_error=is_error,
        refused=is_refusal(payload),
        unrun=payload.get("harness") in UNRUN_ANSWERS,
        changed=not is_error and _changed_something(payload, intents),
    )


def _changed_something(payload: JsonObject, intents: Sequence[SavedIntent]) -> bool:
    # A tool that changes things has a class that says so. The tools of
    # artifacts and of memory count as reads, and their results say it.
    if any(each.action_class not in (None, "read") for each in intents):
        return True
    memory = payload.get("memory")
    remembered = isinstance(memory, dict) and (
        memory.get("changed") is True
        or memory.get("outcome") in ("accepted", "quarantined")
    )
    return remembered or "artifact" in payload


def _count_child(tally: _Tally, event: Event) -> None:
    # A sub-run's report says what its child spent, which its parent pays.
    report = event.payload.get("sub_run")
    if report is None:
        return
    if not isinstance(report, dict):
        raise ValueError("tool_result has a sub_run that is not a record")
    tokens, cost = report.get("tokens"), report.get("micro_dollars")
    if type(tokens) is not int or type(cost) is not int:
        raise ValueError("tool_result has a sub_run without whole counts")
    tally.used_tokens += tokens
    tally.used_micro_dollars += cost


def _count_mark(tally: _Tally, event: Event) -> None:
    # The events that mark where the run is: its choice, its verdict, its
    # ending, and what it noted on its way.
    if event.type == ROUTE_DECIDED:
        tally.route = RouteFact(
            route_id=_text(event, "route_id"),
            model=_text(event, "model"),
            position=_whole(event, "position"),
            seq=event.seq,
            step=tally.step - tally.gave_way,
            used_ms=tally.used_ms,
        )
        tally.bad_streak = 0
        tally.cut_streak = 0
    elif event.type == SPEND_NOTED:
        cost = event.payload.get("micro_dollars")
        tally.used_micro_dollars += cost if type(cost) is int else 0
    elif event.type == CHECK_VERDICT:
        # Every run carries exactly one verdict, so a second is a broken log.
        if tally.verdict is not None:
            raise ValueError("a run has a second check_verdict")
        tally.verdict = _verdict(event)
    elif event.type == REPLY_READY:
        tally.ending = Ending(
            seq=event.seq,
            text=_text(event, "text"),
            kind=_one_of(_KINDS, event, "kind"),
            run_reason=_one_of(_REASONS, event, "run_reason"),
            run_detail=_text(event, "run_detail"),
            held=event.payload.get("held") is True,
            footer=_footer(event),
            asked_instead=_asked_instead(event),
            asks=event.payload.get("question") is not None,
        )
    else:
        _count_note(tally, event)


def _count_note(tally: _Tally, event: Event) -> None:
    # What a run noted on its way: a fact proposed, a screening, a save of its
    # copy, a reply given back, and your words read again. The first event of
    # each batch of a screening carries the time it took.
    if event.type == MEMORY_CANDIDATE:
        tally.memory_count += 1
    elif event.type == SCREEN_RESULT:
        tally.used_ms += event.duration_ms or 0
    elif event.type == WORKSPACE_SAVED:
        tally.copy_saved = True
        tally.saved_copy = _saved_copy(event)
    elif event.type == REPLY_SENT_BACK:
        _give_back(tally, event)
    elif event.type == SECOND_READING:
        place = _whole(event, "reply_seq"), _whole(event, "call_index")
        asked = event.payload.get("asked")
        tally.second_readings[place] = asked if isinstance(asked, bool) else None


def _give_back(tally: _Tally, event: Event) -> None:
    tally.sent_back = event.seq
    if event.payload.get("stands") is True and tally.whole is not None:
        tally.said_before.append(final_text(tally.whole))


def _verdict(event: Event) -> CheckVerdict:
    verdict = from_stored(CheckVerdict, event.payload)
    if verdict_problems(verdict):
        raise ValueError("a saved verdict breaks the rules of a verdict")
    return verdict


def _asked_instead(event: Event) -> tuple[int, ...]:
    saved = event.payload.get("asked_instead")
    return () if saved is None else from_stored(FollowUp, {"asks": saved}).asks


def _footer(event: Event) -> str | None:
    footer = event.payload.get("footer")
    if footer is not None and not isinstance(footer, str):
        raise ValueError("a reply_ready's footer is not text")
    return footer


def _count_reply(
    tally: _Tally,
    calls: list[CallRecord],
    intents: dict[int, list[SavedIntent]],
    event: Event,
) -> None:
    reply = from_stored(Reply, event.payload)
    _count_use(tally, event, reply)
    tally.last_reply = LastReply(reply=reply, event_id=event.event_id, seq=event.seq)
    tally.cut_streak = tally.cut_streak + 1 if is_cut(reply) else 0
    if not is_whole(reply):
        tally.bad_streak += 1
        return
    tally.bad_streak = 0
    tally.whole, tally.whole_id, tally.whole_seq = reply, event.event_id, event.seq
    tally.whole_at = event.at
    tally.first_call = len(calls)
    tally.picks = {}
    # Call ids are only unique inside one reply, so the intents of an
    # earlier reply are forgotten.
    intents.clear()
    calls.extend(
        CallRecord(key=call_key(call), reply_seq=event.seq, result=None)
        for call in tool_calls(reply)
    )
    if said := said_beside_calls(reply):
        tally.said_before.append(said)


def _count_use(tally: _Tally, event: Event, reply: Reply) -> None:
    tally.used_ms += event.duration_ms or 0
    tally.used_tokens += _tokens(reply.usage)
    cost = event.payload.get("cost_micro_dollars")
    tally.used_micro_dollars += cost if type(cost) is int else 0


def _unanswered(tally: _Tally, calls: list[CallRecord], call_id: str) -> int | None:
    # An intent or a result belongs to the first call of the newest whole
    # reply that has its id and no result yet, so two calls that share an
    # id are kept apart.
    if tally.whole is None:
        return None
    for offset, call in enumerate(tool_calls(tally.whole)):
        place = tally.first_call + offset
        if call.id == call_id and calls[place].result is None:
            return place
    return None


def _saved_intent(event: Event) -> SavedIntent:
    action_class = event.payload.get("action_class")
    if action_class is not None and not isinstance(action_class, str):
        raise ValueError("tool_intent has an action_class that is not a text")
    return SavedIntent(event.event_id, event.seq, action_class, event.payload)


def _open_calls(
    tally: _Tally,
    calls: list[CallRecord],
    intents: dict[int, list[SavedIntent]],
    asked: tuple[Mapping[tuple[int, int], Request], Mapping[tuple[int, int], str]],
) -> tuple[OpenCall, ...]:
    # `asked` holds the questions and the holds, each by its call's place.
    requests, holds = asked
    if tally.whole is None:
        return ()
    parts = tally.whole.message.parts
    cut_reply = tally.whole.end.kind == "stop" and tally.whole.end.reason in (
        "max_output",
        "other",
    )
    found: list[OpenCall] = []
    split = 0
    for offset, call in enumerate(tool_calls(tally.whole)):
        place = tally.first_call + offset
        pick = tally.picks.get(call.id)
        # One look in several accounts is one call of the model's.
        split += pick is not None and pick.asked_as != call.id
        if calls[place].result is not None:
            continue
        request = requests.get((tally.whole_seq, offset))
        if request is not None and request.payload.get("call_id") != call.id:
            raise ValueError("approval_asked names another call at its place")
        found.append(
            OpenCall(
                call=call,
                index=place,
                reply_id=tally.whole_id,
                reply_seq=tally.whole_seq,
                reply_at=tally.whole_at,
                place=offset,
                asked_place=offset - split,
                intents=tuple(intents.get(place, ())),
                cut=cut_reply and parts[-1] == call,
                request=request,
                held_at=holds.get((tally.whole_seq, offset)),
                pick=pick,
            )
        )
    return tuple(found)


def _parent_session(events: Sequence[Event]) -> str | None:
    # Only a child's session_started names a parent, in its first event.
    if not events or events[0].type != SESSION_STARTED:
        return None
    parent = events[0].payload.get("parent")
    if parent is None:
        return None
    found = parent.get("session_id") if isinstance(parent, dict) else None
    if not isinstance(found, str):
        raise ValueError("session_started has a parent without a session")
    return found


def _session_job(events: Sequence[Event]) -> str | None:
    if not events or events[0].type != SESSION_STARTED:
        return None
    job = events[0].payload.get("job")
    return job if isinstance(job, str) else None


def _your_words(events: Sequence[Event]) -> tuple[tuple[int, str], ...]:
    # A message that came from outside this Mac is not your words, whoever
    # it says it is from. Nor is an answer you pressed: the model wrote it.
    return tuple(
        (event.seq, _text(event, "text"))
        for event in events
        if event.type == USER_MESSAGE and is_typed(event.payload)
    )


def _requests(events: Sequence[Event]) -> dict[tuple[int, int], Request]:
    """Give each question of the session, by the reply's seq and the call's place.

    A question put for several calls is found at the place of each.
    A closing event that names no question, a second closing event for one
    question, and a second question for one call can only come from a bug,
    so each is a broken log.
    """
    by_place: dict[tuple[int, int], Request] = {}
    by_id: dict[str, tuple[tuple[int, int], ...]] = {}
    for event in events:
        if event.type == APPROVAL_ASKED:
            put = _requests_put(event)
            approval_id = _text(event, "approval_id")
            if by_place.keys() & put.keys() or approval_id in by_id:
                raise ValueError("approval_asked for a call that has a question")
            by_place.update(put)
            by_id[approval_id] = tuple(put)
        elif event.type in _CLOSINGS:
            places = by_id.get(_text(event, "approval_id"))
            if places is None or by_place[places[0]].closed:
                raise ValueError(f"{event.type} names no open question")
            answer = (
                _one_of(_ANSWERS, event, "answer")
                if event.type == APPROVAL_ANSWERED
                else None
            )
            changed = _changes_of(event)
            for place in places:
                by_place[place] = dataclasses.replace(
                    by_place[place],
                    answer=answer,
                    closed=True,
                    changed=changed.get(place[1]),
                )
    return by_place


def _changes_of(event: Event) -> dict[int, ChangedCall]:
    # What you changed as you said yes, by the call's place in its reply.
    saved = event.payload.get("changes", [])
    if not isinstance(saved, list):
        raise ValueError(f"{event.type} has a list of changes that is no list")
    changes = [from_stored(ChangedCall, each) for each in saved]
    return {each.call_index: each for each in changes}


def _requests_put(event: Event) -> dict[tuple[int, int], Request]:
    # One for each call the question shows. Those after the first have what
    # is theirs in `also`, and share the rest.
    reply_seq = _whole(event, "reply_seq")
    also = event.payload.get("also", [])
    if not isinstance(also, list):
        raise ValueError("approval_asked has a list of calls that is no list")
    put: dict[tuple[int, int], Request] = {}
    own_fields: list[JsonValue] = [{}, *also]
    for own in own_fields:
        if not isinstance(own, dict):
            raise ValueError("approval_asked names a call that is no object")
        asked = dataclasses.replace(event, payload={**event.payload, **own})
        for name in ("call_id", "action_hash", "summary", "expires_at", "rule_id"):
            _text(asked, name)
        place = (reply_seq, _whole(asked, "call_index"))
        if place in put:
            raise ValueError("approval_asked names one call twice")
        put[place] = Request(asked.payload, event.at, event.seq, None, False)
    return put


def _holds(run: Sequence[Event]) -> dict[tuple[int, int], str]:
    """Give when each call of the run was held, by the reply's seq and the call's place.

    A call is held once at most, so a second hold for one place can only
    come from a bug, and is a broken log.
    """
    held: dict[tuple[int, int], str] = {}
    for event in run:
        if event.type != OUTWARD_HELD:
            continue
        place = (_whole(event, "reply_seq"), _whole(event, "call_index"))
        if place in held:
            raise ValueError("outward_held for a call that is held")
        for name in ("call_id", "tool", "target"):
            _text(event, name)
        held[place] = event.at
    return held


def _field(payload: JsonObject, name: str) -> str:
    value = payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"approval_asked has no text field {name}")
    return value


def call_key(call: ToolCallPart) -> tuple[str, str, str]:
    """Give what makes two calls the same: the name and the arguments as text."""
    if call.arguments is None:
        return (call.name, "raw", call.raw_arguments or "")
    return (call.name, "json", saved_json(call.arguments))


def _session_size(events: Sequence[Event], run_start: int | None) -> int | None:
    for place in range(len(events) - 1, -1, -1):
        event = events[place]
        estimate = event.payload.get("estimate")
        if type(estimate) is not int:
            continue
        if event.type == MODEL_REQUEST:
            return estimate
        in_open_run = run_start is not None and place > run_start
        if event.type == CONTEXT_TOO_LARGE and in_open_run:
            return estimate
    # A session whose requests were all saved before they were sized.
    for event in reversed(events):
        if event.type != MODEL_RESPONSE:
            continue
        usage = from_stored(Reply, event.payload).usage
        if usage is None:
            continue
        prompt = (usage.input_uncached, usage.cache_read, usage.cache_write)
        if None not in prompt:
            return sum(count or 0 for count in prompt) + (usage.output or 0)
    return None


def _tokens(usage: Usage | None) -> int:
    if usage is None:
        return 0
    counts = (usage.input_uncached, usage.cache_read, usage.cache_write, usage.output)
    return sum(count or 0 for count in counts)


def _saved_copy(event: Event) -> SavedCopy:
    files = event.payload.get("files")
    if not isinstance(files, list):
        raise ValueError(f"{event.type} has no list of files")
    diff = event.payload.get("diff")
    return SavedCopy(
        workspace_id=_text(event, "workspace_id"),
        commit=_text_or_none(event, "commit"),
        tree=_text_or_none(event, "tree"),
        files=tuple(from_stored(ChangedFile, file) for file in files),
        file_count=_whole(event, "file_count"),
        added=_whole(event, "added"),
        removed=_whole(event, "removed"),
        diff=None if diff is None else from_stored(BlobHandle, diff),
        problem=_text_or_none(event, "problem"),
        failed=_text_or_none(event, "failed"),
        diff_cut=event.payload.get("diff_cut") is True,
    )


def _text_or_none(event: Event, name: str) -> str | None:
    # A missing field is a broken log: only null says there is none.
    if name not in event.payload:
        raise ValueError(f"{event.type} has no field {name}")
    value = event.payload[name]
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{event.type} has a field {name} that is not text")
    return value


def _text(event: Event, name: str) -> str:
    value = event.payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"{event.type} has no text field {name}")
    return value


def _whole(event: Event, name: str) -> int:
    value = event.payload.get(name)
    if type(value) is not int:
        raise ValueError(f"{event.type} has no whole number field {name}")
    return value


def _one_of[T: str](allowed: tuple[T, ...], event: Event, name: str) -> T:
    value = _text(event, name)
    for option in allowed:
        if value == option:
            return option
    raise ValueError(f"{event.type} has an unknown {name}")
