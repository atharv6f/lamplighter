"""One message as it arrived on a channel, before it is routed to a session."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.blob_store import BlobHandle

# The channel of the rows a parent run puts in its child's inbox: the
# brief, and a stop. The native id of the brief is the event id of the
# parent's saved intent.
SUB_RUN_CHANNEL = "sub_run"
# The channel of a job's brief, put in the inbox by the service's tick. Its
# native id is the occurrence's key, `<job id>@<due time>`.
JOBS_CHANNEL = "jobs"
# The channel of a rehearsal's brief: a job's, put again for a shadow
# session of the candidate in rollout. Its native id is the occurrence's key.
SHADOW_CHANNEL = "shadow"


@dataclass(frozen=True, slots=True)
class RepairOf:
    """Which repair of a job's occurrence a brief starts, and the verdict it answers.

    `attempt` is 1 for the first repair. `verdict_seq` is the seq, in the
    occurrence's session, of the `check_verdict` that failed the attempt
    before it.
    """

    attempt: int
    verdict_seq: int


@dataclass(frozen=True, slots=True)
class Sender:
    """Who sent a message, as the channel names them, and whether it is you."""

    id: str
    verified: bool


@dataclass(frozen=True, slots=True)
class SubRunOrigin:
    """The call of a parent run that a sub-run's child was started by.

    `session_id` and `run_id` are the parent's, `intent_seq` the seq of the
    call's saved intent in the parent's log, `kind` the sub-run's kind,
    and `depth` the child's: 1 for a child of a session that is no child.
    """

    session_id: str
    run_id: str
    intent_seq: int
    kind: str
    depth: int


@dataclass(frozen=True, slots=True)
class Inbound:
    """One message from a channel.

    `channel` and `native_id` together are the key that stops one message
    being saved twice. `command` is set only when `kind` is "command", and
    `approval_id` and `answer` only when it is "approval_answer". Both times
    are in the saved time form. A channel with no clock of its own sets them
    equal. The bytes of each attachment are put in the blob store first.

    `outside` is set when the text is not your own words, such as a
    forwarded message. `reply_to` is the native id, in the same channel, of
    the message this one answers. `private` is set for a line typed into a
    private chat at the terminal. `repair` is set only on a job's brief
    that repairs an attempt whose check failed. `sub_run` is set on the
    rows a parent run puts for its child: the call that started the child.
    A row saved before these existed reads as your own words, answering
    nothing, not private, no repair and no child's.
    """

    channel: str
    native_id: str
    conversation: str
    sender: Sender
    kind: Literal["message", "command", "approval_answer"]
    text: str
    sent_at: str
    received_at: str
    attachments: tuple[BlobHandle, ...] = ()
    command: str | None = None
    approval_id: str | None = None
    answer: Literal["yes", "no"] | None = None
    outside: bool = False
    reply_to: str | None = None
    private: bool = False
    sub_run: SubRunOrigin | None = None
    repair: RepairOf | None = None
    v: int = 1
