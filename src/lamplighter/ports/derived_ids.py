"""The ids worked out from where a thing sits, so a resumed step finds the same one."""

import hashlib

from lamplighter.ports.json_text import canonical_json
from lamplighter.ports.trace_sink import SpanKind


def event_id_for(session_id: str, seq: int) -> str:
    """Give the id of the event at `seq` in a session. Not for a user message."""
    return _hash(["event", session_id, seq])


def inbound_event_id(channel: str, native_id: str) -> str:
    """Give the id of the user message event made from one inbound message.

    The same message that arrives twice gets the same id, so the log's unique
    index refuses the second copy.
    """
    return _hash(["inbound", channel, native_id])


def effect_key(session_id: str, reply_seq: int, call_index: int, attempt: int) -> str:
    """Give the key of one run of one tool call.

    A resumed step works out the same key from what is saved, and so finds
    the intent it wrote before the kill.
    """
    return _hash(["effect", session_id, reply_seq, call_index, attempt])


def artifact_id_for(key: str) -> str:
    """Give the id of the artifact that one tool call makes, from its `effect_key`.

    The call run again after a kill then names the same artifact, and the
    store keeps the one it made.
    """
    return "a-" + _hash(["artifact", key])[:12]


def artifact_part_id_for(key: str, count: int) -> str:
    """Give the id of the part a tool call adds as its number `count`."""
    return "p-" + _hash(["artifact_part", key, count])[:12]


def out_id_for(session_id: str, seq: int) -> str:
    """Give the id of the message to you made from the event at `seq`.

    The event is the run's reply_ready, the approval_asked of a question,
    or the memory_snapshot of a session whose memory could not be read, so
    a step that runs again after a kill enqueues the same row and the
    outbox keeps one.
    """
    return _hash(["out", session_id, seq])


def closed_out_id(session_id: str, seq: int) -> str:
    """Give the id of the notice that a question ended with nothing run.

    `seq` is the question's approval_asked. Its two such endings, expiry and
    a message that set it aside, share the id, so the outbox keeps only the
    first one put and refuses the other.
    """
    return _hash(["closed", session_id, seq])


def not_taken_out_id(session_id: str, event_id: str, text: str) -> str:
    """Give the id of the notice that a message was not taken as an answer.

    `event_id` is the used-up message's own, which exists before anything
    is saved, so a pass that makes the same move after a kill puts the same
    row, which the outbox keeps once. `text` is the notice's: a pass after a
    kill may find the question closed meanwhile and say so, which is a new
    notice and not a clash with the first.
    """
    return _hash(["not_taken", session_id, event_id, text])


def closed_answer_out_id(channel: str, native_id: str) -> str:
    """Give the id of the notice that a press came for a session with no run open.

    It is worked out from the press itself, as its inbox row is.
    """
    return _hash(["closed_answer", channel, native_id])


def job_session_id(key: str) -> str:
    """Give the session of one occurrence of a job, from its key.

    A tick that runs again after a kill names the same session, so the run
    it starts is the one the ledger's row points to.
    """
    return _hash(["job_session", key])


def shadow_session_id(candidate: str, key: str) -> str:
    """Give the session that rehearses one occurrence of a job on a candidate.

    Each candidate gets its own, so a later rollout of another candidate
    never carries on a rehearsal of this one.
    """
    return _hash(["shadow_session", candidate, key])


def rehearsal_session_id(key: str) -> str:
    """Give the session of a rehearsal you asked for, from its key.

    The act that asks for it and the worker that carries it on both work
    it out from the key, so a repeat after a kill names the same session.
    """
    return _hash(["rehearsal_session", key])


def job_notice_out_id(session_id: str, key: str, reason: str) -> str:
    """Give the id of the notice that a job's occurrence was not run.

    A start that tries the occurrence again after a kill puts the same row,
    which the outbox keeps once. The reason is part of the id, so the next
    start can tell from the outbox alone why a refusal it finds was made.
    """
    return _hash(["job_notice", session_id, key, reason])


def workspace_notice_out_id(session_id: str) -> str:
    """Give the id of the notice that a coding session could not start in its copy.

    There is one for each session: a step that runs again after a kill puts
    the same row, which the outbox keeps once, and a later message that
    meets the same refusal finds the notice already said.
    """
    return _hash(["workspace_notice", session_id])


def side_log_id(session_id: str) -> str:
    """Give the stream that holds the owner's own acts on a session.

    A name, a move, a mode or an answer saved from the Mac goes here and not
    in the session's own stream, so it never takes the place a run holds
    there. It is worked out from the session, so any reader can find it.
    """
    return _hash(["side_log", session_id])


def service_session_id() -> str:
    """Give the service's own session, which holds its notices.

    There is one for each store, so every writer, the service and a
    command at the Mac alike, names the same stream.
    """
    return _hash(["service_session"])


