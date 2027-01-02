"""One message as it arrived on a channel, before it is routed to a session."""

from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.attached_file import SentFile
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.model import ImagePart
from lamplighter.ports.owner_records import AnswerStyle, ProofKind, Thinking
from lamplighter.ports.sent_link import NewerTurns, SentLink
from lamplighter.ports.workspace import WorkspaceRequest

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
# The channel of the messages to the helper that works on one comment of
# yours. The channel alone tells such a session from a chat.
COMMENT_CHANNEL = "comment"
# The channel of a call the app hands over, such as a copy of a document for
# Google Docs that you pressed for. Its run asks no model.
HANDED_CHANNEL = "handed"


# The most images one message holds, the pages shown of its files among them. At
# their largest these take about half of the usual prompt limit, so the chat
# before them still has its place.
MOST_MESSAGE_IMAGES = 10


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
class PullAsk:
    """The pull request a review session is for, by its repository and number.

    `base_branch` is the branch of the remote the review is made against.
    """

    repo: str
    pull: int
    base_branch: str


@dataclass(frozen=True, slots=True)
class WorkspaceAsk:
    """The copy a coding session works in: its workspace's id and request.

    The id is worked out from what the copy is for, a session or a job, so
    a row put again after a kill asks for the same copy, never a second.
    A review's first row names its pull request in `review` and has no
    request, since its commits are known only once the pull request is
    fetched. The row the harness puts after the fetch has both.
    """

    workspace_id: str
    request: WorkspaceRequest | None
    review: PullAsk | None = None


@dataclass(frozen=True, slots=True)
class SavedProof:
    """What a yes was confirmed with, as it is saved with the answer.

    A `presence` proof names what macOS asked for, in `by`: `touch_id` or
    `mac_password`. A `signature` proof names the enrolled key, the
    signature and the text that was signed, so the check can be made again
    later. A `code` proof is the question's code, typed or pressed; the
    code is worked out from the question, so nothing more is kept. Fields
    that do not belong to its kind are None.
    """

    kind: ProofKind
    by: str | None = None
    key: str | None = None
    signature: str | None = None
    signed_text: str | None = None


@dataclass(frozen=True, slots=True)
class ChangedCall:
    """What you changed in one call before you said yes to it.

    `call_index` is the call's place in its reply. `arguments` are the new
    values of those you changed, by name, and `account` the id of the account
    you moved it to, or None when it stays where it was. `left_out` says that you
    said no to this one, and yes to the others of its question.
    """

    call_index: int
    arguments: JsonObject
    account: str | None = None
    left_out: bool = False


# What a message can be about: a job, a saved fact, or the page whose box it was
# typed in. A skill is picked for a message instead, which loads it.
type AboutKind = Literal["job", "fact", "page"]


@dataclass(frozen=True, slots=True)
class AboutThing:
    """The thing that was open where you typed a message, which it is about.

    `id` is the job's or the fact's id, or the page's name. `words` is what the
    fact said then, and None for a job or a page, which the model looks up.
    `outside` is set for a fact that came after text from outside this Mac: its
    words are read as that text is. `sent_out` is the version of a thing kept on
    this Mac that you said to send to this session's model, and None when none was
    needed.
    """

    kind: AboutKind
    id: str
    words: str | None = None
    outside: bool = False
    sent_out: str | None = None


@dataclass(frozen=True, slots=True)
class AskedAbout:
    """A cell you wrote that a job's run asked you about, and what it had found.

    `found` is the value in words.
    """

    artifact: str
    row: str
    column: str
    found: str


@dataclass(frozen=True, slots=True)
class CameBefore:
    """What a run of a job is told of the job's past, put together by code.

    `told` is what earlier runs did and wrote, which is given to the model as
    text from outside. `said` is what you wrote in the chats of those runs, in
    your own words. `outside` says that a run whose words are in `told` had
    read text from outside. `asks_in` is the session of the run whose question
    to you is still open, which is in `told`. `asked_about` are the cells of yours
    that earlier runs asked about, which no run asks about again. No model is told
    of them.
    """

    told: str = ""
    said: str = ""
    outside: bool = False
    asks_in: str | None = None
    asked_about: tuple[AskedAbout, ...] = ()


@dataclass(frozen=True, slots=True)
class FollowUp:
    """The changes a job's run put aside, which a row of the jobs channel is about.

    `asks` are the seqs, in the row's session, of the results that said so. A
    message starts a run that puts those changes to you. A stop ends such a run
    for these alone, since a newer run of the job asks about the same.
    """

    asks: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class CommentedText:
    """What a helper is shown of an artifact beside the words of your comment.

    `shown` is the artifact's text and the part your comment is on, as they
    read at `version`. `outside` is set when the artifact holds text from
    outside this Mac, so `shown` is read as that text is.
    """

    version: int
    shown: str
    outside: bool


