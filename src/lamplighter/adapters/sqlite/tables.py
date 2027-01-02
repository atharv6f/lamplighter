"""Every table of the store: which columns hold JSON, and whose rows are whose.

The delete of a thing, the sweep of unused blobs and the reading of a row's
JSON all go by this one list, so a new table can't be missed by one of them.
A test holds the list to the layout: a table or a text column that isn't
here fails it.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from lamplighter.ports import (
    COMMENT_CHANNEL,
    ThingKind,
    comment_session_id,
    side_log_id,
)


@dataclass(frozen=True, slots=True)
class Table:
    """One table: what each text column holds, and which of its rows are a thing's.

    `json` names the columns that hold saved JSON, which may name a blob by
    its hash. `plain` names every other text column, and none of them names
    a blob. `rows_of` holds, for each kind with rows here that go with it
    when it is deleted, the condition that finds them, with `:id` for the
    thing's id, `:side_log` for a chat's side log's and `:helper` for the
    session of a comment's helper. `ids_of` gives all three.
    A table without one keeps its rows whatever is deleted. `in_order` is the
    column that says in which order rows were added, for putting them back.
    """

    name: str
    json: tuple[str, ...]
    plain: tuple[str, ...]
    rows_of: Mapping[ThingKind, str] = field(default_factory=dict[ThingKind, str])
    in_order: str = "rowid"


def ids_of(thing_id: str) -> dict[str, str]:
    """Give what the conditions of a table's rows name, for one thing.

    A chat's side log is a stream of its own, kept under an id worked out
    from the chat's, and so is the session of the helper of a comment.
    """
    return {
        "id": thing_id,
        "side_log": side_log_id(thing_id),
        "helper": comment_session_id(thing_id),
    }


# An inbox row not yet routed that is for a chat: its conversation is the
# chat, as a terminal's message names it, or a conversation whose current
# session the chat is.
UNROUTED_FOR = (
    "routed_session_id IS NULL AND (json_extract(inbound, '$.conversation') = :id"
    " OR EXISTS (SELECT 1 FROM conversations AS c WHERE c.session_id = :id"
    " AND c.channel = inbox.channel"
    " AND c.conversation = json_extract(inbox.inbound, '$.conversation')))"
)
# A chat's inbox rows: those routed to it, and those taken back that no run
# has used up yet, which hold its words too.
INBOX_OF = f"routed_session_id = :id OR (taken_back = 1 AND {UNROUTED_FOR})"
# What a comment's helper was sent: the comment, with the part it is on. One
# stopped before its run began leaves a row not yet routed.
_HELPERS_INBOX = (
    "routed_session_id = :helper OR (routed_session_id IS NULL"
    f" AND channel = '{COMMENT_CHANNEL}'"
    " AND json_extract(inbound, '$.conversation') = :helper)"
)
# Each act on a comment answered with the comment as it then was.
_ACTS_ON_COMMENT = (
    "call LIKE 'artifact.comment%'"
    " AND json_extract(result, '$.result.comment.id') = :id"
)
_BY_SESSION = "session_id = :id"
# A check lives in its chat, so it goes and comes back with it. Its links and its
# findings come before it in the list, as they are found by its row.
_CHECK_OF = "setup ->> '$.from_chat' = :id AND setup -> '$.watch' IS NOT NULL"
_CHECKS_OF = f"(SELECT job_id FROM jobs WHERE {_CHECK_OF})"

# In the order a delete goes through them.
TABLES = (
    Table(
        "events",
        json=("payload",),
        plain=("session_id", "type", "event_id", "run_id", "at", "cause"),
        rows_of={
            "chat": "session_id IN (:id, :side_log)",
            "comment": "session_id = :helper",
        },
    ),
    Table(
        "effects",
        json=("action", "probe", "undo", "result", "resolution"),
        plain=(
            "effect_key",
            "session_id",
            "state",
            "begun_at",
            "finished_at",
            "resolved_at",
            "undone_at",
        ),
        rows_of={"chat": _BY_SESSION},
    ),
    # Before the conversations, since a taken-back row is found by them.
    Table(
        "inbox",
        json=("inbound",),
        plain=("channel", "native_id", "routed_session_id"),
        rows_of={"chat": INBOX_OF, "comment": _HELPERS_INBOX},
    ),
    Table(
        "outbox",
        json=("outbound", "receipt", "last_failure"),
        plain=(
            "out_id",
            "session_id",
            "state",
            "enqueued_at",
            "sent_at",
            "reason",
            "approval_id",
        ),
        rows_of={"chat": _BY_SESSION},
    ),
    # A copy of the native ids the outbox's receipts hold.
    Table(
        "sent_native_ids",
        json=(),
        plain=("channel", "native_id", "out_id", "session_id"),
        rows_of={"chat": _BY_SESSION},
    ),
    # A conversation whose current session goes starts a new one. The
    # phone's current session is one of these rows.
    Table(
        "conversations",
        json=(),
        plain=("channel", "conversation", "session_id"),
        rows_of={"chat": _BY_SESSION},
    ),
    Table(
        "act_requests",
        json=("result", "proof"),
        plain=("request_id", "call", "args_hash", "session_id", "saved_at"),
        rows_of={"chat": _BY_SESSION, "comment": _ACTS_ON_COMMENT},
    ),
    Table(
        "operations",
        json=("failure", "result", "params"),
        plain=(
            "operation_id",
            "started_by",
            "state",
            "started_at",
            "ended_at",
            "line",
            "session_id",
        ),
        rows_of={"chat": _BY_SESSION},
    ),
    # The links on the thing. A link to it stays, and leads to a deleted one.
    Table(
        "links",
        json=(),
        plain=(
            "from_kind",
            "from_id",
            "from_part",
            "how",
            "to_kind",
            "to_id",
            "to_part",
            "saved_at",
        ),
        rows_of={
            "chat": "(from_kind = 'chat' AND from_id = :id)"
            f" OR (from_kind = 'job' AND from_id IN {_CHECKS_OF})",
            "job": "from_kind = 'job' AND from_id = :id",
        },
    ),
    # A chat's own changes are its events. One of a folder or a job may say
    # that a run made it, and it stays: it holds no word of the chat.
    Table(
        "changes",
        json=("made_by", "was", "became"),
        plain=("kind", "thing_id", "what", "made_at"),
    ),
    # A job's row outlives its run's chat: without it the ticker would find
    # the due time never run, and run it again.
    Table(
        "occurrences",
        json=("job_json", "mail"),
        plain=(
            "key",
            "job_id",
            "due_at",
            "state",
            "reason",
            "mode",
            "session_id",
            "deliver_to",
            "job_hash",
            "claimed_at",
            "ended_at",
            "check_hash",
            "wake_hash",
        ),
    ),
    Table(
        "findings",
        json=("found",),
        plain=("finding_id", "job_id", "found_at", "due_at", "told_at", "dropped_at"),
        rows_of={"job": "job_id = :id", "chat": f"job_id IN {_CHECKS_OF}"},
    ),
    # A job made in a chat outlives it, unless it is a check. It keeps the chat's
    # id, which then leads to a deleted chat.
    Table(
        "jobs",
        json=("setup", "standing"),
        plain=("job_id", "made_at"),
        rows_of={"job": "job_id = :id", "chat": _CHECK_OF},
    ),
    Table("horizons", json=(), plain=("job_id", "at")),
    Table("mail_marks", json=(), plain=("job_id", "account", "at", "place")),
    Table(
        "folders",
        json=(),
        plain=("folder_id", "name", "created_at"),
        rows_of={"folder": "folder_id = :id"},
    ),
    Table("job_skips", json=(), plain=("job_id", "due_at", "saved_at")),
    Table("put_off", json=(), plain=("entry_id", "since", "until")),
    # An artifact outlives the chat it was made in, and so does a comment. Its
    # own store keeps a deleted one, in these same tables.
    Table(
        "artifacts",
        json=(),
        plain=(
            "artifact_id",
            "type",
            "title",
            "made_at",
            "changed_at",
            "deleted_at",
            "emptied_at",
        ),
    ),
    Table(
        "artifact_layouts",
        json=("settings",),
        plain=(
            "artifact_id",
            "part_id",
            "kind",
            "parent",
            "place",
            "name",
            "went_with",
        ),
    ),
    Table(
        "artifact_contents",
        json=("body",),
        plain=("artifact_id", "part_id", "words"),
    ),
    Table("artifact_looks", json=("look",), plain=("artifact_id",)),
    Table("artifact_look_ups", json=("look_up",), plain=("artifact_id",)),
    Table(
        "artifact_saves",
        json=(),
        plain=("artifact_id", "change_id", "change_hash", "line"),
    ),
    Table(
        "artifact_comments",
        json=("marked",),
        plain=("comment_id", "artifact_id", "part_id", "session_id"),
        rows_of={"comment": "comment_id = :id"},
    ),
    Table(
        "artifact_comment_lines",
        json=("made_by",),
        plain=("comment_id", "at", "state", "text"),
        rows_of={"comment": "comment_id = :id"},
        in_order="number",
    ),
    # Kept with its artifact, whose own store takes the row away.
    Table(
        "artifact_sends",
        json=("file", "settled"),
        plain=(
            "send_id",
            "artifact_id",
            "place",
            "made_at",
            "session_id",
            "tab",
        ),
    ),
    Table(
        "deleted_things",
        json=("kept",),
        plain=("kind", "thing_id", "title", "deleted_at", "emptied_at"),
    ),
    # A kept row is JSON whole, so a blob it names stays until it is emptied.
    Table("deleted_rows", json=("row",), plain=("kind", "thing_id", "from_table")),
    Table(
        "disk_folders",
        json=(),
        plain=("path", "access", "opened_at"),
    ),
    Table("files_kept_here", json=(), plain=("path", "writer")),
    Table("commands_kept_here", json=(), plain=("writer",)),
)
