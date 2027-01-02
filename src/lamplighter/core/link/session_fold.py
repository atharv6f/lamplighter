"""The fold's record: what it holds for one session between two events."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.changed_call import MayChange
from lamplighter.core.mode_in_force import in_force
from lamplighter.core.questions_in_a_row import QuestionsInARow
from lamplighter.ports import Event, ToolCallPart, side_log_id
from lamplighter.ports import owner_records as records

# The fold does not know a session's state, which is about the service now
# and not about its log. `as_sent` puts the state in every record that
# leaves the service, so nothing reads this value.
UNSENT_STATE: records.SessionState = "idle"


@dataclass(frozen=True, slots=True)
class Outside:
    """What a session's own log does not say, which its caller looks up once.

    `job` is the job whose ledger row names the session. `place` is where a
    job's session or a helper's sends: its job's place, or its parent's.
    Every other session's place follows from the channel it began on. `look`
    says that the session is a check's look, which is shown nowhere.
    """

    job: records.JobName | None = None
    place: records.Place | None = None
    look: bool = False


@dataclass(frozen=True, slots=True)
class NewestReply:
    """The model's newest reply in the session: its seq and its calls, in order.

    A question names its call by the reply's seq and the call's place.
    `said` is what the model wrote beside the calls, or empty. `last_words` is what a
    reply without calls says, or empty. `picks` is the account each call of a
    connected app was given, by the call's id.
    """

    seq: int
    calls: tuple[ToolCallPart, ...]
    said: str
    last_words: str = ""
    picks: Mapping[str, SavedPick] = field(default_factory=dict[str, SavedPick])


@dataclass(frozen=True, slots=True)
class AppWanted:
    """An app a job's run asked for: its name in the code, why, the run and when."""

    service: str
    why: records.MarkedText
    run: records.RunId
    at: str


@dataclass(frozen=True, slots=True)
class SessionFold:
    """What the fold holds for one session.

    `session` is None until its `session_started`. Its mode is kept in
    two parts, because the session's newest `mode_changed` wins over the
    mode it started in, and the side log may change the mode before the
    session's first event: `started_mode` is the one `session_started`
    names, and `changed_mode` the newest `mode_changed`'s.

    The side log's newest name, folder and move are kept the same way,
    in `named`, `filed` and `moved_to`, and the model you set for the chat
    in `chosen_model`, with how much it thinks and how long its answers are in
    `chosen_thinking` and `chosen_answers`. So a session whose first event
    comes after them, as one filed when it was started does, begins with them.

    `run` is the session's newest run, open or ended, and `run_events` the
    events of it that its totals are summed from. `question` is the open
    question, and `reply` the model's newest reply, whose calls a question
    names. `may_change` holds the calls of that question you may change first, by
    the reply's seq and the call's place, each with what a change is held against.

    `steps` holds each step of the newest reply by its call's place in the
    reply, and `changed` each step of the session that made a change, by
    its row in the action ledger, so an undo can mark it put back.
    `undo_kept` holds the rows of the commands whose copy of the folder can put
    back what they changed.
    `said` is what the steps of the run hold of the model's words, oldest
    first, so its reply can say which of its words come after them.

    `undo` is the undo item of a saved plan whose undo has not ended.

    `older_undoable` holds each run before the newest that can still be
    undone, by its id, so an undo that puts its changes back can send it
    again as one that cannot.

    `waiting_press` is the event id the lane gives the press of an answer
    that is saved and waits, while the open question waits on it.

    `choice` is what a run asked you and nothing has answered yet, and
    `after_choice` the messages you sent since that left it open.

    `wanted` is each app a run of a job asked for here, oldest first. Whether the
    job still needs it is for the job's own setup to say.

    `job_run` is the newest run its job started here that has ended, also when
    a run of yours came after it. `job_asked_at` is when a run its job started
    here last asked you something, also once it is answered.

    `own_run` is its newest run that isn't one telling what a check found, and
    `found_runs` are those that came since, and left you something to do.

    `in_a_row` counts the questions it asked you one after another.

    `once_kept` says that a run of it was kept here, whatever its
    newest run is.
    """

    session_id: records.SessionId
    side_log: str
    outside: Outside
    session: records.Session | None = None
    started_mode: records.PermissionMode | None = None
    changed_mode: records.PermissionMode | None = None
    named: str | None = None
    filed: records.FolderId | None = None
    moved_to: records.Place | None = None
    chosen_model: str | None = None
    chosen_thinking: records.Thinking = "normal"
    chosen_answers: records.AnswerStyle = "normal"
    run: records.Run | None = None
    run_events: tuple[Event, ...] = ()
    question: records.Question | None = None
    reply: NewestReply | None = None
    may_change: Mapping[tuple[int, int], tuple[ToolCallPart, MayChange]] = field(
        default_factory=dict[tuple[int, int], tuple[ToolCallPart, MayChange]]
    )
    steps: Mapping[int, records.StepItem] = field(
        default_factory=dict[int, records.StepItem]
    )
    changed: Mapping[int, records.StepItem] = field(
        default_factory=dict[int, records.StepItem]
    )
    undo_kept: frozenset[int] = frozenset()
    said: tuple[str, ...] = ()
    undo: records.UndoItem | None = None
    older_undoable: Mapping[records.RunId, records.Run] = field(
        default_factory=dict[records.RunId, records.Run]
    )
    waiting_press: str | None = None
    choice: records.ChoiceItem | None = None
    after_choice: tuple[records.ItemId, ...] = ()
    wanted: tuple[AppWanted, ...] = ()
    once_kept: bool = False
    job_run: records.Run | None = None
    job_asked_at: str | None = None
    own_run: records.Run | None = None
    found_runs: tuple[records.Run, ...] = ()
    in_a_row: QuestionsInARow = QuestionsInARow()


@dataclass(frozen=True, slots=True)
class Folded:
    """The fold after one event, and what that event changed.

    `placed` is False for an event the fold could not place: it changed
    nothing, and the caller writes a line to the service's log.
    """

    fold: SessionFold
    changes: tuple[records.Change, ...]
    placed: bool


# One event type's case: the fold after the event, or None when the event
# does not fit its type and so cannot be placed.
type Case = Callable[[SessionFold, Event], Folded | None]


def new_fold(session_id: records.SessionId, outside: Outside) -> SessionFold:
    """Give the fold of a session before any of its events."""
    return SessionFold(
        session_id=session_id, side_log=side_log_id(session_id), outside=outside
    )


def session_mode(fold: SessionFold) -> records.PermissionMode:
    """Give the session's mode: its newest change, else the one it began in.

    A session that began before modes existed names none, and runs as the
    owner's rules decide, which is `auto`.
    """
    return in_force(fold.changed_mode, fold.started_mode)