@dataclass(frozen=True, slots=True)
class HandedCall:
    """One call of an app's tool that the app hands over, with no model asked.

    `service` is the app in the code, such as `gmail`, and `tool` the tool's own
    name in it. `account` is the id of the account it must go to, or None to
    have one picked. Whose words the arguments are is said by the row's
    `outside`, which the service sets by the way the call came in.
    """

    service: str
    tool: str
    arguments: JsonObject
    account: str | None = None


@dataclass(frozen=True, slots=True)
class HowToAnswer:
    """How a message is answered, as you had it set when you sent it.

    `thinking` is how much the model thinks, and `answers` how long the answer
    is. `model` is the one you picked for this message alone, and None when its
    chat's model answers.
    """

    thinking: Thinking = "normal"
    answers: AnswerStyle = "normal"
    model: str | None = None


@dataclass(frozen=True, slots=True)
class Inbound:
    """One message from a channel.

    `channel` and `native_id` together are the key that stops one message
    being saved twice. `command` is set only when `kind` is "command", and
    `approval_id` and `answer` only when it is "approval_answer". Both times
    are in the saved time form. A channel with no clock of its own sets them
    equal. `images` come only with a message, at most `MOST_MESSAGE_IMAGES`, and
    the bytes of each are put in the blob store first. So do `files`, at most
    `MOST_MESSAGE_FILES`, whose pages shown as images count among the images.

    `outside` is set when the text is not your own words, such as a
    forwarded message. `reply_to` is the native id, in the same channel, of
    the message this one answers. `kept_here` is set for a line typed into a
    kept chat at the terminal. `sub_run` is set on the rows a parent
    run puts for its child: the call that started the child. `workspace`
    is set on the first row of a coding session, and on the row a review's
    start puts: the copy it works in. `repair` is set only on a job's brief
    that repairs an attempt whose check failed. `proof` is what a yes was
    confirmed with, and `unexpected` marks a no that says the question was
    not expected; both come only with an approval answer. `changes` are what you
    changed in the calls of the question, and come only with a yes. `skill` is the
    skill you picked for a message. `about` is what a message is about, when
    you typed it with a job or a fact open. `on_this_mac` asks for the run a
    message starts to use only the model on this Mac. `replaces` is set on a
    message you changed: the event id of the message it is sent in place of,
    which started a run on the session's live path. `answers` is set on an
    answer you pressed to what a run asked you: the choice's id. Its words
    are the model's, which you chose. Where you could press several, `picked` holds
    those and `text` is what you typed beside them. `links` are the saved
    things you linked in a message, at most `MOST_MESSAGE_LINKS`, and `newer`
    says which chats the session's messages linked before have gone on since.
    `before` is set on a job's brief: what came before this run of the job.
    `follow_up` is set on a row about the changes that a job's run put aside, and
    `commented` on a message to the helper of a comment. `look` is set on the brief
    of a check's look, which is shown to you nowhere. `handed` is the call a row
    on `HANDED_CHANNEL` hands over, and its text names it. `how` says how a message
    you sent in the app is answered. A row saved before these existed reads as
    your own words, answering nothing, not kept here, no child's, no coding
    session's, no images or files, no repair, no proof, no skill, about nothing
    open, not kept on this Mac, replacing nothing, no pressed answer, linking
    nothing, changing nothing, told nothing of a past, about nothing put aside,
    to no comment's helper, no look's, handing nothing over and answered as the
    ones before it.
    """

    channel: str
    native_id: str
    conversation: str
    sender: Sender
    kind: Literal["message", "command", "approval_answer"]
    text: str
    sent_at: str
    received_at: str
    images: tuple[ImagePart, ...] = ()
    files: tuple[SentFile, ...] = ()
    command: str | None = None
    approval_id: str | None = None
    answer: Literal["yes", "no"] | None = None
    outside: bool = False
    reply_to: str | None = None
    kept_here: bool = False
    sub_run: SubRunOrigin | None = None
    workspace: WorkspaceAsk | None = None
    repair: RepairOf | None = None
    proof: SavedProof | None = None
    unexpected: bool = False
    skill: str | None = None
    on_this_mac: bool = False
    about: AboutThing | None = None
    replaces: str | None = None
    answers: str | None = None
    picked: tuple[str, ...] = ()
    links: tuple[SentLink, ...] = ()
    newer: tuple[NewerTurns, ...] = ()
    changes: tuple[ChangedCall, ...] = ()
    before: CameBefore | None = None
    follow_up: FollowUp | None = None
    commented: CommentedText | None = None
    look: bool = False
    handed: HandedCall | None = None
    how: HowToAnswer | None = None
    v: int = 1
