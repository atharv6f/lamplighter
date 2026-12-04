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
    makes, which the service never reaches.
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
    # It moves a blob's expiry, so a kill after it keeps the blob longer.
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
    Write("Channel", "show_progress", "channel"),
    Write("ModelClient", "stream", "model"),
    # A read tool changes nothing here, but it is the read class's action,
    # and it may taint the session, which a kill after it must not lose.
    Write("ToolProvider", "call", "tools"),
    Write("ToolProvider", "apply", "tools"),
    Write("Executor", "run", "executor"),
    Write("Executor", "kill_all", "executor"),
    # A check runs a program on the run's work, as a tool does.
    Write("Check", "run", "check"),
    Write("Undoer", "put_back", "undoer"),
    Write("TraceSink", "export", "trace"),
    Write("TraceCursor", "move", "cursor"),
    Write("TraceCursor", "reset", "cursor", on_service_path=False),
    Write("JobLedger", "record_tick", "jobs"),
    Write("JobLedger", "move", "jobs"),
    Write("ExperimentLedger", "append", "experiments", on_service_path=False),
    Write("BenchJobs", "run", "bench", on_service_path=False),
    Write("MemoryStore", "put", "memory"),
    Write("MemoryStore", "change", "memory"),
    # Nothing on the service's path stores a config.
    Write("ConfigStore", "put", "config", on_service_path=False),
    # Only `config status` removes what cut writes left.
    Write("ConfigStore", "remove_cut_writes", "config", on_service_path=False),
    # Only the loop's commands write the rollout ledger so far.
    Write("RolloutLedger", "append", "rollout", on_service_path=False),
    # Building a child's tools may start something outside the process, such
    # as a container, and letting them go stops it. No caller of the
    # service offers a sub-run yet.
    Write("ChildTools", "open", "children", on_service_path=False),
    Write("ChildTools", "close", "children", on_service_path=False),
    # A copy of a repository and its saves, which the service's coding lane
    # makes, saves, marks and discards, and whose saves a tests run exports.
    Write("Workspace", "create", "workspace"),
    Write("Workspace", "diff", "workspace"),
    Write("Workspace", "export", "workspace"),
    Write("Workspace", "discard", "workspace"),
    Write("Workspace", "mark_tainted", "workspace"),
    Write("Workspace", "mark_private", "workspace"),
    Write("Workspace", "end_processes", "workspace"),
    # Each fetch moves refs in the stage, and a push moves a branch of the
    # remote; a kill part way leaves the refs some fetch or push would.
    Write("RepoRemote", "fetch_pull", "remote"),
    Write("RepoRemote", "fetch_branches", "remote"),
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
)

READS: Mapping[str, frozenset[str]] = {
    "EventLog": frozenset({"read", "sessions", "tail"}),
    "Inbox": frozenset({"pending", "session_of"}),
    "EffectLedger": frozenset({"unresolved", "effects_of"}),
    "BlobStore": frozenset({"get", "exists"}),
    "Outbox": frozenset({"due", "session_of", "session_of_approval", "rows_of"}),
    "Conversations": frozenset({"current"}),
    "Channel": frozenset({"capabilities"}),
    "ModelClient": frozenset({"profile", "count_tokens"}),
    "ToolProvider": frozenset({"list_tools", "plan", "check", "target"}),
    "Executor": frozenset({"wall"}),
    "TraceSink": frozenset({"leaves_this_mac"}),
    "TraceCursor": frozenset({"read"}),
    "JobLedger": frozenset(
        {
            "horizons",
            "newest_due",
            "unsettled",
            "rows",
            "due_between",
            "ended_between",
            "of_session",
        }
    ),
    "Undoer": frozenset({"changes", "entry_of", "now"}),
    "ExperimentLedger": frozenset({"rows"}),
    "BenchJobs": frozenset({"trials"}),
    "Clock": frozenset({"now", "monotonic", "sleep", "sleep_until"}),
    "IdSource": frozenset({"new_id"}),
    "SecretStore": frozenset({"get"}),
    "HealthCheck": frozenset({"health"}),
    "MemoryStore": frozenset({"get", "items", "recall"}),
    "ConfigStore": frozenset({"get", "ids"}),
    "RolloutLedger": frozenset({"rows"}),
    "Workspace": frozenset({"newest", "workspaces", "base_entries"}),
    "RepoRemote": frozenset({"branches", "not_on_remote", "push_commit"}),
}

# Each event type `EventLog.append` may be given. A batch reaches the point
# of every type it holds.
EVENT_TYPES: frozenset[str] = frozenset(
    {
        "session_started",
        "run_started",
        "user_message",
        "model_request",
        "model_response",
        "tool_intent",
        "tool_result",
        "limit_hit",
        "cancelled",
        "reply_ready",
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
        "check_verdict",
        "answer_not_taken",
        "undo_planned",
        "effects_undone",
        "workspace_saved",
        "workspace_marked",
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
_SHORTS = {write.port: write.short for write in WRITES}
_READ_POINTS = {
    f"{_SHORTS[port]}.{method}"
    for port, methods in READS.items()
    if port in _SHORTS
    for method in methods
}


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
        return tuple(f"log.append:{kind}" for kind in detail.split(","))
    if point in _POINTS:
        return (point,)
    if point in _READ_POINTS:
        return ()
    raise ValueError(f"{point} names no write and no read of a port")
