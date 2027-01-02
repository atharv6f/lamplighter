"""The port that saves an owner's act together with the change it makes."""

from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.artifact_sends import ArtifactSend, SettledFile
from lamplighter.ports.deleted_store import DeletedThing
from lamplighter.ports.disk_folder_store import DiskFolder
from lamplighter.ports.event_log import NewEvent
from lamplighter.ports.failure import Failure
from lamplighter.ports.folder_store import FolderRow
from lamplighter.ports.inbound import Inbound, SavedProof
from lamplighter.ports.job_ledger import JobSkip, OccurrenceRow
from lamplighter.ports.job_store import JobPut, JobRemoval
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.operation_store import OperationStart
from lamplighter.ports.outbound import DeliveryReceipt, Outbound
from lamplighter.ports.put_off_store import PutOffRow
from lamplighter.ports.thing_change import ThingChange
from lamplighter.ports.thing_name import ThingName


@dataclass(frozen=True, slots=True)
class SavedAct:
    """One act a client asked for, remembered under its request id.

    `args_hash` is the hash of the call and its arguments, so a repeat can
    be told from another act that reuses the id. `result` is what the act
    answered: its result, or a refusal that still saved something. `proof`
    is what a strong act was confirmed with. `session_id` names the session
    the act is about, so that the session's delete removes the row, which
    can hold its words.
    """

    request_id: str
    call: str
    args_hash: str
    result: JsonValue
    saved_at: str
    proof: SavedProof | None = None
    session_id: str | None = None
    v: int = 1


@dataclass(frozen=True, slots=True)
class SideLogEvents:
    """Events about one session, for its side log, which holds your own acts."""

    session_id: str
    events: tuple[NewEvent, ...]


@dataclass(frozen=True, slots=True)
class ServiceEvents:
    """Events for the service's own session, which holds its notices.

    `started` is that session's first event. It is written before `events`
    only when the session has no event yet, so no step of its own starts it.
    """

    started: NewEvent
    events: tuple[NewEvent, ...]


@dataclass(frozen=True, slots=True)
class SentMark:
    """An outbox row to mark sent, with the receipt that says where it was shown.

    A row already sent or given up is left as it is: a client's receipt
    can come after another's, or after the sender's own.
    """

    out_id: str
    receipt: DeliveryReceipt


@dataclass(frozen=True, slots=True)
class CurrentSession:
    """The session a channel's conversation now goes to, or None to clear it."""

    channel: str
    conversation: str
    session_id: str | None


@dataclass(frozen=True, slots=True)
class SessionDelete:
    """A session to delete, as the deleted thing it becomes.

    A session with a message to you still to be sent is not deleted, except
    for those `unshown` names by their `out_id`: replies that only wait for a
    client on the Mac to show them. They go with their session, and come back
    with it.

    `helpers` names the session of each helper the chat's runs started. Each
    is held to the same checks as the chat, goes with it, and comes back or
    is emptied when the chat is.
    """

    thing: DeletedThing
    unshown: frozenset[str] = frozenset()
    helpers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class NoEventWithId:
    """A thing that must hold: the session has no event with this id."""

    session_id: str
    event_id: str


@dataclass(frozen=True, slots=True)
class NoMessageWaiting:
    """A thing that must hold: no message of the session waits in the inbox."""

    session_id: str


@dataclass(frozen=True, slots=True)
class OutboxRowOpen:
    """A thing that must hold: the outbox row is still pending or being sent."""

    out_id: str


@dataclass(frozen=True, slots=True)
class JobNotRunning:
    """A thing that must hold: no run of the job is running or waiting."""

    job_id: str


@dataclass(frozen=True, slots=True)
class LogUnchanged:
    """A thing that must hold: the session's own stream still ends at `seq`.

    0 is a session with no event yet. An act that read the session to
    decide how much a yes it takes holds it, so nothing the session saved
    after that read, such as outside text, is passed over.
    """

    session_id: str
    seq: int


@dataclass(frozen=True, slots=True)
class RunOpen:
    """A thing that must hold: the run is still its session's open run.

    The session's newest run mark is the run's `run_started`, with no
    `run_end` after it. A stop holds it, so a stop meant for a run that
    ended in the meantime is not left to cut the next run.
    """

    session_id: str
    run_id: str


type Hold = (
    NoEventWithId
    | NoMessageWaiting
    | OutboxRowOpen
    | JobNotRunning
    | LogUnchanged
    | RunOpen
)


