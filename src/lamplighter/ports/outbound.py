"""What the harness sends to you, and the receipt a channel gives for it."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.owner_records import Place

# Why a question is answered only by typing its code, not by a press: the
# change cannot be undone, the session has read text from outside, the
# change sets up a job or a skill that outlasts the session, or someone
# other than you sees it.
type CodeReason = Literal[
    "cannot_undo", "outside_text", "standing_change", "others_see"
]


@dataclass(frozen=True, slots=True)
class ApprovalAsk:
    """What a channel needs to show a question as buttons.

    `code_reason` is set for a question that only its code answers, and
    says why. `expires_at` is in the saved time form. `message_sets_aside`
    is False for a sub-run's child's question, which a message to your
    session does not set aside. `only_on_mac` says that its yes is given on
    the Mac and nowhere else, so a channel shows no code for it.
    """

    approval_id: str
    summary: str
    code_reason: CodeReason | None
    expires_at: str
    message_sets_aside: bool = True
    only_on_mac: bool = False

    @property
    def needs_code(self) -> bool:
        """Say whether only the code answers this question."""
        return self.code_reason is not None


@dataclass(frozen=True, slots=True)
class Stamp:
    """When the message that started a run was sent and seen, for a channel to show.

    Both times are in the saved time form. `job_id` is set when a job's
    brief started the run, and `catch_up` when it was seen late.
    """

    sent_at: str
    seen_at: str
    job_id: str | None
    catch_up: bool


@dataclass(frozen=True, slots=True)
class Outbound:
    """One message to you.

    `out_id` is worked out from the session and the seq of the event the
    message came from, so a step that runs again finds the same row. A
    `notice` is a short line from the harness, a `reply` is the model's own
    text, and an `approval_request` is a question about one action, with
    its `approval`. Only a reply has a `stamp`. `maybe_duplicate` is set
    when this copy may not be the first. `place` sends the row to the Mac
    or the phone whatever its session's place; None, as on every row
    saved before it existed, leaves that to the session.
    """

    out_id: str
    session_id: str
    kind: Literal["reply", "notice", "approval_request"]
    text: str
    maybe_duplicate: bool = False
    approval: ApprovalAsk | None = None
    stamp: Stamp | None = None
    place: Place | None = None
    v: int = 1


@dataclass(frozen=True, slots=True)
class DeliveryReceipt:
    """When a channel showed a message, in the saved time form, and where.

    `native_ids` are the channel's ids of every message it showed for the
    row, such as two for a reply sent with its file, and `channel` names the
    channel they belong to. A channel whose messages cannot be answered
    gives neither.
    """

    at: str
    channel: str | None = None
    native_ids: tuple[str, ...] = ()
