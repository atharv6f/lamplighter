"""Checks the input of an act store call, so every act store refuses the same things.

The events of a change are checked where they are written, because their
seq is read inside the transaction and the event log's check needs it.
"""

from lamplighter.ports.act_store import (
    ActChange,
    Hold,
    JobNotRunning,
    LogUnchanged,
    NoEventWithId,
    NoMessageWaiting,
    OutboxRowOpen,
    RunOpen,
    SavedAct,
)
from lamplighter.ports.conversations import check_conversation
from lamplighter.ports.event_check import invalid
from lamplighter.ports.failure import Failure
from lamplighter.ports.inbox_check import check_accept, proof_problem
from lamplighter.ports.job_check import check_job_put
from lamplighter.ports.job_ledger import OccurrenceRow, check_tick_rows
from lamplighter.ports.json_text import saved_size
from lamplighter.ports.operation_store import OperationStart
from lamplighter.ports.outbox_check import check_enqueue, check_receipt
from lamplighter.ports.thing_change import by_problem
from lamplighter.ports.value_rules import (
    is_hash,
    is_id,
    is_job_id,
    is_native_text,
    is_time_text,
)


def check_act(act: SavedAct, max_record_bytes: int, source: str) -> Failure | None:
    """Give the Failure for an act no act store may save, or None."""
    problem = _act_problem(act)
    if problem is not None:
        return invalid(problem, source)
    # The whole act, so its proof and its ids are measured and checked as
    # JSON too: text that cannot be written as UTF-8 is refused here.
    try:
        size = saved_size(act)
    except ValueError:
        return invalid("The act cannot be saved as JSON.", source)
    if size > max_record_bytes:
        return Failure(
            kind="too_large",
            effect="none",
            message=f"The act is over {max_record_bytes} bytes.",
            source=source,
        )
    return None


def check_drop_before(at: str, source: str) -> Failure | None:
    """Give `invalid_input` for a time that is not in the saved form, or None.

    A malformed time compares as text against every saved one, and could
    remove acts a repeat still needs.
    """
    if not is_time_text(at):
        return invalid("at must be in the saved time form.", source)
    return None


def check_change(
    change: ActChange, max_record_bytes: int, source: str
) -> Failure | None:
    """Give the Failure for a change no act store may save, or None."""
    problem = _change_problem(change)
    if problem is not None:
        return invalid(problem, source)
    for inbound in change.accept:
        refused = check_accept(inbound, max_record_bytes, source)
        if refused is not None:
            return refused
    for out in change.enqueue:
        refused = check_enqueue(out, max_record_bytes, source)
        if refused is not None:
            return refused
    refused = _check_jobs(change, source) or _check_sizes(
        change, max_record_bytes, source
    )
    if refused is not None:
        return refused
    if change.mark_sent is not None:
        refused = check_receipt(change.mark_sent.receipt, source)
        if refused is not None:
            return refused
    current = change.current
    if current is None:
        return None
    return check_conversation(
        current.channel, current.conversation, current.session_id, source
    )


def _check_jobs(change: ActChange, source: str) -> Failure | None:
    if change.put_job is not None:
        refused = check_job_put(change.put_job, source)
        if refused is not None:
            return refused
    if change.remove_job is not None:
        problem = by_problem(change.remove_job.by)
        if problem is not None:
            return invalid(problem, source)
    return _check_ledger_row(change.ledger_row, source)


def _check_ledger_row(row: OccurrenceRow | None, source: str) -> Failure | None:
    if row is None:
        return None
    # The tick's own rule allows a row with a mode only while it is running.
    if row.mode != "by_hand":
        return invalid("The ledger's row must be a run started by hand.", source)
    return check_tick_rows([row], {}, (), source)


def _check_sizes(
    change: ActChange, max_record_bytes: int, source: str
) -> Failure | None:
    # Each row is measured as JSON, so text that cannot be written as UTF-8
    # is refused here and never reaches the file.
    rows: list[object] = [
        *(() if change.delete is None else (change.delete.thing,)),
        *change.set_aside,
        *change.folders,
        *change.changes,
        *change.put_off,
        *change.operations,
    ]
    if change.ledger_row is not None:
        rows.append(change.ledger_row)
    for row in rows:
        try:
            size = saved_size(row)
        except ValueError:
            return invalid("A row of the change cannot be saved as JSON.", source)
        if size > max_record_bytes:
            return Failure(
                kind="too_large",
                effect="none",
                message=f"A row of the change is over {max_record_bytes} bytes.",
                source=source,
            )
    return None