@dataclass(frozen=True, slots=True)
class ActChange:
    """Everything one act writes, saved all together or not at all.

    The parts are written in this order: the session to delete, the other
    things to delete, the deleted things to restore and to empty, the side
    logs' and the service's events, the inbox rows to accept, the rows to take
    back, the outbox rows to enqueue, the row to mark sent, the conversation's
    current session, the folders to save, what the act changed of saved things
    with who changed it, what is put off and what is brought back by its entry
    id, the folders of this Mac to open and to close, the copy of an artifact
    that a row to accept sends out, what the copy with an id was settled with,
    the due times to skip,
    the job to save and the job to delete, each with its links and its change,
    the job ledger's row, the long work to start, then the long work to cancel.
    `holds` are checked before any of it.

    `set_aside` deletes a thing that is not a session or a job. `restore`
    brings a deleted thing back, and `empty` removes for good what was kept of
    one.

    A folder saved under an id it already has is renamed and keeps its
    time. `ledger_row` is a job's run you started by hand: `running`, with
    the mode `by_hand`. `cancel_asked` names long work you asked to cancel.
    """

    side_logs: tuple[SideLogEvents, ...] = ()
    service: ServiceEvents | None = None
    accept: tuple[Inbound, ...] = ()
    take_back: tuple[int, ...] = ()
    enqueue: tuple[Outbound, ...] = ()
    mark_sent: SentMark | None = None
    current: CurrentSession | None = None
    delete: SessionDelete | None = None
    set_aside: tuple[DeletedThing, ...] = ()
    restore: tuple[ThingName, ...] = ()
    empty: tuple[ThingName, ...] = ()
    folders: tuple[FolderRow, ...] = ()
    changes: tuple[ThingChange, ...] = ()
    put_off: tuple[PutOffRow, ...] = ()
    bring_back: tuple[str, ...] = ()
    open_on_disk: tuple[DiskFolder, ...] = ()
    close_on_disk: tuple[str, ...] = ()
    send: ArtifactSend | None = None
    settle: tuple[str, SettledFile] | None = None
    skips: tuple[JobSkip, ...] = ()
    put_job: JobPut | None = None
    remove_job: JobRemoval | None = None
    ledger_row: OccurrenceRow | None = None
    operations: tuple[OperationStart, ...] = ()
    cancel_asked: tuple[str, ...] = ()
    holds: tuple[Hold, ...] = ()


class ActStore(Protocol):
    """Remembers your acts, each saved in one transaction with what it changes.

    Callers can rely on this:
    - `save` writes the change and the act together, or nothing, and gives
      the newest position of the event log after it. When a thing that must
      hold does not, it gives `conflict` and writes nothing. Its
      `detail["check"]` names which: `no_event_with_id`,
      `no_message_waiting`, `outbox_row_open`, `job_not_running` or
      `log_unchanged`.
    - `save` gives each event its seq, read inside the transaction, so a
      command in another process that writes the same stream never makes it
      stale. A caller gives no seq.
    - A row to take back must still wait in the inbox, unrouted and not taken
      back already; otherwise the save is `conflict` with
      `detail["check"]` `inbox_row_waiting`. An inbox id never given out is
      `invalid_input`.
    - A delete takes every row of the thing out of its table and keeps it
      aside, a session's side log included, so no reader finds the thing.
      A session is checked first, and each refusal is a `conflict` naming its
      check in `detail["check"]`: `open_run`, `effects`, `occurrences`,
      `looks`, `waiting_message` or `unsent`. `looks` is a check in the chat that
      is looking now.
    - `restore` puts each row back as it was, and the thing is no longer
      deleted. A conversation that has moved on to another session stays
      there. `empty` removes the kept rows for good, and what is left says
      only that the thing was deleted, and when, and a chat's helpers by id.
    - A thing the store's tables don't hold, such as a skill, can be made
      again under a deleted id by hand. Deleting it again keeps the newest.
    - Restoring or emptying a thing that isn't kept is a `conflict`, with
      `detail["check"]` `kept_aside`.
    - No event is saved for a deleted session, or for a helper that went with
      it, until the session is restored: that is a `conflict`, with
      `detail["check"]` `deleted`.
    - `save` with no act writes the change alone. Only a notice the service
      raises itself uses it: it is no client's act.
    - A second `save` or `note` with a request id already saved and the same
      `args_hash` writes nothing, not even the change, and gives the newest
      position. With another hash it is `conflict`, with `detail["check"]`
      `same_request`.
    - `note` saves an act whose change was made outside the store, such as a
      file written first.
    - `find` gives the act as it was saved, result and proof included, or
      None.
    - `drop_before` removes every act saved before a time, and gives how
      many. A time not in the saved form is `invalid_input`.
    - A value that breaks a rule of its kind is `invalid_input`, and one over
      the size limit is `too_large`; nothing is written.
    - Long work to cancel that was never saved is `invalid_input`. Asking to
      cancel work that has ended changes nothing. A due time already skipped
      stays skipped.
    - A row to mark sent that has ended, sent or given up, is left as it
      is, and the rest of the change and the act are saved.
    - A job to save or to remove is refused as the job store refuses it, with
      the same `detail["check"]`: `job_unchanged`, `job_id_unused` or
      `job_run_ended`.
    - A part that its own table refuses fails the whole save as that table
      would: an out id already saved with another message, a ledger row or
      an operation under a key already saved, is `conflict`; a row to mark
      sent that was never enqueued is `invalid_input`. These carry no
      `detail["check"]`.
    - An expected failure is returned, never raised.
    """

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        """Save the change and the act in one transaction; give the newest position."""
        ...

    async def note(self, act: SavedAct) -> int | Failure:
        """Save an act whose change was already made; give the newest position."""
        ...

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        """Give the act saved under the request id, or None."""
        ...

    async def drop_before(self, at: str) -> int | Failure:
        """Remove the acts saved before `at`, and give how many went."""
        ...
