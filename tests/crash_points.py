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
    Write("BlobStore", "put", "blobs"),
    Write("Outbox", "enqueue", "outbox"),
    Write("Outbox", "start_send", "outbox"),
    Write("Outbox", "mark_sent", "outbox"),
    Write("Outbox", "mark_failed", "outbox"),
    # For Telegram, the next `getUpdates` inside `receive` is what tells
    # Telegram that an update is confirmed, so it is killed like a write.
    Write("Channel", "receive", "channel"),
    Write("Channel", "ack", "channel"),
    Write("Channel", "send", "channel"),
    Write("ModelClient", "stream", "model"),
    # A read tool changes nothing here, but it is the read class's action,
    # and it may taint the session, which a kill after it must not lose.
    Write("ToolProvider", "call", "tools"),
    Write("ToolProvider", "apply", "tools"),
    Write("Executor", "run", "executor"),
    Write("Executor", "kill_all", "executor"),
    Write("TraceSink", "export", "trace"),
    Write("TraceCursor", "move", "cursor"),
    Write("TraceCursor", "reset", "cursor", on_service_path=False),
    Write("JobLedger", "record_tick", "jobs"),
    Write("JobLedger", "move", "jobs"),
    Write("ExperimentLedger", "append", "experiments", on_service_path=False),
    Write("BenchJobs", "run", "bench", on_service_path=False),
)

READS: Mapping[str, frozenset[str]] = {
    "EventLog": frozenset({"read", "sessions", "tail"}),
    "Inbox": frozenset({"pending"}),
    "EffectLedger": frozenset({"unresolved", "effects_of"}),
    "BlobStore": frozenset({"get", "exists"}),
    "Outbox": frozenset({"due"}),
    "Channel": frozenset[str](),
    "ModelClient": frozenset({"profile", "count_tokens"}),
    "ToolProvider": frozenset({"list_tools", "plan", "check", "target"}),
    "Executor": frozenset({"wall"}),
    "TraceSink": frozenset({"leaves_this_mac"}),
    "TraceCursor": frozenset({"read"}),
    "JobLedger": frozenset({"horizons", "newest_due", "unsettled", "rows"}),
    "ExperimentLedger": frozenset({"rows"}),
    "BenchJobs": frozenset({"trials"}),
    "Clock": frozenset({"now", "monotonic", "sleep", "sleep_until"}),
    "IdSource": frozenset({"new_id"}),
    "SecretStore": frozenset({"get"}),
    "HealthCheck": frozenset({"health"}),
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
    }
)
