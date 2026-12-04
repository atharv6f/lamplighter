"""One message as it arrived on a channel, before it is routed to a session."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.blob_store import BlobHandle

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
    that repairs an attempt whose check failed. A row saved before these
    existed reads as your own words, answering nothing, not private, and no
    repair.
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
    repair: RepairOf | None = None
    v: int = 1