def deleted_notice_id(session_id: str, exported_to: str) -> str:
    """Give the id of the notice that a session was deleted into an export.

    It is worked out from the session and its export's folder. A delete
    tried again exports into the same folder, so it names the same notice,
    and a later session under the same id, deleted into another folder, has
    a notice of its own.
    """
    return _hash(["deleted", session_id, exported_to])


def notice_out_id(notice_id: str) -> str:
    """Give the id of a notice's row for the Mac.

    It is worked out from the notice and not from the seq of the event that
    saves it, because the store gives that seq inside the same transaction.
    """
    return _hash(["notice", notice_id])


def phone_copy_out_id(out_id: str) -> str:
    """Give the id of the phone's copy of a row whose first place is the Mac.

    It is worked out from the Mac's row, so the two are always a pair.
    """
    return _hash(["phone", out_id])


def session_id_for(channel: str, native_id: str) -> str:
    """Give the session a chat's message starts when it has no current session.

    A message given again after a kill starts the same session, so the
    session saved as current before the kill is the one it names.
    """
    return _hash(["session", channel, native_id])


def session_workspace_id(session_id: str) -> str:
    """Give the id of the copy a coding session asks for when it starts.

    It is `w` and 16 hex characters, which every workspace adapter can use
    as a folder's and a branch's name. It is worked out from the session,
    so a command given again after a kill asks for the same copy and never
    makes a second.
    """
    return "w" + _hash(["workspace", "session", session_id])[:16]


def job_workspace_id(
    job_id: str, repo: str, base: str | None, private: bool, generation: int
) -> str:
    """Give the id of the copy a coding job's occurrences work in.

    It is in the form `session_workspace_id` gives. It is worked out from
    the job, its repository, its base as the jobs file writes it, its
    privacy and its generation, the number of the job's copies discarded
    so far. So every occurrence of one job shares a copy, a private job
    and a cloud one never do, and a discard or a change of repository,
    base or privacy gives the next occurrence a new one.
    """
    place = "private" if private else "cloud"
    key = ["workspace", "job", job_id, repo, base or "", place, generation]
    return "w" + _hash(key)[:16]


def turned_away_out_id(session_id: str, channel: str, native_id: str) -> str:
    """Give the id of the notice that a closed session did not read a message.

    It is worked out from the message, so a turn that runs again after a
    kill puts the same row, which the outbox keeps once.
    """
    return _hash(["turned_away", session_id, channel, native_id])


def not_run_out_id(session_id: str, channel: str, native_id: str) -> str:
    """Give the id of the notice that a message started no run, and why.

    It is worked out from the message, so a turn that runs again after a
    kill puts the same row, which the outbox keeps once.
    """
    return _hash(["not_run", session_id, channel, native_id])


def sub_session_id(parent_session_id: str, intent_seq: int) -> str:
    """Give the session of the child that one call of a parent run starts.

    It is `c` and 24 hex characters, worked out from the parent's session
    and the seq of the call's saved intent, so a pass after a kill names the
    same child and never starts a second one.
    """
    data = b"sub_run\x00" + f"{parent_session_id}\x00{intent_seq}".encode()
    return "c" + hashlib.sha256(data).hexdigest()[:24]


def comment_session_id(comment_id: str) -> str:
    """Give the session of the helper that works on one comment.

    It is worked out from the comment, so after a kill the same helper goes
    on, and your reply reaches the one that knows what came before.
    """
    return _hash(["comment_session", comment_id])


def automatic_answer_id(approval_id: str) -> str:
    """Give the event id of the answer saved with a question nobody answers.

    It is the bench's answer in a trial, and a rehearsal's no.
    """
    # The word was the bench's alone when trials first saved these ids, and
    # it stays so that those ids stay the same.
    return _hash(["bench_answer", approval_id])


def trace_id_for(layout: int, session_id: str, run_id: str) -> str:
    """Give the trace id of one run: 32 hex characters.

    A run is known by its session and its run id together, because nothing
    stops two sessions from holding the same run id. `layout` is the number
    of the rules that make spans, so spans built under new rules never meet
    old ones in a store that keeps the first copy of an id.
    """
    return _hash(["trace", layout, session_id, run_id])[:32]


def span_id_for(layout: int, run_id: str, role: SpanKind, event_id: str) -> str:
    """Give the id of the span made from one event in one role: 16 hex characters.

    The role is there because a step and its model call are made from the
    same event. The run id is there because an event id comes back when a
    deleted session's id is used again, and a run id is new every time.
    """
    return _hash(["span", layout, run_id, role, event_id])[:16]


def approval_code(approval_id: str) -> str:
    """Give the four digits you type to answer a question that needs the code.

    They are worked out from the question's id, so every copy of the
    question, one shown again after a restart included, has the same code.
    """
    data = b"lamplighter approval code\x00" + approval_id.encode("utf-8")
    number = int.from_bytes(hashlib.sha256(data).digest(), "big")
    return f"{number % 10_000:04d}"


def _hash(items: list[str | int]) -> str:
    # The first item names the kind of id, so two kinds never share a hash.
    return hashlib.sha256(canonical_json(items).encode("utf-8")).hexdigest()