def _act_problem(act: SavedAct) -> str | None:
    if not is_native_text(act.request_id):
        return "A request id must be 1 to 256 long."
    if not is_native_text(act.call):
        return "A call's name must be 1 to 256 long."
    if not is_hash(act.args_hash):
        return "args_hash must be a SHA-256 in hex."
    if not is_time_text(act.saved_at):
        return "saved_at must be in the saved time form."
    if act.session_id is not None and not is_id(act.session_id):
        return "The session id breaks the id rule."
    if act.proof is not None and (problem := proof_problem(act.proof)):
        return problem
    if act.v < 1:
        return "v must be 1 or more."
    return None


def _change_problem(change: ActChange) -> str | None:
    if change.service is not None and not change.service.events:
        return "The service's events must not be empty."
    if any(not is_id(part.session_id) for part in change.side_logs):
        return "A side log's session id breaks the id rule."
    if any(inbox_id < 1 for inbox_id in change.take_back):
        return "An inbox id to take back must be 1 or more."
    if change.mark_sent is not None and not is_hash(change.mark_sent.out_id):
        return "The out_id to mark sent must be a SHA-256 in hex."
    delete = change.delete
    if delete is not None and delete.thing.name.kind != "chat":
        return "A delete of a session must name a chat."
    for hold in change.holds:
        problem = _hold_problem(hold)
        if problem is not None:
            return problem
    return _rows_problem(change)


def _rows_problem(change: ActChange) -> str | None:
    for folder in change.folders:
        if not (is_id(folder.folder_id) and is_native_text(folder.name)):
            return "A folder needs an id by the id rule and a name 1 to 256 long."
        if not is_time_text(folder.created_at) or folder.v < 1:
            return "A folder's time must be in the saved form, and v 1 or more."
    if not all(map(is_id, change.cancel_asked)):
        return "Long work to cancel must be named by the id rule."
    problem = _set_aside_problem(change) or _changes_problem(change)
    if problem is not None:
        return problem
    for skip in change.skips:
        if not (is_job_id(skip.job_id) and is_time_text(skip.due_at)):
            return "A skip names a job id and a due time in the saved form."
    problem = _put_off_problem(change)
    if problem is not None:
        return problem
    return next(filter(None, map(_start_problem, change.operations)), None)


def _set_aside_problem(change: ActChange) -> str | None:
    if any(thing.name.kind == "chat" for thing in change.set_aside):
        return "A session is deleted by `delete`, which checks it first."
    session = () if change.delete is None else (change.delete.thing,)
    for thing in (*session, *change.set_aside):
        if not is_time_text(thing.at):
            return "The time of a delete must be in the saved form."
        if thing.title is None or thing.emptied_at is not None:
            return "A thing just deleted has a title and isn't emptied."
    return None


def _changes_problem(change: ActChange) -> str | None:
    if not all(is_time_text(each.at) for each in change.changes):
        return "A change's time must be in the saved form."
    return next(filter(None, (by_problem(each.by) for each in change.changes)), None)


def _put_off_problem(change: ActChange) -> str | None:
    if not all(map(is_native_text, change.bring_back)):
        return "What is brought back must be named by an id 1 to 256 long."
    for row in change.put_off:
        if not is_native_text(row.entry_id) or row.v < 1:
            return "What is put off needs an id 1 to 256 long, and v 1 or more."
        if not (is_time_text(row.since) and is_time_text(row.until)):
            return "The times of what is put off must be in the saved form."
    return None


def _start_problem(start: OperationStart) -> str | None:
    if not (is_id(start.operation_id) and is_native_text(start.started_by)):
        return "Long work needs an id by the id rule and the call that started it."
    if not is_time_text(start.started_at):
        return "Long work's start must be in the saved time form."
    if start.session_id is not None and not is_id(start.session_id):
        return "Long work's session id breaks the id rule."
    return None


def _hold_problem(hold: Hold) -> str | None:
    match hold:
        case LogUnchanged(session_id=session_id, seq=seq):
            if not is_id(session_id) or type(seq) is not int or seq < 0:
                return "A hold on a session's log names a session id and a seq."
        case RunOpen(session_id=session_id, run_id=run_id):
            if not (is_id(session_id) and is_id(run_id)):
                return "A hold on an open run names a session id and a run id."
        case _:
            return _row_hold_problem(hold)
    return None


def _row_hold_problem(
    hold: NoEventWithId | NoMessageWaiting | JobNotRunning | OutboxRowOpen,
) -> str | None:
    # The holds on one row: an event, a waiting message, a job, an outbox row.
    match hold:
        case NoEventWithId(session_id=session_id, event_id=event_id):
            if not (is_id(session_id) and is_hash(event_id)):
                return "A hold on an event names a session id and an event's hash."
        case NoMessageWaiting(session_id=session_id):
            if not is_id(session_id):
                return "A hold on a waiting message names a session id."
        case JobNotRunning(job_id=job_id):
            if not is_job_id(job_id):
                return "A hold on a job names a job id."
        case _:
            if not is_hash(hold.out_id):
                return "A hold on an outbox row names an out_id."
    return None
