"""Every port call that changes something, which a test may kill just before or after.

A crash point is a write: a call to a port method that changes something,
or that is a tool's or the model's action. A kill before a read is the same
as a kill after the write before it, so reads are listed only so a test can
tell that every member of every port was thought about. A point's name is
the port's short name and the method, such as `effects.begin`. The event
log has one point per event type, such as `log.append:tool_intent`.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.ports import ActionClass


@dataclass(frozen=True, slots=True)
class Write:
    """One port method that changes something.

    `port` is the Protocol's name, and `short` the name a crash point starts
    with. `on_service_path` is false for a write only the bench or a command
    makes, and for one with a table of its own, named where it is listed.
    """

    port: str
    method: str
    short: str
    on_service_path: bool = True


WRITES: tuple[Write, ...] = (
    Write("EventLog", "append", "log"),
    Write("Inbox", "accept", "inbox"),
    Write("Inbox", "mark_routed", "inbox"),
    Write("EffectLedger", "begin", "effects"),
    Write("EffectLedger", "finish", "effects"),
    Write("EffectLedger", "resolve", "effects"),
    Write("EffectLedger", "mark_undone", "effects"),
    Write("BlobStore", "put", "blobs"),
    # It makes a held blob count as new, so a kill after it keeps a blob
    # that a kill before it may let go.
    Write("BlobStore", "renew", "blobs"),
    Write("Outbox", "enqueue", "outbox"),
    Write("Outbox", "start_send", "outbox"),
    Write("Outbox", "mark_sent", "outbox"),
    Write("Outbox", "mark_failed", "outbox"),
    Write("Outbox", "give_up", "outbox"),
    Write("Conversations", "set_current", "conversations"),
    # For Telegram, the next `getUpdates` inside `receive` is what tells
    # Telegram that an update is confirmed, so it is killed like a write.
    Write("Channel", "receive", "channel"),
    Write("Channel", "ack", "channel"),
    Write("Channel", "send", "channel"),
    # It shows you something, so a kill after it has shown what a kill
    # before it has not.
    Write("Channel", "show_progress", "channel"),
    Write("ModelClient", "stream", "model"),
    # A read tool changes nothing here, but it is the read class's action,
    # and it may taint the session, which a kill after it must not lose.
    Write("ToolProvider", "call", "tools"),
    Write("ToolProvider", "apply", "tools"),
    Write("Executor", "run", "executor"),
    Write("Executor", "kill_all", "executor"),
    Write("TraceSink", "export", "trace"),
    Write("TraceSink", "clear_other_places", "trace"),
    Write("TraceSink", "forget", "trace"),
    Write("TraceCursor", "move", "cursor"),
    Write("TraceCursor", "reset", "cursor", on_service_path=False),
    Write("JobLedger", "record_tick", "jobs"),
    Write("JobLedger", "move", "jobs"),
    # A chat's tool sets up or changes a job. The app's acts save theirs
    # through the act store, and no run says yet where its
    # job stands.
    Write("JobStore", "put", "saved_jobs"),
    Write("JobStore", "keep_here", "saved_jobs"),
    Write("JobStore", "stand", "saved_jobs", on_service_path=False),
    # What a check's look found is saved once, and then told or let go.
    Write("FindingStore", "save", "findings"),
    Write("FindingStore", "make_due", "findings"),
    Write("FindingStore", "mark_told", "findings"),
    Write("FindingStore", "drop", "findings"),
    Write("Undoer", "put_back", "undo"),
    Write("ExperimentLedger", "append", "experiments", on_service_path=False),
    Write("BenchJobs", "run", "bench", on_service_path=False),
    Write("MemoryStore", "put", "memory"),
    Write("MemoryStore", "change", "memory"),
    # The service stores a config when the model proposes a skill.
    Write("ConfigStore", "put", "config"),
    # Only `config status` removes what cut writes left.
    Write("ConfigStore", "remove_cut_writes", "config", on_service_path=False),
    # The service appends a proposed skill's row, and the rollout's moves.
    Write("RolloutLedger", "append", "rollout"),
    # Building a child's tools may start something outside the process, such
    # as a container, and letting them go stops it. The service does both
    # when its model starts a sub-run.
    Write("ChildTools", "open", "children"),
    Write("ChildTools", "close", "children"),
    # A copy of a repository and its saves, which the service's coding lane
    # makes, saves, marks and discards, and whose saves a tests run exports.
    Write("Workspace", "create", "workspace"),
    Write("Workspace", "diff", "workspace"),
    Write("Workspace", "export", "workspace"),
    Write("Workspace", "discard", "workspace"),
    Write("Workspace", "mark_tainted", "workspace"),
    Write("Workspace", "mark_kept_here", "workspace"),
    Write("Workspace", "send_out", "workspace"),
    Write("Workspace", "end_processes", "workspace"),
    # Kept apart from the kills of the service's stories: `test_files_here.py`
    # and the port's contract cut a run off after a write and in a command. A
    # kill before `drop` or `let_go` leaves a file kept that need not be.
    Write("FilesKeptHere", "keep", "files_here", on_service_path=False),
    Write("FilesKeptHere", "drop", "files_here", on_service_path=False),
    Write("FilesKeptHere", "begin", "files_here", on_service_path=False),
    Write("FilesKeptHere", "settle", "files_here", on_service_path=False),
    Write("FilesKeptHere", "let_go", "files_here", on_service_path=False),
    # Each fetch moves refs in the stage, and a push moves a branch of the
    # remote; a kill part way leaves the refs some fetch or push would.
    Write("RepoRemote", "fetch_pull", "remote"),
    Write("RepoRemote", "fetch_branches", "remote"),
    # It fetches as `fetch_branches` does, then points the joined stage at
    # the one commit the same fetches make again.
    Write("RepoRemote", "fetch_for_copy", "remote"),
    # It writes only objects, which the same call makes again.
    Write("RepoRemote", "part_save", "remote"),
    Write("RepoRemote", "push", "remote"),
    # It writes the commit and points the workspace's push ref at it; a kill
    # part way leaves an object or a ref that the same call makes again.
    Write("RepoRemote", "commit_for_push", "remote"),
    # It kills processes, so a kill part way leaves some of them running.
    # The service ends them after each coding turn and at each start.
    Write("WallProcesses", "end", "wall_processes"),
    # It makes and removes a folder for the run, and the tests in it may
    # write anywhere that folder's wall allows. A copy's run_tests runs it.
    Write("TestRunner", "run", "test_runner"),
    # Each may refresh a sign-in and save the new tokens. The service asks
    # for a token at each connector call, and a job's start for a fresh one.
    Write("CredentialBroker", "token", "broker"),
    Write("CredentialBroker", "renew", "broker"),
    Write("CredentialBroker", "ensure_fresh", "broker"),
    # Only the broker saves a secret: at a sign-in, and on the service's
    # path when a refresh gives new tokens. Only a sign-out removes one.
    Write("SecretStore", "put", "secrets"),
    Write("SecretStore", "remove", "secrets", on_service_path=False),
    # The undo of a connector change: a call that leaves this Mac. The
    # service makes it when it carries out an undo you said yes to.
    Write("Compensator", "compensate", "compensator"),
    # Each is made inside a tool's apply or an undo, whose own points stand
    # around it.
    Write("Reminders", "add", "reminders"),
    Write("Reminders", "remove", "reminders"),
    # The owner link saves each act of yours, with the change it makes, in
    # one transaction; a note saves an act whose change is a file; the sweep
    # drops old acts.
    Write("ActStore", "save", "acts"),
    Write("ActStore", "note", "acts"),
    Write("ActStore", "drop_before", "acts"),
    # An artifact's edits, and a comment on one, each in one transaction. The
    # work on comments is killed around each of its writes in
    # tests/test_comment_kills.py, for no chat's message ever reaches it.
    Write("ArtifactStore", "make", "artifacts", on_service_path=False),
    Write("ArtifactStore", "save", "artifacts", on_service_path=False),
    Write("ArtifactStore", "delete", "artifacts", on_service_path=False),
    Write("ArtifactStore", "bring_back", "artifacts", on_service_path=False),
    Write("ArtifactStore", "empty", "artifacts", on_service_path=False),
    Write("ArtifactComments", "add", "comments", on_service_path=False),
    Write("ArtifactComments", "add_line", "comments", on_service_path=False),
    # Long work saves how far it has come and how it ended; a new process
    # fails the work its last one left running; the sweep drops old ended
    # work.
    Write("OperationStore", "progress", "operations"),
    Write("OperationStore", "end", "operations"),
    Write("OperationStore", "fail_running", "operations"),
    Write("OperationStore", "drop_ended_before", "operations"),
    # The enrolled keys, written whole when a key is enrolled, dropped or
    # signs a confirmation.
    Write("KeyFile", "write", "keys"),
)

READS: Mapping[str, frozenset[str]] = {
    "EventLog": frozenset({"read", "sessions", "tail", "head", "session_of_run"}),
    "Inbox": frozenset({"pending", "session_of"}),
    "EffectLedger": frozenset({"unresolved", "effects_of", "effect", "went_out"}),
    "BlobStore": frozenset({"get", "exists", "held_as"}),
    "JobStore": frozenset({"all", "used_ids"}),
    "FindingStore": frozenset({"waiting", "of_job"}),
    "Outbox": frozenset(
        {"due", "session_of", "session_of_approval", "rows_of", "row", "sent_between"}
    ),
    "Conversations": frozenset({"current"}),
    "ProofCheck": frozenset({"signed"}),
    # Each opens a file in a program that ends with the call, and saves nothing.
    "ImagePreparer": frozenset({"prepare", "prepare_part"}),
    "PdfReader": frozenset({"read", "draw"}),
    "SheetCalculator": frozenset({"work_out"}),
    "WordReader": frozenset({"read"}),
    "WorkbookReader": frozenset({"read"}),
    "WorkbookWriter": frozenset({"write"}),
    "DocumentWriter": frozenset({"write"}),
    "DiagramLayout": frozenset({"lay_out"}),
    "Anchor": frozenset({"kind", "read"}),
    "KeyFile": frozenset({"read"}),
    # Asks the provider for a page that costs nothing.
    "KeyCheck": frozenset({"check"}),
    "ActStore": frozenset({"find"}),
    # Each works on text and parts in memory. The saving is the store's.
    "ArtifactForm": frozenset(
        {
            "type",
            "results",
            "how_to",
            "read",
            "blank",
            "scope",
            "called",
            "carried",
            "arranged",
            "written",
            "shown",
            "rewrite",
            "insert",
            "word",
            "words",
            "label",
            "faults",
        }
    ),
    "TypedText": frozenset({"edits"}),
    # Each makes something of the slides it is given. Nothing is saved.
    "SlidesFile": frozenset({"write"}),
    "SlidesLayout": frozenset({"lay_out"}),
    # It opens a page to look at it. The page gets its rows and saves none.
    "PageTrial": frozenset({"try_out"}),
    "ArtifactLibrary": frozenset(
        {
            "head",
            "get",
            "get_at",
            "part_at",
            "versions",
            "with_setting",
            "look_ups",
            "your_hand",
            "all",
            "deleted",
            "find",
            "mark",
        }
    ),
    "ArtifactComments": frozenset({"on", "get", "waiting", "in_chat", "mark"}),
    # A copy is added and settled in the service's own transactions.
    "ArtifactSends": frozenset({"of", "get"}),
    "SentDocuments": frozenset({"read"}),
    "FolderStore": frozenset({"all", "filed"}),
    "DeletedStore": frozenset({"get", "kept", "blobs_of"}),
    # A folder is opened and closed in the service's own transactions.
    "DiskFolderStore": frozenset({"all"}),
    "FilesKeptHere": frozenset({"at", "gone"}),
    "PlaceNames": frozenset({"name_of"}),
    "LinkStore": frozenset({"linked_to", "linked_from"}),
    "ChangeStore": frozenset({"of"}),
    "ChangesMade": frozenset({"newest"}),
    "PutOffStore": frozenset({"after"}),
    "SessionSearch": frozenset({"names", "texts", "open_texts", "chats", "runs"}),
    "WebSearch": frozenset({"search"}),
    "NameFinder": frozenset({"people_in"}),
    "OperationStore": frozenset({"get", "all"}),
    "Channel": frozenset({"capabilities"}),
    "ModelClient": frozenset({"profile", "count_tokens"}),
    "ToolProvider": frozenset({"list_tools", "plan", "check", "target"}),
    "Executor": frozenset({"wall"}),
    "TraceSink": frozenset({"leaves_this_mac"}),
    "TraceCursor": frozenset({"read"}),
    "TraceViewer": frozenset({"holds", "chat_page"}),
    "Mailbox": frozenset({"since"}),
    "JobLedger": frozenset(
        {
            "horizons",
            "newest_due",
            "unsettled",
            "rows",
            "page",
            "count",
            "due_between",
            "ended_between",
            "of_session",
            "newest_ok",
            "skips",
            "mail_marks",
        }
    ),
    # A check reads the work folder and changes nothing, and its verdict
    # is kept only by the `check_verdict` event that follows it. A wake
    # test is the same, and its answer is kept by `wake_checked`.
    "Check": frozenset({"run", "wake"}),
    "Undoer": frozenset({"changes", "now", "entry_of"}),
    "ExperimentLedger": frozenset({"rows"}),
    "BenchJobs": frozenset({"trials"}),
    "Clock": frozenset({"now", "monotonic", "sleep", "sleep_until"}),
    "IdSource": frozenset({"new_id"}),
    "CredentialBroker": frozenset({"signed_in_at"}),
    "SecretStore": frozenset({"get"}),
    "HealthCheck": frozenset({"health"}),
    "ModelList": frozenset({"offered"}),
    "ModelServers": frozenset({"look"}),
    "MemoryStore": frozenset({"changes", "get", "items", "recall"}),
    "ConfigStore": frozenset({"get", "ids"}),
    "RolloutLedger": frozenset({"rows"}),
    "Workspace": frozenset({"newest", "workspaces", "base_entries"}),
    "Reminders": frozenset({"has"}),
    "RepoHost": frozenset({"repos"}),
    "SkillSource": frozenset({"read"}),
    "RepoRemote": frozenset({"branches", "not_on_remote", "push_commit"}),
    # The screen changes nothing: a kill during a score is a kill before
    # the batch of screen results.
    "Screen": frozenset({"score"}),
    # The service serves the owner link and never calls it. A client's act
    # writes through the service's stores, and a kill is tested at those.
    "OwnerLink": frozenset({"hello", "read", "act", "watch"}),
    "WatchStream": frozenset({"next", "close"}),
}

# Each event type the code saves. A batch of the log reaches the point of
# every type it holds; the act store saves the types below on its own.
EVENT_TYPES: frozenset[str] = frozenset(
    {
        "session_started",
        "run_started",
        "user_message",
        "model_request",
        "model_response",
        "account_picked",
        "model_gave_way",
        "tool_intent",
        "tool_result",
        "limit_hit",
        "cancelled",
        "reply_ready",
        "reply_sent_back",
        "run_end",
        "route_decided",
        "context_trimmed",
        "compaction_request",
        "compaction",
        "context_too_large",
        "approval_asked",
        "approval_answered",
        "approval_expired",
        "approval_superseded",
        "memory_candidate",
        "memory_snapshot",
        "answer_not_taken",
        "check_verdict",
        "undo_planned",
        "effects_undone",
        "screen_result",
        "workspace_saved",
        "workspace_marked",
        "outward_held",
        "pings_began",
        "wake_checked",
        "session_named",
        "session_moved",
        "mode_changed",
        "privacy_changed",
        "chat_sent_out",
        "chat_model_set",
        "chat_answering_set",
        "run_seen",
        "message_taken_back",
        "answer_saved",
        "repeat_offered",
        "repeat_declined",
        "notice_saved",
        "session_deleted",
        "session_brought_back",
        "session_emptied",
        "spend_noted",
        "sign_in_awaited",
        "signed_in_again",
        "send_read",
        "second_reading",
    }
)

# The types only the act store saves, in one transaction with your act, or for a
# deleted session with what happens to its rows: never by `EventLog.append`. A
# kill there lands at that save's own point, so the log has no point for them.
SAVED_BY_ACTS: frozenset[str] = frozenset(
    {
        "session_named",
        "session_moved",
        "mode_changed",
        "privacy_changed",
        "chat_sent_out",
        "chat_model_set",
        "chat_answering_set",
        "run_seen",
        "message_taken_back",
        "answer_saved",
        "repeat_offered",
        "repeat_declined",
        "notice_saved",
        "session_deleted",
        "session_brought_back",
        "session_emptied",
    }
)

ALL_CLASSES: frozenset[ActionClass] = frozenset(
    {"read", "reversible_write", "compensable", "irreversible", "external_message"}
)
_CHANGES = ALL_CLASSES - {"read"}

# The points on a tool call's path, from the reply that names the call to
# the result that answers it, and the classes whose path reaches each. The
# question's points are those of a call that asks for your yes, and
# `effects.resolve` is reached when a change with a probe cannot say
# whether it happened.
PATH_POINTS: Mapping[str, frozenset[ActionClass]] = {
    "log.append:model_response": ALL_CLASSES,
    "tools.call": frozenset({"read"}),
    "effects.begin": _CHANGES,
    "log.append:tool_intent": ALL_CLASSES,
    "log.append:approval_asked": ALL_CLASSES,
    "outbox.enqueue": ALL_CLASSES,
    "outbox.start_send": ALL_CLASSES,
    "channel.send": ALL_CLASSES,
    "outbox.mark_sent": ALL_CLASSES,
    "inbox.accept": ALL_CLASSES,
    "log.append:approval_answered": ALL_CLASSES,
    "inbox.mark_routed": ALL_CLASSES,
    "log.append:approval_expired": ALL_CLASSES,
    "tools.apply": _CHANGES,
    "effects.finish": _CHANGES,
    "effects.resolve": frozenset({"reversible_write", "compensable"}),
    "log.append:tool_result": ALL_CLASSES,
}

_POINTS = {f"{write.short}.{write.method}" for write in WRITES}
# These only read, so no write gives their counted names.
_SHORTS = {write.port: write.short for write in WRITES} | {
    "Check": "check",
    "FolderStore": "folders",
    "DeletedStore": "deleted",
    "LinkStore": "links",
    "ChangeStore": "changes",
    "ChangesMade": "changes_made",
    "PutOffStore": "put_off",
    "SessionSearch": "search",
    "WebSearch": "web_search",
    "NameFinder": "names",
    "ProofCheck": "proofs",
    "Anchor": "anchor",
}
# A job tick that writes nothing is counted as a read of its own name, so
# quiet ticks add no kills.
_READ_POINTS = {
    f"{_SHORTS[port]}.{method}"
    for port, methods in READS.items()
    if port in _SHORTS
    for method in methods
} | {"jobs.idle_tick"}


def _points_of_write(write: Write) -> frozenset[str]:
    if (write.short, write.method) == ("log", "append"):
        return frozenset(f"log.append:{kind}" for kind in EVENT_TYPES - SAVED_BY_ACTS)
    return frozenset({f"{write.short}.{write.method}"})


# Every crash point the running service may reach.
SERVICE_POINTS: frozenset[str] = frozenset(
    point
    for write in WRITES
    if write.on_service_path
    for point in _points_of_write(write)
)


def points_of(name: str) -> tuple[str, ...]:
    """Give the crash points a counted call reaches: none for a read.

    A counted call is named by its point, then a space and a detail, such as
    `tools.apply put`. A call of the log's `append` names the types of its
    batch, such as `log.append run_started,user_message`, and reaches the
    point of each. A name that is neither a write's point nor a read's
    raises, so a misnamed write is never left out of the kills.
    """
    point, _, detail = name.partition(" ")
    if point == "log.append":
        kinds = detail.split(",")
        if wrong := sorted(set(kinds) & SAVED_BY_ACTS):
            raise ValueError(f"{wrong} are saved only by the act store")
        return tuple(f"log.append:{kind}" for kind in kinds)
    if point in _POINTS:
        return (point,)
    if point in _READ_POINTS:
        return ()
    raise ValueError(f"{point} names no write and no read of a port")
