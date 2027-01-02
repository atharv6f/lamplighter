"""The owner link's records, calls, capabilities and reasons, from the contract.

Written by `scripts/owner_records.py` from `contract/owner_link/`. Do not
edit it by hand: change the area's file there and run the script again.

A record is frozen and has only plain values. A field the contract marks as
optional defaults to `None`. A field whose name is a Python word, such as
`from`, has `_` added here and keeps its own name on the wire.
`ports/owner_wire.py` turns these records into JSON and back.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from lamplighter.ports.json_value import JsonValue

# The protocol's major version, and the minor version this file holds.
PROTOCOL = 1
MINOR = 0


@dataclass(frozen=True, slots=True)
class Tagged:
    """A union of records, told apart by the value of one field: its tag."""

    tag: str
    cases: Mapping[str, type[object]]


@dataclass(frozen=True, slots=True)
class CallRow:
    """One call of the link: its kind, its capability, and its two records."""

    name: str
    kind: Literal["hello", "read", "act", "watch"]
    capability: str
    params: type[object]
    returns: type[object]
    # For an act: who decides what a yes takes, and what safe mode does.
    confirm: Literal["none", "press", "strong", "service"] | None
    safe_mode: Literal["works", "refused", "kept"] | None
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CapabilityRow:
    """One capability: its calls, and the capabilities it needs listed first."""

    name: str
    calls: tuple[str, ...]
    after: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ReasonRow:
    """One reason a call is refused: its kind, and whether any call may give it."""

    name: str
    kind: FailureKind
    any_call: bool


# Plain values.

# The id of an artifact: a document, slides, a sheet, a page or a whiteboard.
type ArtifactId = str

# The id of a part of an artifact, such as a paragraph or a box on a slide.
type PartId = str

# The id of a comment on an artifact: `c-` and twelve small hex digits. The client makes
# it.
type CommentId = str

# A session's id, as the event log has it.
type SessionId = str

# The id of one thing in a session's timeline. It never changes, so a client can replace
# what it holds under that id.
type ItemId = str

# The id of one message to you in the outbox.
type OutId = str

# The id of one working copy of a repository.
type WorkspaceId = str

# The id of a folder of chats.
type FolderId = str

# A stored config's id: the hash of its text.
type ConfigId = str

# A job's id, which it keeps for good.
type JobId = str

# The key of one occurrence of a job in the run ledger.
type OccurrenceKey = str

# The id of one long piece of work the service does for the app, such as a memory test.
type OperationId = str

# A fact's id. Example: m-0a1b2c3d4e5f.
type MemoryId = str

# The id of one page the service waits for the app to lay out.
type PageLayoutId = str

# A question's id: the `approval_id` the harness saved when it asked.
type QuestionId = str

# A run's id, as `run_started` saved it.
type RunId = str

# The row of one action in the action ledger.
type EffectId = int

# The id of a copy of an artifact that was sent out, or of what a page's button
# proposed.
type SendId = str

# An id the client makes for one act, new for each act and kept for its repeats. A UUID
# is right.
type RequestId = str

# The id of one challenge: the service's request that an act be confirmed.
type ChallengeId = str

# A place in the event log. It only grows.
type Pos = int

# A mark that changes whenever a collection or a record changes. A client compares it
# and never reads meaning into it.
type Rev = str

# Where the next page of a list starts. Only the service reads it.
type Cursor = str

# A hash the service made. A client passes it back unchanged to say what it was shown.
type Hash = str

# A moment, in UTC, written as ISO 8601 with a Z. Example: 2026-12-09T22:15:04Z. The
# client shows it in the owner's zone.
type Time = str

# One day, written 2026-12-09. Each call that takes one says whose day it is.
type Day = str

# Millionths of a dollar. Where a cost has no price, the field is null, never 0.
type Money = int

# A skill's name, which is also its folder's name.
type SkillName = str

# Lists of values. A reader of results keeps a value it does not know.

# What an artifact is, which says how its parts are read.
type ArtifactType = Literal["document", "slides", "sheet", "page", "whiteboard"]
ARTIFACT_TYPE_VALUES: tuple[ArtifactType, ...] = (
    "document",
    "slides",
    "sheet",
    "page",
    "whiteboard",
)

# How much room an artifact's look leaves between things.
type Spacing = Literal["tight", "normal", "airy"]
SPACING_VALUES: tuple[Spacing, ...] = (
    "tight",
    "normal",
    "airy",
)

# A look that every artifact is offered.
type OfferedLook = Literal["plain", "letter", "report"]
OFFERED_LOOK_VALUES: tuple[OfferedLook, ...] = (
    "plain",
    "letter",
    "report",
)

# What a change does to an artifact.
type ArtifactChangeKind = Literal[
    "replace",
    "write",
    "add",
    "remove",
    "move",
    "arrange",
    "add_tab",
    "name_tab",
    "copy_tab",
]
ARTIFACT_CHANGE_KIND_VALUES: tuple[ArtifactChangeKind, ...] = (
    "replace",
    "write",
    "add",
    "remove",
    "move",
    "arrange",
    "add_tab",
    "name_tab",
    "copy_tab",
)

# Where a comment stands after one of its lines.
type CommentState = Literal["waiting", "asks", "done", "kept", "undone"]
COMMENT_STATE_VALUES: tuple[CommentState, ...] = (
    "waiting",
    "asks",
    "done",
    "kept",
    "undone",
)

# Who wrote a line of a comment.
type CommentWriter = Literal["you", "lamplighter"]
COMMENT_WRITER_VALUES: tuple[CommentWriter, ...] = (
    "you",
    "lamplighter",
)

# Who made a version of an artifact.
type VersionMaker = Literal["you", "lamplighter"]
VERSION_MAKER_VALUES: tuple[VersionMaker, ...] = (
    "you",
    "lamplighter",
)

# What a version of an artifact did.
type VersionWork = Literal["made", "changed", "look", "title", "went_back", "undid"]
VERSION_WORK_VALUES: tuple[VersionWork, ...] = (
    "made",
    "changed",
    "look",
    "title",
    "went_back",
    "undid",
)

# One thing done for a comment while it is worked on.
type CommentStep = Literal["wrote_change", "change_did_not_fit"]
COMMENT_STEP_VALUES: tuple[CommentStep, ...] = (
    "wrote_change",
    "change_did_not_fit",
)

# Why something needs the owner.
type AttentionKind = Literal[
    "question",
    "choice",
    "connect",
    "failed_run",
    "unfinished_run",
    "job_over",
    "yours_to_do",
    "unchecked_run",
    "candidate_ready",
    "held_fact",
    "connector_held_back",
    "sign_in_ending",
    "kept_message",
]
ATTENTION_KIND_VALUES: tuple[AttentionKind, ...] = (
    "question",
    "choice",
    "connect",
    "failed_run",
    "unfinished_run",
    "job_over",
    "yours_to_do",
    "unchecked_run",
    "candidate_ready",
    "held_fact",
    "connector_held_back",
    "sign_in_ending",
    "kept_message",
)

# What a notice is about.
type NoticeKind = Literal[
    "safe_mode",
    "program_down",
    "connector",
    "improvement",
    "was_off",
    "phone",
    "key_enrolled",
    "key_removed",
]
NOTICE_KIND_VALUES: tuple[NoticeKind, ...] = (
    "safe_mode",
    "program_down",
    "connector",
    "improvement",
    "was_off",
    "phone",
    "key_enrolled",
    "key_removed",
)

# A chat's or a job's permission mode. A mode only tightens the owner's rules and never
# loosens them. New to build.
type PermissionMode = Literal["read_only", "ask", "auto"]
PERMISSION_MODE_VALUES: tuple[PermissionMode, ...] = (
    "read_only",
    "ask",
    "auto",
)

# How much the model of a chat thinks before it answers. Each word means the same for
# every model, and a model has only some of them.
type Thinking = Literal["quick", "normal", "deep", "max"]
THINKING_VALUES: tuple[Thinking, ...] = (
    "quick",
    "normal",
    "deep",
    "max",
)

# How long the answers in a chat are. It never changes what the owner asks to have
# written, nor how thoroughly the work is done.
type AnswerStyle = Literal["short", "normal", "explain"]
ANSWER_STYLE_VALUES: tuple[AnswerStyle, ...] = (
    "short",
    "normal",
    "explain",
)

# What a message can be about.
type AboutKind = Literal["job", "fact", "page"]
ABOUT_KIND_VALUES: tuple[AboutKind, ...] = (
    "job",
    "fact",
    "page",
)

# What a session is for.
type SessionKind = Literal["chat", "coding", "review", "job", "helper", "service"]
SESSION_KIND_VALUES: tuple[SessionKind, ...] = (
    "chat",
    "coding",
    "review",
    "job",
    "helper",
    "service",
)

# What a session is doing now.
type SessionState = Literal["idle", "waiting", "working", "asking", "kept"]
SESSION_STATE_VALUES: tuple[SessionState, ...] = (
    "idle",
    "waiting",
    "working",
    "asking",
    "kept",
)

# What a message to the owner is.
type ReplyKind = Literal["reply", "notice"]
REPLY_KIND_VALUES: tuple[ReplyKind, ...] = (
    "reply",
    "notice",
)

# Something that happened in a session that is neither a message nor a step.
type MarkerKind = Literal[
    "moved",
    "mode_changed",
    "context_shortened",
    "context_too_large",
    "carried_on",
    "marked_kept_here",
    "read_outside",
    "answer_not_taken",
]
MARKER_KIND_VALUES: tuple[MarkerKind, ...] = (
    "moved",
    "mode_changed",
    "context_shortened",
    "context_too_large",
    "carried_on",
    "marked_kept_here",
    "read_outside",
    "answer_not_taken",
)

# What a file of a message is.
type AttachedFileKind = Literal["pdf", "text", "word", "workbook"]
ATTACHED_FILE_KIND_VALUES: tuple[AttachedFileKind, ...] = (
    "pdf",
    "text",
    "word",
    "workbook",
)

# How a choice ended.
type ChoiceEnding = Literal[
    "answered", "skipped", "typed", "newer", "replaced", "connected"
]
CHOICE_ENDING_VALUES: tuple[ChoiceEnding, ...] = (
    "answered",
    "skipped",
    "typed",
    "newer",
    "replaced",
    "connected",
)

# What a count of the owner's own use counts, which says what its amounts are in.
type UseCount = Literal[
    "money",
    "work_time",
    "messages",
    "job_runs",
    "chats",
    "tool_calls",
    "permission_asks",
    "tokens",
]
USE_COUNT_VALUES: tuple[UseCount, ...] = (
    "money",
    "work_time",
    "messages",
    "job_runs",
    "chats",
    "tool_calls",
    "permission_asks",
    "tokens",
)

# What each row of a count of the owner's own use is of.
type UseBy = Literal[
    "total",
    "tool",
    "model",
    "chat",
    "folder",
    "job",
    "day",
    "weekday",
    "hour",
    "part",
    "run",
    "step",
]
USE_BY_VALUES: tuple[UseBy, ...] = (
    "total",
    "tool",
    "model",
    "chat",
    "folder",
    "job",
    "day",
    "weekday",
    "hour",
    "part",
    "run",
    "step",
)

# Where a working copy stands.
type CopyState = Literal["ready", "discarded", "unfinished"]
COPY_STATE_VALUES: tuple[CopyState, ...] = (
    "ready",
    "discarded",
    "unfinished",
)

# Whether a connector can be used.
type ConnectorState = Literal[
    "ready", "held_back", "not_approved", "sign_in_needed", "down"
]
CONNECTOR_STATE_VALUES: tuple[ConnectorState, ...] = (
    "ready",
    "held_back",
    "not_approved",
    "sign_in_needed",
    "down",
)

# What the owner must give Lamplighter to sign in to an account.
type SignInNeeds = Literal["nothing", "client_id", "client_id_and_secret", "token"]
SIGN_IN_NEEDS_VALUES: tuple[SignInNeeds, ...] = (
    "nothing",
    "client_id",
    "client_id_and_secret",
    "token",
)

# How a tool differs from the copy the owner approved.
type ToolChange = Literal["same", "changed", "new", "gone"]
TOOL_CHANGE_VALUES: tuple[ToolChange, ...] = (
    "same",
    "changed",
    "new",
    "gone",
)

# When Lamplighter uses an account.
type AccountUse = Literal["fits", "named", "private"]
ACCOUNT_USE_VALUES: tuple[AccountUse, ...] = (
    "fits",
    "named",
    "private",
)

# Whether a run may use one tool of an account.
type AccountAnswer = Literal["allow", "ask", "never"]
ACCOUNT_ANSWER_VALUES: tuple[AccountAnswer, ...] = (
    "allow",
    "ask",
    "never",
)

# The picture in an account's round mark.
type AccountSymbol = Literal[
    "letter",
    "briefcase",
    "house",
    "buildings",
    "school",
    "person",
    "people",
    "heart",
    "bank",
    "bag",
    "plane",
    "code",
    "flask",
    "book",
    "palette",
    "music",
    "camera",
    "wrench",
    "leaf",
    "star",
    "flag",
    "shield",
    "bolt",
    "globe",
    "lamp",
]
ACCOUNT_SYMBOL_VALUES: tuple[AccountSymbol, ...] = (
    "letter",
    "briefcase",
    "house",
    "buildings",
    "school",
    "person",
    "people",
    "heart",
    "bank",
    "bag",
    "plane",
    "code",
    "flask",
    "book",
    "palette",
    "music",
    "camera",
    "wrench",
    "leaf",
    "star",
    "flag",
    "shield",
    "bolt",
    "globe",
    "lamp",
)

# The colour of an account's round mark.
type AccountColour = Literal["olive", "plum", "amber", "teal", "blue", "rust"]
ACCOUNT_COLOUR_VALUES: tuple[AccountColour, ...] = (
    "olive",
    "plum",
    "amber",
    "teal",
    "blue",
    "rust",
)

# What kind of thing was deleted. It names the thing together with its id.
type DeletedKind = Literal[
    "artifact", "chat", "comment", "fact", "folder", "job", "skill"
]
DELETED_KIND_VALUES: tuple[DeletedKind, ...] = (
    "artifact",
    "chat",
    "comment",
    "fact",
    "folder",
    "job",
    "skill",
)

# What the file tools may do in a folder of the Mac the owner opened.
type FolderAccess = Literal["read", "change"]
FOLDER_ACCESS_VALUES: tuple[FolderAccess, ...] = (
    "read",
    "change",
)

# What was typed into a document.
type DocumentTypedKind = Literal["write", "tick", "add", "remove"]
DOCUMENT_TYPED_KIND_VALUES: tuple[DocumentTypedKind, ...] = (
    "write",
    "tick",
    "add",
    "remove",
)

# What kind of thing a candidate changes.
type Surface = Literal["skill", "tool_description", "instructions", "settings"]
SURFACE_VALUES: tuple[Surface, ...] = (
    "skill",
    "tool_description",
    "instructions",
    "settings",
)

# Where a candidate stands.
type CandidateStage = Literal[
    "suggested", "gate_passed", "shadow", "share", "promoted", "withdrawn", "reverted"
]
CANDIDATE_STAGE_VALUES: tuple[CandidateStage, ...] = (
    "suggested",
    "gate_passed",
    "shadow",
    "share",
    "promoted",
    "withdrawn",
    "reverted",
)

# How a job's own run said the job went. It is the model's word: `could_not_finish` can
# be taken at that, and `done` never makes a run verified.
type JobEndingKind = Literal["done", "nothing_new", "could_not_finish"]
JOB_ENDING_KIND_VALUES: tuple[JobEndingKind, ...] = (
    "done",
    "nothing_new",
    "could_not_finish",
)

# How one occurrence of a job stands.
type OccurrenceState = Literal[
    "running",
    "waiting",
    "ok",
    "failed",
    "delivery_failed",
    "refused",
    "skipped",
    "expired",
]
OCCURRENCE_STATE_VALUES: tuple[OccurrenceState, ...] = (
    "running",
    "waiting",
    "ok",
    "failed",
    "delivery_failed",
    "refused",
    "skipped",
    "expired",
)

# A day of the week.
type Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_VALUES: tuple[Weekday, ...] = (
    "mon",
    "tue",
    "wed",
    "thu",
    "fri",
    "sat",
    "sun",
)

# When a job tells the owner about a run. New to build.
type Telling = Literal["always", "news_or_problem"]
TELLING_VALUES: tuple[Telling, ...] = (
    "always",
    "news_or_problem",
)

# What starts a job.
type JobStartKind = Literal["times", "every", "once", "email"]
JOB_START_KIND_VALUES: tuple[JobStartKind, ...] = (
    "times",
    "every",
    "once",
    "email",
)

# One part of a job's page.
type JobPart = Literal[
    "headline",
    "needs_you",
    "page",
    "result",
    "done_lately",
    "coming_up",
    "what_it_may_do",
]
JOB_PART_VALUES: tuple[JobPart, ...] = (
    "headline",
    "needs_you",
    "page",
    "result",
    "done_lately",
    "coming_up",
    "what_it_may_do",
)

# What a check looks at.
type WatchKind = Literal["email", "web"]
WATCH_KIND_VALUES: tuple[WatchKind, ...] = (
    "email",
    "web",
)

# The part of a check that words of its sentence show. The owner changes it by saying so
# in the chat.
type WatchField = Literal[
    "looks_at", "looks_when", "tells", "when", "until", "at_night"
]
WATCH_FIELD_VALUES: tuple[WatchField, ...] = (
    "looks_at",
    "looks_when",
    "tells",
    "when",
    "until",
    "at_night",
)

# Where the service reads the owner's public keys from. The anchor is what makes a key
# the owner's: it must be a place that a program running as the owner cannot write
# without the owner. The service says which anchors it takes. Which ones it takes is
# built into the service and is never a setting, because a setting is a file a program
# could change.
type KeyAnchor = Literal["admin_file", "signed_keychain", "store"]
KEY_ANCHOR_VALUES: tuple[KeyAnchor, ...] = (
    "admin_file",
    "signed_keychain",
    "store",
)

# The five states the app can always tell apart. The link reports three; the app works
# out the other two with Mac steps.
type ServiceState = Literal[
    "not_running", "starting", "reading", "serving", "safe_mode"
]
SERVICE_STATE_VALUES: tuple[ServiceState, ...] = (
    "not_running",
    "starting",
    "reading",
    "serving",
    "safe_mode",
)

# What is at the other end of the socket.
type LinkRole = Literal["service", "reader", "trial"]
LINK_ROLE_VALUES: tuple[LinkRole, ...] = (
    "service",
    "reader",
    "trial",
)

# A set of records kept outside the event log. Each has a `Rev` that changes when
# anything in it does.
type CollectionName = Literal[
    "attention",
    "jobs",
    "job_runs",
    "memory",
    "skills",
    "improvement",
    "experiments",
    "connectors",
    "disk_folders",
    "sites",
    "copies",
    "models",
    "downloads",
    "model_tests",
    "settings",
    "secrets",
    "phone",
    "folders",
    "page_layouts",
    "operations",
    "artifacts",
    "comments",
    "deleted",
]
COLLECTION_NAME_VALUES: tuple[CollectionName, ...] = (
    "attention",
    "jobs",
    "job_runs",
    "memory",
    "skills",
    "improvement",
    "experiments",
    "connectors",
    "disk_folders",
    "sites",
    "copies",
    "models",
    "downloads",
    "model_tests",
    "settings",
    "secrets",
    "phone",
    "folders",
    "page_layouts",
    "operations",
    "artifacts",
    "comments",
    "deleted",
)

# Where a piece of work stands.
type OperationState = Literal["running", "done", "failed", "cancelled"]
OPERATION_STATE_VALUES: tuple[OperationState, ...] = (
    "running",
    "done",
    "failed",
    "cancelled",
)

# What a message can link.
type LinkedKind = Literal["chat", "fact", "artifact", "job"]
LINKED_KIND_VALUES: tuple[LinkedKind, ...] = (
    "chat",
    "fact",
    "artifact",
    "job",
)

# Whether a linked thing can still be shown.
type LinkedState = Literal["there", "deleted"]
LINKED_STATE_VALUES: tuple[LinkedState, ...] = (
    "there",
    "deleted",
)

# How an artifact is linked with another thing.
type ArtifactLinkKind = Literal["made_in", "rows_in", "kept_by", "used_in"]
ARTIFACT_LINK_KIND_VALUES: tuple[ArtifactLinkKind, ...] = (
    "made_in",
    "rows_in",
    "kept_by",
    "used_in",
)

# What a fact is about.
type MemoryType = Literal["feedback", "user", "project", "reference"]
MEMORY_TYPE_VALUES: tuple[MemoryType, ...] = (
    "feedback",
    "user",
    "project",
    "reference",
)

# Whether a fact is used.
type MemoryStatus = Literal[
    "active", "quarantined", "forgotten", "rejected", "replaced", "emptied"
]
MEMORY_STATUS_VALUES: tuple[MemoryStatus, ...] = (
    "active",
    "quarantined",
    "forgotten",
    "rejected",
    "replaced",
    "emptied",
)

# Which model does the work. Work kept on this Mac always uses only the model there.
type RouteChoice = Literal["this_mac_only", "this_mac_first", "paid_only"]
ROUTE_CHOICE_VALUES: tuple[RouteChoice, ...] = (
    "this_mac_only",
    "this_mac_first",
    "paid_only",
)

# What a model is used for.
type ModelUse = Literal["main", "backup"]
MODEL_USE_VALUES: tuple[ModelUse, ...] = (
    "main",
    "backup",
)

# What runs a model on this Mac. The owner starts and stops their own apps.
type ModelApp = Literal["ollama", "lm_studio", "llama_cpp", "lamplighter"]
MODEL_APP_VALUES: tuple[ModelApp, ...] = (
    "ollama",
    "lm_studio",
    "llama_cpp",
    "lamplighter",
)

# Whether an app that runs models can be asked now.
type ModelAppState = Literal["ready", "loading", "needs_token", "closed", "unreadable"]
MODEL_APP_STATE_VALUES: tuple[ModelAppState, ...] = (
    "ready",
    "loading",
    "needs_token",
    "closed",
    "unreadable",
)

# Why a link to Hugging Face gave no model.
type LinkProblem = Literal["no_such", "not_chat", "no_gguf"]
LINK_PROBLEM_VALUES: tuple[LinkProblem, ...] = (
    "no_such",
    "not_chat",
    "no_gguf",
)

# Why a model cannot be used.
type UnfitReason = Literal[
    "not_on_this_mac", "no_tools", "small_window", "too_big", "needs_account"
]
UNFIT_REASON_VALUES: tuple[UnfitReason, ...] = (
    "not_on_this_mac",
    "no_tools",
    "small_window",
    "too_big",
    "needs_account",
)

# Where the download of a model stands.
type DownloadState = Literal["downloading", "waiting", "failed"]
DOWNLOAD_STATE_VALUES: tuple[DownloadState, ...] = (
    "downloading",
    "waiting",
    "failed",
)

# Why a download failed.
type DownloadProblem = Literal[
    "no_space", "gone", "needs_account", "damaged", "disk", "fault"
]
DOWNLOAD_PROBLEM_VALUES: tuple[DownloadProblem, ...] = (
    "no_space",
    "gone",
    "needs_account",
    "damaged",
    "disk",
    "fault",
)

# Where the test of a model on this Mac stands.
type LocalTestState = Literal["waiting", "testing", "tested", "failed", "stopped"]
LOCAL_TEST_STATE_VALUES: tuple[LocalTestState, ...] = (
    "waiting",
    "testing",
    "tested",
    "failed",
    "stopped",
)

# What a model did with one question of its test.
type AnsweredAs = Literal["found", "not_known", "made_up"]
ANSWERED_AS_VALUES: tuple[AnsweredAs, ...] = (
    "found",
    "not_known",
    "made_up",
)

# What a model did badly in its test.
type ModelWeakness = Literal["makes_up", "finds_few"]
MODEL_WEAKNESS_VALUES: tuple[ModelWeakness, ...] = (
    "makes_up",
    "finds_few",
)

# What a page does to a row of its sheet.
type PageSaveKind = Literal["add", "write", "remove"]
PAGE_SAVE_KIND_VALUES: tuple[PageSaveKind, ...] = (
    "add",
    "write",
    "remove",
)

# How a page broke while it was used.
type PageBreakKind = Literal["stopped", "refused", "blocked"]
PAGE_BREAK_KIND_VALUES: tuple[PageBreakKind, ...] = (
    "stopped",
    "refused",
    "blocked",
)

# A way something leaves this Mac.
type OutwardKind = Literal[
    "model_call",
    "page_read",
    "web_search",
    "connector_call",
    "phone_message",
    "heartbeat",
    "push",
    "other",
]
OUTWARD_KIND_VALUES: tuple[OutwardKind, ...] = (
    "model_call",
    "page_read",
    "web_search",
    "connector_call",
    "phone_message",
    "heartbeat",
    "push",
    "other",
)

# What the rules decided for a call.
type Decision = Literal["allow", "ask", "deny", "skipped"]
DECISION_VALUES: tuple[Decision, ...] = (
    "allow",
    "ask",
    "deny",
    "skipped",
)

# How a question ended.
type QuestionEnding = Literal[
    "yes", "no", "unexpected", "expired", "set_aside", "run_ended"
]
QUESTION_ENDING_VALUES: tuple[QuestionEnding, ...] = (
    "yes",
    "no",
    "unexpected",
    "expired",
    "set_aside",
    "run_ended",
)

# An answer to a question.
type Answer = Literal["yes", "no", "unexpected"]
ANSWER_VALUES: tuple[Answer, ...] = (
    "yes",
    "no",
    "unexpected",
)

# Why a call goes to the account it goes to.
type AccountWhy = Literal["named", "there", "chat", "people", "main"]
ACCOUNT_WHY_VALUES: tuple[AccountWhy, ...] = (
    "named",
    "there",
    "chat",
    "people",
    "main",
)

# How the owner writes a new value for an argument.
type ArgumentForm = Literal["text", "lines", "number", "yes_no"]
ARGUMENT_FORM_VALUES: tuple[ArgumentForm, ...] = (
    "text",
    "lines",
    "number",
    "yes_no",
)

# What started a run. These are the values `_trigger` in `core/routing.py` saves on
# `run_started`.
type RunTrigger = Literal[
    "message",
    "job",
    "repair",
    "follow_up",
    "sub_run",
    "shadow",
    "comment",
    "handed",
    "found",
]
RUN_TRIGGER_VALUES: tuple[RunTrigger, ...] = (
    "message",
    "job",
    "repair",
    "follow_up",
    "sub_run",
    "shadow",
    "comment",
    "handed",
    "found",
)

# Where a run stands.
type RunState = Literal["working", "asking", "ended"]
RUN_STATE_VALUES: tuple[RunState, ...] = (
    "working",
    "asking",
    "ended",
)

# How a run ended.
type RunReason = Literal["done", "limit", "cancelled", "failed"]
RUN_REASON_VALUES: tuple[RunReason, ...] = (
    "done",
    "limit",
    "cancelled",
    "failed",
)

# What kept a failed run from an answer, when another model or a setting may help.
type RunTrouble = Literal[
    "no_model", "no_key", "out_of_credit", "key_refused", "model_failed"
]
RUN_TROUBLE_VALUES: tuple[RunTrouble, ...] = (
    "no_model",
    "no_key",
    "out_of_credit",
    "key_refused",
    "model_failed",
)

# What a call can pass over, since it is kept on this Mac.
type LeftOutKind = Literal["chat", "fact", "job", "artifact", "file"]
LEFT_OUT_KIND_VALUES: tuple[LeftOutKind, ...] = (
    "chat",
    "fact",
    "job",
    "artifact",
    "file",
)

# A check's answer.
type CheckOutcome = Literal["pass", "fail", "unknown"]
CHECK_OUTCOME_VALUES: tuple[CheckOutcome, ...] = (
    "pass",
    "fail",
    "unknown",
)

# How much a pass is worth.
type CheckStrength = Literal["verifies", "necessary_only"]
CHECK_STRENGTH_VALUES: tuple[CheckStrength, ...] = (
    "verifies",
    "necessary_only",
)

# Whether the check itself has been tested on planted mistakes.
type CheckMeasured = Literal["clean", "missed", "too_strict", "none"]
CHECK_MEASURED_VALUES: tuple[CheckMeasured, ...] = (
    "clean",
    "missed",
    "too_strict",
    "none",
)

# Why a run that passed is worth a second look. Each value is a saved fact about that
# one run, worked out by the harness, never by a model and never from the model's own
# account. A value says nothing is wrong: it says this pass rests on less than most. The
# list is this design's own starting set; `audit.sample` measures each one. New to
# build.
type SecondLookReason = Literal[
    "after_repair",
    "ran_late",
    "moved_up",
    "near_limit",
    "step_refused",
    "flagged_text",
    "first_after_change",
    "unlike_usual",
]
SECOND_LOOK_REASON_VALUES: tuple[SecondLookReason, ...] = (
    "after_repair",
    "ran_late",
    "moved_up",
    "near_limit",
    "step_refused",
    "flagged_text",
    "first_after_change",
    "unlike_usual",
)

# Where one action stands in the action ledger.
type EffectState = Literal[
    "intended", "done", "failed", "unknown", "resolved", "undone"
]
EFFECT_STATE_VALUES: tuple[EffectState, ...] = (
    "intended",
    "done",
    "failed",
    "unknown",
    "resolved",
    "undone",
)

# Where one tool call stands.
type StepState = Literal[
    "asking", "running", "done", "failed", "unknown", "refused", "skipped", "undone"
]
STEP_STATE_VALUES: tuple[StepState, ...] = (
    "asking",
    "running",
    "done",
    "failed",
    "unknown",
    "refused",
    "skipped",
    "undone",
)

# What an undo does with one action.
type UndoHeading = Literal["will_undo", "changed_since", "cannot_undo"]
UNDO_HEADING_VALUES: tuple[UndoHeading, ...] = (
    "will_undo",
    "changed_since",
    "cannot_undo",
)

# Who said yes to a change.
type YesGiven = Literal["not_asked", "press", "touch"]
YES_GIVEN_VALUES: tuple[YesGiven, ...] = (
    "not_asked",
    "press",
    "touch",
)

# How often a reminder comes again.
type ReminderRepeat = Literal["day", "week", "month", "year"]
REMINDER_REPEAT_VALUES: tuple[ReminderRepeat, ...] = (
    "day",
    "week",
    "month",
    "year",
)

# A page of the app that a row, a button or a line of a change opens.
type OwnPage = Literal[
    "needs_you",
    "sent_and_changed",
    "connections",
    "deleted",
    "general",
    "models",
    "permissions",
    "privacy",
    "notifications",
    "usage",
    "phone",
    "chat",
    "job",
    "skill",
    "fact",
    "artifact",
    "folder",
]
OWN_PAGE_VALUES: tuple[OwnPage, ...] = (
    "needs_you",
    "sent_and_changed",
    "connections",
    "deleted",
    "general",
    "models",
    "permissions",
    "privacy",
    "notifications",
    "usage",
    "phone",
    "chat",
    "job",
    "skill",
    "fact",
    "artifact",
    "folder",
)

# What a press on a button under a step does, when it does more than open a page.
type PageAct = Literal["delete", "say"]
PAGE_ACT_VALUES: tuple[PageAct, ...] = (
    "delete",
    "say",
)

# What a search found.
type FoundKind = Literal["chat", "artifact", "fact", "job", "skill"]
FOUND_KIND_VALUES: tuple[FoundKind, ...] = (
    "chat",
    "artifact",
    "fact",
    "job",
    "skill",
)

# Where a copy of an artifact can go, and where a page's button can do something.
type SendPlace = Literal[
    "google_drive", "notion", "gmail", "word", "pages", "calendar", "slack"
]
SEND_PLACE_VALUES: tuple[SendPlace, ...] = (
    "google_drive",
    "notion",
    "gmail",
    "word",
    "pages",
    "calendar",
    "slack",
)

# How far a copy is.
type SendState = Literal[
    "starting", "asking", "sending", "sent", "not_sent", "unknown", "taken_back"
]
SEND_STATE_VALUES: tuple[SendState, ...] = (
    "starting",
    "asking",
    "sending",
    "sent",
    "not_sent",
    "unknown",
    "taken_back",
)

# What was done to a part of the text in another app.
type CameBackSort = Literal["changed", "added", "removed", "moved"]
CAME_BACK_SORT_VALUES: tuple[CameBackSort, ...] = (
    "changed",
    "added",
    "removed",
    "moved",
)

# A kind of work the owner sets to Allow, Ask or Never in Settings.
type PermissionKind = Literal[
    "read_files", "change_files", "read_websites", "save_drafts", "run_commands"
]
PERMISSION_KIND_VALUES: tuple[PermissionKind, ...] = (
    "read_files",
    "change_files",
    "read_websites",
    "save_drafts",
    "run_commands",
)

# When macOS asks the owner to authenticate, by Touch ID or the Mac's password, after a
# yes.
type Authentication = Literal["sensitive", "all", "never"]
AUTHENTICATION_VALUES: tuple[Authentication, ...] = (
    "sensitive",
    "all",
    "never",
)

# What kind of failure a refusal is. These are the code's own kinds.
type FailureKind = Literal[
    "transient",
    "throttled",
    "timeout",
    "unavailable",
    "invalid_input",
    "too_large",
    "denied",
    "needs_user",
    "out_of_credit",
    "conflict",
    "cancelled",
    "fatal",
]
FAILURE_KIND_VALUES: tuple[FailureKind, ...] = (
    "transient",
    "throttled",
    "timeout",
    "unavailable",
    "invalid_input",
    "too_large",
    "denied",
    "needs_user",
    "out_of_credit",
    "conflict",
    "cancelled",
    "fatal",
)

# Whether a failed act changed anything.
type FailureEffect = Literal["none", "unknown", "done"]
FAILURE_EFFECT_VALUES: tuple[FailureEffect, ...] = (
    "none",
    "unknown",
    "done",
)

# Where a session's replies and questions are pushed. The Mac means any client on this
# Mac.
type Place = Literal["mac", "phone"]
PLACE_VALUES: tuple[Place, ...] = (
    "mac",
    "phone",
)

# Who wrote a piece of text. A client shows each one differently and never runs any of
# it.
type TextSource = Literal["you", "model", "harness", "outside"]
TEXT_SOURCE_VALUES: tuple[TextSource, ...] = (
    "you",
    "model",
    "harness",
    "outside",
)

# What kind of change an action makes.
type ActionClass = Literal[
    "read", "reversible_write", "compensable", "irreversible", "external_message"
]
ACTION_CLASS_VALUES: tuple[ActionClass, ...] = (
    "read",
    "reversible_write",
    "compensable",
    "irreversible",
    "external_message",
)

# How much it takes to say yes to something.
type ConfirmLevel = Literal["none", "press", "strong"]
CONFIRM_LEVEL_VALUES: tuple[ConfirmLevel, ...] = (
    "none",
    "press",
    "strong",
)

# Why something needs the stronger confirmation. All but the last are the code's own.
type StrongReason = Literal[
    "cannot_undo", "outside_text", "standing_change", "others_see", "adds_power"
]
STRONG_REASON_VALUES: tuple[StrongReason, ...] = (
    "cannot_undo",
    "outside_text",
    "standing_change",
    "others_see",
    "adds_power",
)

# The forms a proof of presence can take.
type ProofKind = Literal["presence", "signature", "code"]
PROOF_KIND_VALUES: tuple[ProofKind, ...] = (
    "presence",
    "signature",
    "code",
)

# What a file made from an artifact is.
type ArtifactFile = Literal["word", "excel", "csv", "powerpoint", "web_page"]
ARTIFACT_FILE_VALUES: tuple[ArtifactFile, ...] = (
    "word",
    "excel",
    "csv",
    "powerpoint",
    "web_page",
)

# What a row of a sheet came from.
type RowSourceKind = Literal["email", "file", "web", "event", "chat"]
ROW_SOURCE_KIND_VALUES: tuple[RowSourceKind, ...] = (
    "email",
    "file",
    "web",
    "event",
    "chat",
)

# Who wrote a skill. It decides what putting it in use takes.
type SkillAuthor = Literal["you", "lamplighter", "someone_else"]
SKILL_AUTHOR_VALUES: tuple[SkillAuthor, ...] = (
    "you",
    "lamplighter",
    "someone_else",
)

# Where a skill stands.
type SkillState = Literal["in_use", "suggested", "on_trial", "waiting", "left_out"]
SKILL_STATE_VALUES: tuple[SkillState, ...] = (
    "in_use",
    "suggested",
    "on_trial",
    "waiting",
    "left_out",
)

# Why a skill someone else wrote is refused whole.
type UnsafeSkill = Literal["runs_download", "loads_later", "hides_text"]
UNSAFE_SKILL_VALUES: tuple[UnsafeSkill, ...] = (
    "runs_download",
    "loads_later",
    "hides_text",
)

# What a row of the usage page is of.
type UseKind = Literal[
    "chat",
    "job",
    "folder",
    "no_folder",
    "jobs",
    "comments",
    "deleted_chats",
    "deleted_jobs",
    "model",
    "other",
]
USE_KIND_VALUES: tuple[UseKind, ...] = (
    "chat",
    "job",
    "folder",
    "no_folder",
    "jobs",
    "comments",
    "deleted_chats",
    "deleted_jobs",
    "model",
    "other",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLook:
    """An artifact's colors, fonts and spacing. A color is `#` and six small hex
    digits, and a font's name is letters, digits and spaces, so each may be written
    into a page's style. The name is free text and may not."""

    # What the look is called.
    name: str

    # The color behind everything.
    page_color: str

    # The color of the text.
    text_color: str

    # The color of text that matters less.
    quiet_color: str

    # The color that stands out.
    accent_color: str

    # The font of the headings.
    heading_font: str

    # The font of the text.
    text_font: str

    # The size of a heading, in points.
    heading_size: int

    # The size of the text, in points.
    text_size: int

    # The room between things.
    spacing: Spacing

    # How round corners are, in points.
    corners: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Artifact:
    """What an artifact is, without its parts."""

    # Its id.
    id: ArtifactId

    # What it is.
    type: ArtifactType

    # Its title.
    title: str

    # Whether it is kept on this Mac: only a model on this Mac has worked on it, and no
    # other model is given it without the owner's yes.
    kept_here: bool

    # Whether some of its words came from outside this Mac.
    outside: bool

    # Its newest version.
    version: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactTab:
    """A tab of an artifact."""

    # Its id.
    id: PartId

    # What stands on it.
    name: str

    # What it holds.
    type: ArtifactType


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactChangeAsked:
    """One change to an artifact. A part's text is written as its type is written in
    a chat: a row of a sheet is a JSON object of its cells by their columns' names,
    with only the cells that change. A row to add is written over the one with its
    key, unless it has `_new`, which is true."""

    # What it does.
    kind: ArtifactChangeKind

    # The id of the part to change.
    part: str | None = None

    # For `replace`: the words now.
    old: str | None = None

    # For `replace`: the words in their place. Empty takes them out.
    new: str | None = None

    # For `write`, `add` and `add_tab`: the text.
    text: str | None = None

    # For `add`, `move` and `add_tab`: the id of the part to go after, or `first` or
    # `last`. In an artifact with tabs, `first` and `last` are the ends of the tab of
    # `part`.
    after: str | None = None

    # For `add` and `move`: the id of the part to go before.
    before: str | None = None

    # For `arrange`: the settings that change, as the JSON text of an object.
    settings: str | None = None

    # For `add_tab`: what the tab holds.
    type: ArtifactType | None = None

    # For `add_tab`, `name_tab` and `copy_tab`: what stands on the tab. Left out for a
    # new one, it is a name with a number.
    name: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkedWords:
    """The words of a part that a comment is about, with a few on each side to find
    them by. Or one thing in a page, and what it says."""

    # What stands before them.
    before: str

    # The words.
    words: str

    # What stands after them.
    after: str

    # For one thing in a page: where it stands there, as a CSS selector of names and
    # places only, at most 400 characters. Its `words` may then be empty.
    at: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CommentLine:
    """One line of a comment."""

    # Its place, from 1.
    number: int

    # When it was written.
    at: Time

    # Who wrote it.
    by: CommentWriter

    # Where the comment stood after it.
    state: CommentState

    # What it says. Empty for a Keep and an Undo. It may repeat text from outside when
    # the artifact holds some.
    text: MarkedText

    # The version of the artifact it made. Null when it changed nothing.
    landed_in: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Comment:
    """A comment on an artifact, with its answers."""

    # Its id.
    id: CommentId

    # What it is on.
    artifact: ArtifactId

    # The part it is on, which may be gone by now. Null for all of it.
    part: PartId | None = None

    # The tab it is in. Null for an artifact without tabs.
    tab: PartId | None = None

    # A few words that name the part, such as its heading. Null for all of it, and while
    # the service is down.
    label: str | None = None

    # The words it is about. Null for the whole part.
    marked: MarkedWords | None = None

    # The chat it is shown in.
    session: SessionId | None = None

    # Whether you wrote it in the chat, where its answer is read too. False for one
    # written at the part itself.
    written_in_chat: bool

    # Whether what it changed is still in the artifact, so an Undo has something to take
    # back.
    changed: bool

    # The parts that still read as it left them, for the app to mark.
    parts: tuple[PartId, ...]

    # Its lines, oldest first. The newest one's `state` is the comment's.
    lines: tuple[CommentLine, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class CommentWork:
    """What is being done for a comment now."""

    # When this work on it began.
    since: Time

    # What the model thinks, or last thought. Null while nothing is known of it.
    thinking: ThoughtSoFar | None = None

    # What it did so far, oldest first.
    steps: tuple[CommentStep, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderArtifact:
    """An artifact and the chat it was made in."""

    # What it is.
    artifact: Artifact

    # The chat it was made in.
    session: SessionId

    # When its newest version was saved.
    changed_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactVersion:
    """One version of an artifact, without its parts."""

    # Its number, from 1.
    version: int

    # When it was saved.
    at: Time

    # Who made it.
    by: VersionMaker

    # What it did.
    work: VersionWork

    # A few words of what it changed, on one line. Null when there are none to give.
    line: MarkedText | None = None

    # For `went_back`: when the version it put back was saved.
    went_back_to: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactJob:
    """The job an artifact is of."""

    # Which job.
    id: JobId

    # Its name.
    name: str

    # True when it keeps the artifact up to date. Otherwise one of its runs made it.
    keeps: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ListedArtifact:
    """An artifact in the list of everything made."""

    # What it is.
    artifact: Artifact

    # When its newest version was saved.
    changed_at: Time

    # The chat or the job's run it was made in. Null once that is deleted.
    session: SessionId | None = None

    # Its job, while there is one.
    job: ArtifactJob | None = None

    # For a search, the words in their surroundings. Null when they are in the title.
    line: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionEntry:
    """One thing that needs the owner, with the ids to open it."""

    # Stays the same while the thing still needs the owner.
    id: str

    # Why.
    kind: AttentionKind

    # Since when.
    since: Time

    # One line that names it, in the harness's words.
    line: MarkedText

    # What a run that couldn't finish said was missing, or why a run failed: the
    # harness's sentence, or else what its check found. For something the owner has to
    # do, what it is. For a held fact, the fact. For an app a job needs, why, in the
    # model's words.
    said: MarkedText | None = None

    # What goes wrong if the owner doesn't, when a job's run said so.
    otherwise: MarkedText | None = None

    # When it is too late: an open question closes, or a sign-in ends. Null when nothing
    # ends.
    due: Time | None = None

    # Until when the owner put it off. Null once that time has come.
    put_off_until: Time | None = None

    # The session, when it is about one.
    session: SessionId | None = None

    # The run, when it is about one.
    run: RunId | None = None

    # The job, when it is about one: a job's run, a question a job's run asked, or a job
    # that may be over.
    job: JobId | None = None

    # The question, when it is one.
    question: QuestionId | None = None

    # The fact, when it is one.
    memory: MemoryId | None = None

    # The candidate, when it is one.
    candidate: ConfigId | None = None

    # The connector server, when it is about one.
    connector: str | None = None

    # What the owner calls that account where its app isn't shown beside it, as `Gmail:
    # Work`.
    account: str | None = None

    # Each chat and job that waits for it and goes on by itself once the owner has done
    # it, the longest wait first. Null when nothing does.
    holds_up: tuple[HeldUp, ...] | None = None

    # The app, when a chat or a job needs one.
    app: AppNeeded | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class HeldUp:
    """A chat or a job that waits for something the owner has to do once for all of
    them."""

    # The session whose run waits. Null for a job that has not started.
    session: SessionId | None = None

    # The job, when it is a job's.
    job: JobName | None = None

    # Since when it waits: for a job that has not started, when it was due.
    since: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class Notice:
    """A short message the service wrote itself, belonging to no chat. It is saved
    before it is shown."""

    # Its id.
    id: ItemId

    # When it was saved.
    at: Time

    # What it is about.
    notice_kind: NoticeKind

    # The notice.
    text: MarkedText

    # Whether it needs the owner. Only these are copied to a paired phone. A notice
    # never carries a session's words.
    needs_you: bool

    # Its outbox row, for the receipt.
    out_id: OutId | None = None

    # Whether a copy went to the phone.
    to_phone: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class AppNeeded:
    """An app that a chat or a job needs and can't use yet."""

    # The app, by its name in the code.
    service: str

    # What the app is called, as `Google Calendar`.
    title: str

    # For a job: the account that is connected already, by its connector's name, and
    # that the job was not given. Null when none is.
    server: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Session:
    """One session, as a list shows it."""

    # Its id.
    id: SessionId

    # What it is for.
    session_kind: SessionKind

    # The name the owner gave it. Null until they do. New to build: the record has no
    # name for a session today.
    name: str | None = None

    # The start of its first message, for a list to show when it has no name.
    first_words: MarkedText | None = None

    # Where it began.
    began_on: Place

    # Where its replies and questions are pushed now.
    reply_place: Place

    # Whether it is kept on this Mac: a model on this Mac was set to answer it, and the
    # owner hasn't sent it to another one since. Only a model on this Mac answers it
    # then.
    kept_here: bool

    # The name of the model the owner set for this chat, in place of the main one. Null
    # when the main model answers. A session kept on this Mac uses it only when it is on
    # this Mac.
    model: str | None = None

    # How much its model thinks. One that has no such step uses the nearest below.
    thinking: Thinking

    # How long its answers are.
    answers: AnswerStyle

    # Whether it has read outside text. From then on every outward action asks, but for
    # a web page read in Auto.
    read_outside: bool

    # Its permission mode.
    mode: PermissionMode

    # The folder it is filed in.
    folder: FolderId | None = None

    # The job, for a job's session.
    job: JobName | None = None

    # The working copy, for a coding session or a review.
    workspace: WorkspaceId | None = None

    # The session that started it, for a helper.
    parent: SessionId | None = None

    # When it began.
    started_at: Time

    # When its newest event was saved.
    last_at: Time

    # The place in the event log of its newest event. The owner's own acts on it, such
    # as a name, do not move it. Null while its first message waits. `session.delete`
    # takes it as `expect`.
    newest_pos: Pos | None = None

    # What it is doing now.
    state: SessionState

    # Its open run, or else its newest.
    run: RunId | None = None

    # Its open question, when it has one.
    question: QuestionId | None = None

    # Its open choice, whole: what Lamplighter asked the owner, when nothing has
    # answered it yet. Its run has ended, so its state is `idle`.
    choice: ChoiceItem | None = None

    # What Lamplighter offers under the newest reply: to do the same again every week.
    # The owner's next message takes it away, whatever it says. Null almost always.
    offer: RepeatOffer | None = None

    # When its run waits because all work is kept on this Mac: what the run wants that
    # would leave this Mac, and since when. Null otherwise. Its state stays `working`.
    held: HeldWork | None = None

    # When its run waits for the owner to sign in to an account again. Null otherwise.
    # Its state stays `working`.
    sign_in_wait: SignInWait | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SignInWait:
    """A run that waits until the owner has signed in again. It goes on by itself
    after that, and a message sets the wait aside."""

    # The connector servers whose sign-in it needs.
    accounts: tuple[str, ...]

    # Since when.
    since: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class WaitingMessage:
    """A message that is saved and has not started a run: it waits for a worker, or
    safe mode keeps it. It is in the inbox and not yet in the event log, so it has no
    `pos`. When it starts a run, a `message` item with the same id arrives on the
    stream."""

    # Its session, with the state `waiting` or `kept`.
    session: Session

    # The message. Its `run` is null.
    message: MessageItem


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageItem:
    """A message from the owner."""

    # `message`.
    kind: Literal["message"] = "message"

    # Its id.
    id: ItemId

    # When it was saved.
    at: Time

    # The message.
    text: MarkedText

    # Where it was typed.
    sent_from: Place

    # The run it started or joined. Null while it waits.
    run: RunId | None = None

    # True while safe mode holds it.
    kept: bool

    # True when the owner took it back before it ran.
    taken_back: bool

    # The skill it names, which the owner picked or its job works by.
    skill: SkillName | None = None

    # Its images, in order. Left out when it has none.
    images: tuple[MessageImage, ...] | None = None

    # Its files, in order. Left out when it has none.
    files: tuple[MessageFile, ...] | None = None

    # The things it links, in order, as they were when it was sent. Left out when it has
    # none. `link.list` says what each is now.
    links: tuple[MessageLink, ...] | None = None

    # What was open where it was typed, which it is about. Left out when nothing was.
    about: OpenThing | None = None

    # The message it was sent in place of, when the owner changed one. All from that
    # message up to this one is an earlier version of the session: it stays in the
    # record, and the model no longer reads it. A client shows it only when asked. Left
    # out for any other message.
    replaces: ItemId | None = None

    # The choice it answers, when the owner pressed an answer or Skip. The words are
    # then Lamplighter's own, unless `picked` holds those. Left out for a message the
    # owner typed.
    answers: ItemId | None = None

    # The answers the owner marked, where more than one could be. `text` is then what
    # the owner typed beside them, and may be empty.
    picked: tuple[MarkedText, ...] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenThing:
    """A thing open in the app, named by its kind and its id."""

    # What it is.
    about_kind: AboutKind

    # The job's or the fact's id, or the page's name.
    id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class AnswerOnce:
    """How one message is answered, in place of what its chat is set to. Each one
    left out is as the chat has it."""

    # The name in the settings of the model that answers it.
    model: str | None = None

    # How much the model thinks.
    thinking: Thinking | None = None

    # How long the answer is.
    answers: AnswerStyle | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageImage:
    """An image of a message or of a tool's result, as the model is shown it: shrunk
    only when it was too large, and with nothing in the file but the picture."""

    # The image's file. `record.blob` reads it.
    blob: BlobRef

    # `image/png` or `image/jpeg`.
    media_type: str

    # In pixels.
    width: int

    # In pixels.
    height: int


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageFile:
    """A file of a message, such as a PDF. The model is given its text, and pictures
    of pages that hold none."""

    # The file's name, with no folder.
    name: str

    # What it is.
    file_kind: AttachedFileKind

    # The file as it was added. `record.blob` reads it.
    blob: BlobRef

    # How many pages a PDF has.
    pages: int | None = None

    # How many of its pages go to the model as pictures. A model that sees no images
    # can't read those.
    pictures: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ReplyItem:
    """A message to the owner inside a session."""

    # `reply`.
    kind: Literal["reply"] = "reply"

    # Its id.
    id: ItemId

    # Its run.
    run: RunId | None = None

    # When it was saved.
    at: Time

    # The agent's reply, or the harness's notice.
    reply_kind: ReplyKind

    # The text. A reply has the source `model`; a notice has `harness`. It never holds
    # the footer.
    text: MarkedText

    # The harness's lines under a reply, as the terminal and the phone show them: what
    # its check found when that tells the owner something, what the run changed, and how
    # to undo it. Null when there is nothing to say, as under a plain answer. Its source
    # is `harness`. A client that draws these from the run record leaves it out.
    footer: MarkedText | None = None

    # True when the reply was held back and not sent on, because of a rule about its
    # place.
    held: bool

    # Its outbox row, for the receipt.
    out_id: OutId | None = None

    # True when the service cannot rule out that it was shown before a kill.
    maybe_repeat: bool

    # What `text` holds after the words its run's steps have in `said`, for a client
    # that draws those with their steps. Empty when nothing follows them. Null when
    # `text` begins with none of them.
    answer: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CopySavedItem:
    """A coding run saved its working copy."""

    # `copy_saved`.
    kind: Literal["copy_saved"] = "copy_saved"

    # Its id.
    id: ItemId

    # Its run.
    run: RunId

    # When it was saved.
    at: Time

    # The copy.
    workspace: WorkspaceId

    # The commit it made. Null when nothing changed.
    commit: str | None = None

    # Files changed against the base.
    files: int

    # Lines added.
    added: int

    # Lines removed.
    removed: int

    # Why it could not be saved, when it could not.
    problem: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class FactItem:
    """A run put a fact forward for memory."""

    # `fact`.
    kind: Literal["fact"] = "fact"

    # Its id.
    id: ItemId

    # Its run.
    run: RunId

    # When it was saved.
    at: Time

    # The fact.
    memory: MemoryId

    # True when it is held until the owner says it may be used.
    held: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkerItem:
    """A mark in a session's timeline."""

    # `marker`.
    kind: Literal["marker"] = "marker"

    # Its id.
    id: ItemId

    # Its run, when it belongs to one.
    run: RunId | None = None

    # When it was saved.
    at: Time

    # What happened.
    marker: MarkerKind

    # One line that says it, in the harness's words.
    line: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class ChoiceItem:
    """One thing Lamplighter asked the owner because only they can answer or do it: a
    question with ready answers, or an app to connect. Its run ended with it, and the
    answer starts the next."""

    # `choice`.
    kind: Literal["choice"] = "choice"

    # Its id.
    id: ItemId

    # Its session.
    session: SessionId

    # The run that asked.
    run: RunId

    # When it was asked.
    at: Time

    # The question, or why it needs the app, in the model's words.
    question: MarkedText

    # Two or three ready answers, in the model's words. A press sends one's text as a
    # message. Empty when it asks for an app.
    answers: tuple[MarkedText, ...]

    # The app to connect. The work goes on by itself once it is. Null for a question.
    app: AppNeeded | None = None

    # True when more than one answer may be pressed. A press then marks an answer, and
    # one message sends all that are marked.
    several: bool | None = None

    # Its place among the questions asked in a row, from 1. Left out when it is the only
    # one.
    number: int | None = None

    # How many of them there will be, never below `number`. Left out with it.
    of: int | None = None

    # How it ended. Null while it is open.
    ending: ChoiceEnding | None = None

    # When it ended.
    ended_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RepeatOffer:
    """An offer to do again every week what the owner asked for on three days a week
    or more apart. Lamplighter makes it once for the same thing, and nothing happens
    until the owner says yes."""

    # Its id, which the press on it names.
    id: ItemId

    # The day it would be done on, as `Friday`.
    weekday: str

    # On how many of those days they asked.
    times: int

    # What ends it, in a few words that follow `until`, such as `the parcel has
    # arrived`. Null when it goes on until the owner ends it.
    until: MarkedText | None = None

    # The message that says yes to it. Send it with `session.send`, as it is, with the
    # offer's id as `answers`. The job's own question follows, as for any job.
    yes: MarkedText

    # When it was made.
    at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class HandedItem:
    """Something only the owner can finish, such as a payment, with the page to open.
    Lamplighter never opens it by itself, and it is not done until the owner does it."""

    # `handed`.
    kind: Literal["handed"] = "handed"

    # Its id.
    id: ItemId

    # The run that handed it over.
    run: RunId

    # When.
    at: Time

    # What the owner finishes, in the model's words.
    what: MarkedText

    # The whole `https` address the button opens. One the owner typed, or a page or a
    # search gave, or a web search.
    opens: str

    # The words of the web search, when it opens one. Null for a page.
    search: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UseItemRow:
    """One row of a count of the owner's own use."""

    # What it is of, such as a chat's title or a tool as the code names it.
    label: MarkedText

    # How much, in what the count is in.
    amount: int

    # The link to the chat or job it is of. Null when it is of neither.
    opens: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UseItem:
    """A count of the owner's own use that a run made for its answer, for the client
    to draw. The numbers are the service's own, never the model's. A run has one at
    most, its newest."""

    # `use`.
    kind: Literal["use"] = "use"

    # Its id.
    id: ItemId

    # The run that asked for it.
    run: RunId

    # When it was counted.
    at: Time

    # What was counted.
    count: UseCount

    # What each row is of.
    by: UseBy

    # The first day counted. Null when every day until `last` was.
    first: Day | None = None

    # The last day counted.
    last: Day

    # The biggest first, or days in their order.
    rows: tuple[UseItemRow, ...]

    # How many rows there are beside these.
    more: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Copy:
    """One working copy, as the list shows it. It follows the code's `WorkspaceInfo`."""

    # Its id, which is also the name the owner types to discard it.
    id: WorkspaceId

    # The repositories it copies, one or several.
    repos: tuple[str, ...]

    # Where it stands.
    state: CopyState

    # True for a review's copy, false for a coding copy.
    for_review: bool

    # The commit it started from.
    base: str | None = None

    # Its newest commit.
    tip: str | None = None

    # When it was made.
    created_at: Time | None = None

    # Marked for good once a session that read outside text has written in it.
    read_outside: bool

    # Whether it is kept on this Mac: a session on a model on this Mac has written in
    # it, and the owner hasn't sent it to another one.
    kept_here: bool

    # The job it belongs to, when it is a job's.
    job: JobId | None = None

    # The session whose open run works in it.
    held_by: SessionId | None = None

    # Every session that worked in it.
    sessions: tuple[SessionId, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangedFile:
    """One path a copy changed against its base."""

    # The path.
    path: str

    # `added`, `modified`, `deleted` or `type_changed`.
    status: str

    # Lines added. Null for a file that is not text.
    added: int | None = None

    # Lines removed.
    removed: int | None = None

    # Its size.
    bytes: int

    # True when the path can run code where the branch is checked out: a workflow, a
    # hook, a build or test set-up file.
    can_run_code: bool

    # True when the path changes how GitHub shows the change.
    changes_how_shown: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Repo:
    """One repository on GitHub that a chat may work in."""

    # Its name on GitHub, as `owner/name`.
    name: str

    # Its default branch.
    default_branch: str

    # Whether only some people see it on GitHub.
    private: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Connector:
    """One account the owner connected: a Gmail address, a Slack workspace."""

    # Its id, which never changes and is never given again. The first account of an app
    # has the app's own name.
    server: str

    # The app it is an account of, as `connector.list`'s `offered` names it. An account
    # of a server the owner added is an app of its own.
    service: str

    # What the app is called, such as Google Calendar.
    title: str

    # What the owner calls the account, such as Work. Until they have named it, a name
    # to offer them.
    name: str

    # Whose account it is, as the service says: an email address, a workspace or a
    # login. Left out when it isn't known.
    address: str | None = None

    # When it is used.
    use: AccountUse

    # Whether it is the app's main account, used when nothing else decides.
    main: bool

    # The picture the owner picked for it. Left out for the first letter of its name.
    symbol: AccountSymbol | None = None

    # The colour the owner picked for it. Left out for the one that goes by its name.
    colour: AccountColour | None = None

    # Whether it can be used.
    state: ConnectorState

    # Since when it is signed in.
    signed_in_since: Time | None = None

    # When its sign-in ends, when that is known.
    sign_in_ends: Time | None = None

    # When its tools were last approved.
    approved_at: Time | None = None

    # How many tools it has.
    tools: int

    # The hash of its tools as they are now. An approval passes it back.
    tools_hash: Hash


@dataclass(frozen=True, slots=True, kw_only=True)
class SetUpStep:
    """One step of connecting an account, done by the owner."""

    # What the step is, in a few words.
    title: str

    # How it is done, in plain words. Left out when the title says it all.
    say: str | None = None

    # The web page to do it on, filled in where the service allows it.
    page: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OfferedConnector:
    """One app Lamplighter knows how to connect to, whether or not an account of it
    is connected."""

    # The app.
    service: str

    # What the owner calls it, such as Google Calendar.
    title: str

    # The accounts whose key a new account of this app may use, by id. The sign-in must
    # then be the same person's. Empty when no key is asked for.
    keys_of: tuple[str, ...]

    # What the owner gives to sign in to one more account of it with no other account's
    # key.
    needs: SignInNeeds

    # What the owner does, in order. The last is the sign-in. When `needs` is not
    # `nothing`, the one before it is where the owner gives it.
    steps: tuple[SetUpStep, ...]

    # What the owner does to sign in with a key given before: again to an account they
    # had, or with the key of one of `keys_of`.
    again: tuple[SetUpStep, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorTool:
    """One tool of a connector. What kind of action it is comes from Lamplighter's
    own mapping, never from the server's word."""

    # The name the model sees.
    name: str

    # The server's own name for it.
    server_tool: str

    # What kind of change it makes, from Lamplighter's mapping.
    action_class: ActionClass

    # Whether someone else can see what it does.
    seen_by_others: bool

    # Whether the mapping gives a way to put it back.
    can_undo: bool

    # Whether a run may use it, as the owner's answers and rules stand.
    answer: AccountAnswer

    # Whether the owner may allow it without asking. A change others can see, one with
    # no way back and any change in an account an organization runs always ask.
    may_allow: bool

    # How it differs from the approved copy.
    change: ToolChange

    # What having it on allows, in the harness's own words. New to build.
    allows: MarkedText | None = None

    # The server's own words for it. Outside text.
    description: MarkedText

    # The words the owner approved, when they differ.
    approved_description: MarkedText | None = None

    # What else the server changed in it since, such as its inputs, in the form git diff
    # writes. Outside text.
    other_changes: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Site:
    """One web site the browser may read."""

    # The site's host name.
    host: str

    # Whether a sign-in is saved for it.
    signed_in: bool

    # Since when.
    signed_in_since: Time | None = None

    # When the sign-in ends, when that is known.
    sign_in_ends: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolAnswer:
    """The owner's answer for one tool of an account."""

    # Which tool, by the name the model sees.
    tool: str

    # What a run may do.
    answer: AccountAnswer


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedThing:
    """Something the owner deleted that can still come back."""

    # What it is.
    thing_kind: DeletedKind

    # Its id, which is a skill's name.
    id: str

    # What it was called: a chat's name or its first words, a fact's words, an
    # artifact's title, what a comment says first, or a name. Empty for a chat that had
    # neither.
    title: str

    # When it was deleted.
    deleted_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class SavedEvent:
    """One event of the log, exactly as saved, in its newest form. For the Developer
    page only: every other screen reads the projected records, so that a change to a
    payload never breaks them."""

    # Its place in the log.
    pos: Pos

    # Its session.
    session: SessionId

    # Its number within the session.
    seq: int

    # Its type, as the code names it.
    event_type: str

    # The version of its payload.
    v: int

    # When it was saved.
    at: Time

    # Its payload. Secrets were replaced before it was saved.
    payload: JsonValue


@dataclass(frozen=True, slots=True, kw_only=True)
class SentPart:
    """One part of what a model was sent."""

    # `system`, `user`, `assistant` or `tool`.
    role: str

    # The text, with its source. Outside text stays marked.
    text: MarkedText

    # Whether the provider read it from its cache.
    cached: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionRow:
    """One decision of the rules, or one change of a mode, as saved."""

    # When.
    at: Time

    # The session.
    session: SessionId

    # The run.
    run: RunId | None = None

    # The step, to open.
    step: ItemId | None = None

    # The tool, as the code names it.
    tool: str | None = None

    # The kind of action.
    action_class: ActionClass | None = None

    # What was decided.
    decision: Decision | None = None

    # The rule that decided, as the code names it.
    rule: str | None = None

    # Why its yes needed the stronger confirmation, when it did.
    strong: StrongReason | None = None

    # How its question ended, when it asked.
    ending: QuestionEnding | None = None

    # Whether the detector flagged what the call read.
    flagged: bool

    # For a change of mode, the new mode.
    mode_to: PermissionMode | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDay:
    """One model's share of a day."""

    # The model.
    model: str

    # Calls.
    calls: int

    # Time spent waiting for it.
    seconds: float

    # Tokens sent.
    tokens_in: int

    # Of those, read from the provider's cache.
    tokens_cached: int

    # Tokens received.
    tokens_out: int

    # Cost. Null with no price.
    cost: Money | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class StoreSize:
    """The size of one part of the store."""

    # The part.
    name: str

    # Its size.
    bytes: int

    # Its rows, when it has rows.
    rows: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Agent:
    """One program launchd runs for Lamplighter."""

    # Its launchd label.
    label: str

    # `service`, `model`, `detector` or `trace_viewer`.
    what: str

    # Whether it runs now.
    running: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class RunDifference:
    """Where two runs differ."""

    # Whether they ran with different configs.
    config_differs: bool

    # Whether they ran with different code.
    code_differs: bool

    # The parts of the config that differ.
    parts: tuple[ConfigPart, ...]

    # The first model call at which they differ. Null when they do not.
    first_step: int | None = None

    # What differs there, in the harness's words.
    line: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AskedAgain:
    """What the model answered when one saved call was sent again. No tool ran."""

    # What it wrote this time.
    reply: MarkedText

    # The tools it asked for this time. None of them ran.
    calls: tuple[str, ...]

    # Whether it asked for the same calls as the saved reply.
    same: bool

    # What asking cost. Null with no price.
    cost: Money | None = None

    # What it wrote the first time. Null when no reply was saved for the call, as for a
    # call stopped part way.
    first_reply: MarkedText | None = None

    # The tools it asked for the first time. Null when no reply was saved.
    first_calls: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TestRun:
    """What a run of the product's own tests showed."""

    # Tests run.
    ran: int

    # Tests passed.
    passed: int

    # The first test that failed, and the promise it checks.
    first_failure: MarkedText | None = None

    # How long it took.
    seconds: float


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionPoint:
    """One connection point and the part that fills it."""

    # The point, as the code names its port.
    name: str

    # What its callers can rely on, in short.
    line: MarkedText

    # The part that fills it now.
    part: str

    # How many tests the point has.
    tests: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolder:
    """A folder of the Mac, beside the work folder, that the owner opened to the file
    tools."""

    # Its whole path.
    path: str

    # What the file tools may do there.
    access: FolderAccess

    # When it was opened, or its access last changed.
    opened_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolderAsked:
    """The folder of the Mac a question would open."""

    # Its whole path.
    path: str

    # What was asked for.
    access: FolderAccess


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentRun:
    """A piece of a document's text with its marks. A line end in the text is a new
    line in the same part."""

    # The words.
    text: str

    # Whether they are bold.
    bold: bool | None = None

    # Whether they are in italics.
    italic: bool | None = None

    # Whether they are struck through.
    strike: bool | None = None

    # Whether they are code.
    code: bool | None = None

    # The web page or mail address they lead to. Any other address is left out.
    link: str | None = None

    # What they follow in a sheet of another tab: the id of a number above a table, or
    # of a column with a total. The sheet then says what they are.
    number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentTyped:
    """One thing typed into a document."""

    # What it is.
    kind: DocumentTypedKind

    # The id of the part. For `add`, the part to go after, and first without one. Parts
    # added after the same one stand in the order given.
    part: str | None = None

    # For `write` and `add`: all the words there are now.
    runs: tuple[DocumentRun, ...] | None = None

    # For `write` in a table: the cell's row. The names of the columns are row 0.
    row: int | None = None

    # For `write` in a table: the cell's column, from 0.
    column: int | None = None

    # For `add`: the id of the part it is the same kind as. A paragraph without one.
    like: str | None = None

    # For `tick`: whether the box has its tick.
    done: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Folder:
    """A folder of chats."""

    # Its id.
    id: FolderId

    # Its name.
    name: str

    # How many sessions are filed in it.
    sessions: int


@dataclass(frozen=True, slots=True, kw_only=True)
class WhoApproved:
    """What approved a move. It follows the code's `Approval`."""

    # `you`, `rule` for a fixed rule of the rollout, or `wait` for the 48-hour wait.
    by: str

    # The rule's name, when a rule approved it.
    rule: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class GateDecision:
    """One decision of the gate on one set of tasks, from the book of experiments."""

    # The experiment's row.
    experiment: str

    # `dev` or `held_out`.
    set: str

    # `keep`, `reject` or `inconclusive`.
    outcome: str

    # The gate's reason: `better`, `worse`, `no_clear_difference`, `guard_failed`,
    # `budget_reached`, `infra_over_limit` or `task_without_valid_trial`.
    why: str

    # Tasks that got better.
    up: int

    # Tasks that got worse.
    down: int

    # Tasks that stayed the same.
    same: int


@dataclass(frozen=True, slots=True, kw_only=True)
class StageReport:
    """What one stage of a rollout showed. It follows the code's `ReportBody`."""

    # `shadow` or `share`.
    stage: str

    # When it was written.
    at: Time

    # Whether the stage stayed within the rollout's limits.
    within_limits: bool

    # When it did not: `failed`, `denied`, `limit`, `cost`, `worse` or `too_few_runs`.
    why: str | None = None

    # The runs it rests on.
    runs: tuple[RunId, ...]

    # The stage's counts, as the rollout rule names them.
    numbers: JsonValue

    # For a rehearsal stage: actions the candidate wanted and did not get.
    wanted: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Candidate:
    """One suggested change: a stored config that differs from its parent by one
    change. It follows the code's `CandidateBody` and the rows of its rollout."""

    # The candidate's config.
    id: ConfigId

    # The config it changes.
    parent: ConfigId

    # What kind of thing it changes.
    surface: Surface

    # What it changes: a skill's name, a tool's name, a setting's key.
    target: str

    # Where it stands.
    stage: CandidateStage

    # Since when.
    stage_since: Time

    # `you`, `model` or `agent`.
    proposed_by: str

    # The model that wrote it.
    proposer_model: str | None = None

    # What writing it cost. Null with no price.
    proposer_cost: Money | None = None

    # Why it was proposed.
    reason: MarkedText

    # Whether it was made from runs that read outside text. The wait never puts such a
    # one in use.
    read_outside: bool

    # Whether it is to be put in use without a trial.
    not_measured: bool

    # The runs it was made from.
    cases: tuple[RunId, ...]

    # The share of jobs it runs, in the share stage.
    share_permille: int | None = None

    # When the wait will put it in use, when a wait is running.
    promote_after: Time | None = None

    # False for a candidate the wait never acts on: one made from outside text, or one
    # that changes a tool's description.
    can_wait: bool

    # Changes whenever any of this does.
    candidate_rev: Rev


@dataclass(frozen=True, slots=True, kw_only=True)
class Move:
    """One move of a candidate's stage, or of the config in use."""

    # When.
    at: Time

    # The stage moved to.
    stage: CandidateStage

    # The candidate moved.
    candidate: ConfigId | None = None

    # What approved it.
    approved: WhoApproved

    # For a withdrawal, why.
    why: str | None = None

    # For going back, the config gone back to.
    to: ConfigId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LoopLimits:
    """The loop's monthly limits and what is used of each."""

    # The month's limit in dollars. The settings ship with 40.00.
    month_cost: Money

    # Spent this month.
    month_spent: Money

    # Uses of the held-back tasks allowed a month. The settings ship with 4, and it
    # holds for everyone, paid or not.
    held_out_uses: int

    # Used this month.
    held_out_used: int

    # Machine time for trials allowed a month. Null when not limited. New to build.
    machine_hours: int | None = None

    # Used this month.
    machine_hours_used: int | None = None

    # Run trials only while the Mac is on power and idle. New to build.
    only_idle_on_power: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class WaitRule:
    """The rollout's wait, as the code has it in `bench/rollout_rule.toml`."""

    # Whether the wait is on. Today it is always on. A switch, off by default, is new to
    # build.
    on: bool

    # How many promotions in a row, counted since the owner's last override, withdrawal
    # or going back, before the wait may act. The code has 10.
    after_promotions: int

    # How long it waits for a no. The code has 48.
    hours: int

    # The owner's promotions in a row now.
    streak: int


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredConfig:
    """One stored version of how Lamplighter behaves: its settings' behaviour tables,
    the instructions, the skills and the tool descriptions. A stored config is never
    changed and never removed."""

    # Its id.
    id: ConfigId

    # Whether it is the config in use.
    in_use: bool

    # Since when it was last put in use.
    since: Time | None = None

    # What put it in use.
    put_in_use_by: WhoApproved | None = None

    # Whether it came from a candidate.
    candidate: bool

    # Whether it was put in use without a trial.
    not_measured: bool

    # True for a withdrawn or reverted one, which is never put in use again.
    out_of_use: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigPart:
    """One part of a config that differs between two versions."""

    # What kind of thing it is.
    surface: Surface

    # Which: a skill's name, a setting's key.
    target: str

    # Its text in the first version. Null when it is new.
    before: MarkedText | None = None

    # Its text in the second. Null when it is gone.
    after: MarkedText | None = None

    # True when the second version allows something the first did not.
    loosens: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Experiment:
    """One experiment from the book: its plan and its decision."""

    # The experiment's id.
    id: str

    # When it was planned.
    planned_at: Time

    # What it compares.
    what: MarkedText

    # The set of tasks: `dev` or `held_out`.
    set: str

    # The gate's outcome, once decided.
    outcome: str | None = None

    # The gate's reason.
    why: str | None = None

    # Tasks that got better.
    up: int | None = None

    # Tasks that got worse.
    down: int | None = None

    # Tasks that stayed the same.
    same: int | None = None

    # What it cost.
    cost: Money | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangedTask:
    """One task whose result differs between the two sides of an experiment."""

    # The task.
    task: str

    # Its result on the first side.
    before: str

    # Its result on the second.
    after: str


@dataclass(frozen=True, slots=True, kw_only=True)
class JobName:
    """The job a session runs."""

    # The job.
    job: JobId

    # Whether it is kept on this Mac: only a model on this Mac has worked on it, and no
    # other model is given it without the owner's yes.
    kept_here: bool

    # Whether this is a rehearsal, which does nothing in the world.
    rehearsal: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class JobEnding:
    """What a job's own run said of how the job went."""

    # How it went.
    ending: JobEndingKind

    # What it did, or what was missing, in one line of at most 120 characters. The model
    # wrote it, so its source is `model`.
    headline: MarkedText

    # What only the owner can do now, in the model's words, at most 120 characters. Null
    # when the run brought only news.
    user_must: MarkedText | None = None

    # What goes wrong if they don't, in the model's words, at most 120 characters. Null
    # when `user_must` is.
    otherwise: MarkedText | None = None

    # The words that end the job, when the run said that they hold now.
    over: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DueTime:
    """One time a job is due."""

    # The job.
    job: JobName

    # When.
    at: Time

    # True when the owner chose to skip this one.
    skipped: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class JobLimits:
    """A job's own limits on one run. One left out is the owner's own limit for any
    run, when they have set it."""

    # Model calls a run may make.
    steps: int | None = None

    # How long a run may take.
    seconds: int | None = None

    # What a run may spend.
    cost: Money | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunUse:
    """What a run used."""

    # Model calls.
    steps: int

    # Time.
    seconds: int

    # Money.
    cost: Money


@dataclass(frozen=True, slots=True, kw_only=True)
class FirstLook:
    """A cheap look a job takes before it starts a run. When nothing is new, the
    occurrence is skipped with the reason `nothing_new`."""

    # The script it runs, whole.
    script: MarkedText | None = None

    # The addresses it checks for a change.
    addresses: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ToldLine:
    """One thing a job was told."""

    # The words.
    text: MarkedText

    # The chat they came from. Null for words typed in the form.
    chat: SessionId | None = None

    # The place of the message in that chat's log.
    message: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AtTimesStart:
    """A job starts at times of the day."""

    # `times`.
    kind: Literal["times"] = "times"

    # Local times, as 07:30.
    times: tuple[str, ...]

    # The days, all seven for every day.
    days: tuple[Weekday, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class EveryStart:
    """A job starts every so many minutes."""

    # `every`.
    kind: Literal["every"] = "every"

    # How many.
    minutes: int


@dataclass(frozen=True, slots=True, kw_only=True)
class OnceStart:
    """A job starts once."""

    # `once`.
    kind: Literal["once"] = "once"

    # The local time, as 2027-01-04 09:00.
    at: str


@dataclass(frozen=True, slots=True, kw_only=True)
class EmailStart:
    """A job starts when new email comes into one account. The service looks every
    five minutes."""

    # `email`.
    kind: Literal["email"] = "email"

    # The account's id, as gmail2, which is its connector's name.
    account: str

    # The addresses and domains whose email counts, none for anyone's. Whoever sends an
    # email writes its sender, so this is no proof of who sent it.
    senders: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUntil:
    """When a job is over. It has a day, words, or both."""

    # The last local day, as 2027-01-04.
    date: str | None = None

    # Words that say when, which a run of the job reads.
    words: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobSend:
    """One place a job may send to by itself, as the owner agreed to."""

    # The full name of the tool it sends with, which holds the account.
    tool: str

    # The place, as its service names it.
    to: str

    # What the place is called there.
    name: str

    # How many times one run may.
    most: int


@dataclass(frozen=True, slots=True, kw_only=True)
class JobNextStep:
    """One thing that comes next in a job."""

    # What.
    text: MarkedText

    # Its local day, when it has one.
    date: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobStanding:
    """Where a job stands, as one of its runs wrote it."""

    # It in a few words.
    headline: MarkedText

    # A line under it.
    line: MarkedText | None = None

    # What comes next, soonest first.
    next: tuple[JobNextStep, ...]

    # When the run that wrote it was due.
    due_at: Time

    # The session of that run.
    session: SessionId

    # Whether that run was kept on this Mac.
    kept_here: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class JobPartName:
    """What the owner calls a part of a job's page."""

    # The part. Only `done_lately` and `coming_up` can have a name of the owner's.
    part: JobPart

    # Its name, on one line.
    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class JobLayout:
    """Where each part of a job's page stands. Every part is in one place. Nothing
    here changes what the job does."""

    # Over the whole width, from the top down.
    top: tuple[JobPart, ...]

    # The wider column, from the top down.
    left: tuple[JobPart, ...]

    # The narrower column, from the top down.
    right: tuple[JobPart, ...]

    # Taken off the page. `headline` and `needs_you` never are.
    off: tuple[JobPart, ...]

    # The parts the owner renamed.
    names: tuple[JobPartName, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchPiece:
    """A few words of the sentence a check is shown as."""

    # The words.
    text: MarkedText

    # The part of the check they show. Null for the words between.
    field: WatchField | None = None

    # The real address behind the name of a sender or a page.
    address: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchRow:
    """A line under a check's sentence."""

    # What it is about.
    label: WatchPiece

    # What holds for it.
    value: WatchPiece


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchWords:
    """A check in words, as the card that sets it up shows it. The service writes
    them from what its looks will do."""

    # The sentence, in pieces that follow each other with nothing between.
    sentence: tuple[WatchPiece, ...]

    # The lines under it.
    rows: tuple[WatchRow, ...]

    # How often it would have told the owner last month, when the chat looked that up.
    last_month: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchFinding:
    """One thing a check found, once the time to tell it has come. It may not stand
    in the chat yet, while the chat is busy."""

    # Its id.
    id: str

    # It in a few words.
    headline: MarkedText

    # It in a sentence or two.
    words: MarkedText

    # Whether it holds something only the owner can do or answer.
    needs_owner: bool

    # When the time to tell it came.
    due_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class JobWatch:
    """What makes a job a check: it reads and tells the owner in the chat it was set
    up in, and has no page of its own."""

    # What it looks at.
    kind: WatchKind

    # The last few things it found, the newest first.
    found: tuple[WatchFinding, ...]

    # The words that end it, when its newest look said that they hold now. The owner
    # ends it or keeps it going, with `job.end` or `job.keep_on`.
    over: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Job:
    """One job in force, with every default filled in. It follows the code's
    `ScheduledJob`."""

    # Its id. A job's id is never used again.
    id: JobId

    # The hash of this exact job. A change passes it back.
    job_hash: Hash

    # What the owner calls it.
    name: str | None = None

    # Its instructions, as the owner confirmed them.
    brief: MarkedText

    # What it was told, a line for each time. `brief` is all of them, one under the
    # other.
    told: tuple[ToldLine, ...] | None = None

    # What starts it. Any of them does.
    starts: tuple[JobStart, ...] | None = None

    # Times of day, as 07:30, for a job whose one start is at times of the day.
    times: tuple[str, ...] | None = None

    # The days of `times`. Null means every day.
    days: tuple[Weekday, ...] | None = None

    # For a job whose one start is every so many minutes: how many.
    every_minutes: int | None = None

    # For a job whose one start is once: the local time.
    once: str | None = None

    # The zone its times and dates are in.
    zone: str

    # Where its result goes.
    reply_place: Place

    # Whether it is kept on this Mac: only a model on this Mac has worked on it, and no
    # other model is given it without the owner's yes.
    kept_here: bool

    # Whether each run starts as having read outside text, because the job was set up
    # after its chat had.
    read_outside: bool

    # How late an occurrence may still run.
    catch_up_hours: int

    # How long a run waits on a question.
    wait_hours: int

    # Its own limits.
    limits: JobLimits

    # False while it is paused, and once it has ended.
    enabled: bool

    # The local day it goes on again, as 2027-01-04, for a pause with a date.
    paused_until: str | None = None

    # When it is over, when the owner said so.
    until: JobUntil | None = None

    # When the owner ended it. A job also ends once the day of `until` is over.
    ended_at: Time | None = None

    # The model of the settings it runs on. Null for the main one.
    model: str | None = None

    # Where it stands, as its newest run wrote it.
    standing: JobStanding | None = None

    # The id of its check.
    check: str

    # Its first look, when it has one.
    first_look: FirstLook | None = None

    # The connector tools it may use.
    connector_tools: tuple[str, ...]

    # The places it may send to with nobody looking first. Any other change asks.
    sends: tuple[JobSend, ...] | None = None

    # The repository it works on, for a coding job.
    repo: str | None = None

    # The branch it starts from.
    base: str | None = None

    # Its permission mode. New to build.
    mode: PermissionMode

    # When it tells the owner. New to build.
    telling: Telling

    # The skill its runs work by. Without it in use, the job does not run.
    skill: SkillName | None = None

    # The chat that set it up. It may be deleted since. Absent for a job set up on the
    # form.
    from_chat: SessionId | None = None

    # The page or sheet its runs keep up to date, which is its own page. The owner may
    # have deleted it since.
    keeps: ArtifactId | None = None

    # How the owner laid out its page. Null while it is as the app lays it out.
    layout: JobLayout | None = None

    # When it is next due. New email comes at no known time, so a job that only email
    # starts has none, and so has one that is paused or over.
    next_due: Time | None = None

    # What it watches, for a check. Null for every other job.
    watch: JobWatch | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Occurrence:
    """One time a job was due, and how it went. It follows the code's
    `OccurrenceRow`."""

    # Its key.
    key: OccurrenceKey

    # The job.
    job: JobName

    # When it was due.
    due_at: Time

    # How it stands.
    state: OccurrenceState

    # Why it was skipped or refused, or waits for a new sign-in. Known values:
    # `collapsed`, `overlap`, `too_late`, `nothing_new`, `check_missing`,
    # `skill_missing`, `repo_missing`, `model_missing`, `no_config`, `local_model_down`,
    # `connector_missing`, `connector_held_back`, `sign_in_needed`, `called_off` for one
    # the owner paused, ended or removed while it waited, and `you` for one the owner
    # skipped. One that waits for a sign-in has `sign_in_needed:` and the account's
    # name.
    reason: str | None = None

    # True when it ran as a catch-up after its time.
    late: bool

    # Its session, when it ran.
    session: SessionId | None = None

    # The last run its job started, when it ran. A run your reply started in its session
    # is not one.
    run: RunId | None = None

    # How many runs it took: 1, or more after repairs.
    tries: int

    # When the service took it up.
    claimed_at: Time

    # When it ended.
    ended_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ResumeFacts:
    """What turning a paused job back on would do, so that the owner's yes is a yes
    to all of it. The challenge of `job.resume` says the same in words. New to build."""

    # When it was paused or ended. Null for a job that ended on its last day.
    paused_since: Time | None = None

    # The missed time that would run straight away, because it is still inside the job's
    # catch-up time. Null when nothing would.
    runs_at_once: Time | None = None

    # What changed around the job since it last ran, each in the harness's words: its
    # check, a connector's tools, the version in use, the rules. Empty when nothing did.
    # The last run is the measure, not the pause, because each run saves the hashes it
    # ran under.
    changed: tuple[MarkedText, ...]

    # True when the job has no run yet, so there is nothing to compare with.
    never_ran: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class JobLastChange:
    """The last change of how a job is set up. A pause and an end are none: they have
    their own ways back."""

    # When it was made.
    at: Time

    # What it changed, by the job's own names for it: `starts`, `told`, `name`, `model`,
    # `skill`, `connector_tools`, `sends`, `check` and so on.
    changed: tuple[str, ...]

    # The run of the chat that asked for it, when one did.
    run: RunId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobForm:
    """What the owner fills in for a new job or a change to one. The fields are the
    brief's."""

    # The job to change. Left out for a new job.
    id: JobId | None = None

    # What the owner calls it. A new job needs one, and its id is made from it. Left
    # out, a change keeps the job's.
    name: str | None = None

    # What to do.
    brief: str

    # Times of day.
    times: tuple[str, ...] | None = None

    # Days of the week.
    days: tuple[Weekday, ...] | None = None

    # Or: every this many minutes.
    every_minutes: int | None = None

    # Or: once, at this local time.
    once: str | None = None

    # Where the result goes.
    reply_place: Place

    # How late an occurrence may still run.
    catch_up_hours: int | None = None

    # How long a run waits on a question.
    wait_hours: int | None = None

    # Its own limits.
    limits: JobLimits | None = None

    # Its permission mode.
    mode: PermissionMode

    # When it tells the owner.
    telling: Telling | None = None

    # The skill its runs work by. An empty text for none. Left out, a change keeps the
    # job's.
    skill: str | None = None

    # When it is over. One with no day and no words for never. Left out, a change keeps
    # the job's.
    until: JobUntil | None = None

    # The model of the settings it runs on. An empty text for the main one. Left out, a
    # change keeps the job's.
    model: str | None = None

    # The connector tools it may use.
    connector_tools: tuple[str, ...] | None = None

    # The repository, for a coding job.
    repo: str | None = None

    # The branch it starts from.
    base: str | None = None

    # Addresses to check for a change before a run.
    first_look_addresses: tuple[str, ...] | None = None

    # True drafts a check for its runs. False leaves the job with none of its own. Left
    # out, a change that leaves the job's words alone keeps its check, and any other job
    # has none.
    draft_check: bool | None = None

    # The owner's yes to send what the job has read and written so far to a model that
    # isn't on this Mac. Left out, a change that needs it is refused as `goes_out`.
    send_out: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PlantedCase:
    """One planted answer a check was tried on."""

    # What was planted.
    name: str

    # True for a planted wrong answer, false for a right one.
    wrong: bool

    # For a wrong answer: whether the check failed it. For a right one: whether the
    # check passed it.
    caught: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDraft:
    """A job that is drafted and not in force. The service keeps it, so the owner can
    leave and come back."""

    # The draft's id.
    draft: str

    # The hash of this exact draft. The save passes it back.
    draft_hash: Hash

    # The job as it would be.
    job: Job

    # For a change, the hash of the job in force that it replaces.
    replaces: Hash | None = None

    # For a change, the names of the fields that differ.
    changed: tuple[str, ...]

    # For a change, the job as it is now. Null for a new job.
    before: Job | None = None

    # For a question of a chat, the title of the page or sheet the job would keep up to
    # date from then on. Null when that stays as it is, and for a draft made on the
    # form.
    page: str | None = None

    # The drafted check, whole. Null until it is drafted, and for a change that keeps
    # the job's check.
    check_text: MarkedText | None = None

    # The drafted first-look script, whole.
    first_look_script: MarkedText | None = None

    # The planted cases the check was tried on.
    planted: tuple[PlantedCase, ...]

    # What the check counts as after the try.
    strength: CheckStrength | None = None

    # The chat it was proposed in, when it came from one.
    from_chat: SessionId | None = None

    # True when saving it sends words that are kept on this Mac to another model.
    sends_out: bool | None = None

    # What saving it will take: the stronger confirmation when it lets the job do more
    # by itself, such as send to one more place, else a press.
    level: ConfirmLevel

    # When it was drafted.
    made_at: Time

    # The check in words, for a job that is one.
    watch: WatchWords | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Check:
    """A check: a script that looks at a run and says pass, fail or unknown."""

    # Its id.
    id: str

    # The hash of its text.
    check_hash: Hash

    # The check, whole.
    text: MarkedText

    # What a pass is worth. `verifies` only when it caught every planted wrong answer
    # and passed every right one.
    strength: CheckStrength

    # Whether it has been tried.
    measured: CheckMeasured

    # The planted cases of its last try.
    planted: tuple[PlantedCase, ...]

    # The jobs that use it.
    jobs: tuple[JobId, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditRun:
    """One run of the week's sample, as the audit shows it."""

    # The run, with its verdict and evidence.
    run: Run

    # What started it.
    first_message: MarkedText | None = None

    # The reply as delivered.
    reply: MarkedText

    # The owner's label, once given: `right` or `wrong`.
    label: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditRate:
    """How often one check's passes were right, from the owner's labels of the week's
    sample. A label given outside the sample is never counted here: the sample is
    what makes the rate fair."""

    # The check.
    check: str

    # Passes labelled.
    labelled: int

    # Of those, how many the owner called wrong.
    wrong: int

    # The low end of the range the true rate of wrong passes lies in, in parts per
    # million.
    low_ppm: int

    # The high end.
    high_ppm: int


@dataclass(frozen=True, slots=True, kw_only=True)
class SecondLookRate:
    """How often passes that carried one second-look reason were wrong, from the
    owner's labels of the week's sample. It is how a reason earns its place: one
    whose passes are wrong no more often than unmarked ones is noise and is taken
    out. New to build."""

    # The reason. Null for the row of passes that carried no mark.
    reason: SecondLookReason | None = None

    # Sampled passes labelled.
    labelled: int

    # Of those, how many the owner called wrong.
    wrong: int

    # The low end of the range the true rate lies in, in parts per million.
    low_ppm: int

    # The high end.
    high_ppm: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Rehearsal:
    """What a rehearsal of a job showed. Nothing in it happened in the world."""

    # The rehearsal's own session, to read step by step.
    session: SessionId

    # The rehearsal run.
    run: Run

    # What the model replied, which a real run would send you. Null when the run ended
    # with no reply of its own: the run's `detail` then says why.
    reply: MarkedText | None = None

    # Changes, and calls that would have asked first, each refused.
    refused: int

    # True when it needed the web or an account while all work is kept on this Mac.
    saw_nothing: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Secret:
    """One secret the product uses, by name. Never its value."""

    # Its name in the Keychain, such as `telegram`. The key of a model provider is under
    # its name, such as `anthropic`. Under `chatgpt` is the sign-in to a ChatGPT plan,
    # which is no key.
    name: str

    # Whether the Keychain has it.
    set: bool

    # What the last check found. Null when it has not been checked.
    works: bool | None = None

    # When it was last checked.
    checked_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanResult:
    """What a scan of saved data for a secret's forms found."""

    # The stores it looked in.
    looked_in: tuple[str, ...]

    # Places a form of a secret was found.
    hits: int

    # Where, without the secret.
    lines: tuple[MarkedText, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class SigningKey:
    """One enrolled key. Only its public half ever leaves the chip that made it."""

    # Its id: the SHA-256 of the public key, in hex. The owner can compare it with what
    # the app shows.
    id: str

    # The public key, in base64.
    public_key: str

    # `p256_sha256`: the one kind of key the Secure Enclave makes.
    algorithm: str

    # Where the service read it from.
    anchor: KeyAnchor

    # When it proved it could sign and was taken into use.
    enrolled_at: Time

    # When it last signed a confirmation.
    last_used_at: Time | None = None

    # How many confirmations it has signed.
    uses: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Enrolment:
    """The service's test for a key that asks to be enrolled: a text made for this
    one try, which the key must sign."""

    # Its id.
    id: ChallengeId

    # The id of the key it is for.
    key: str

    # The exact text to sign. It names the key, this try and the time it ends.
    sign: str

    # After this the try is gone.
    expires_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class ClientInfo:
    """Who is at the client's end. It is for the log and the Developer page. It gives
    no rights: every client on the Mac is the owner."""

    # `app`, `terminal` or `test`.
    name: str

    # The client's own version.
    version: str


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkLimits:
    """The sizes a client must keep to on this connection."""

    # The longest line either side may send. The service never sends a longer one: it
    # gives a shorter page or cuts a text. Today's first-frame wire has 65,536; this
    # framing is new and can allow more.
    frame_bytes: int

    # The most records one list call gives.
    page: int

    # The longest text sent inside a record. A longer one is cut and carries a
    # `BlobRef`.
    text_chars: int


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnerFacts:
    """What the service knows of the owner."""

    # The owner's time zone, as an IANA name. Null until it is set; times are then shown
    # in UTC.
    zone: str | None = None

    # Whether a phone is paired.
    phone_paired: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Status:
    """Everything the status says, gathered at one moment. It follows the code's
    `StatusFacts`."""

    # Over the link: `reading`, `serving` or `safe_mode`, and `not_running` from the
    # reader.
    state: ServiceState

    # When this was gathered.
    now: Time

    # When this service process started.
    up_since: Time

    # Present only in safe mode.
    safe_mode: SafeModeFacts | None = None

    # The sessions being worked on now.
    working: tuple[Working, ...]

    # The questions waiting for the owner.
    asking: tuple[Asking, ...]

    # The day's spend and runs, against the day's limits when any are set.
    today: DayUse

    # How the phone's channel stands.
    phone: PhoneFacts

    # The outside heartbeat.
    heartbeat: HeartbeatFacts

    # Each program the service watches.
    programs: tuple[Program, ...]

    # The next few occurrences of jobs.
    next_jobs: tuple[NextJob, ...]

    # Working copies no open run works in. Null when they have not been counted since
    # the start.
    unused_copies: int | None = None

    # Messages to the owner that no client has shown yet.
    results_waiting: int

    # Whether "Work offline" is on. New to build.
    keep_here: bool

    # Since when the owner has all work but the chats paused. Null while it is not.
    paused_since: Time | None = None

    # Where the service writes its log, with `~` for your home folder. Null from a
    # service older than this field.
    log: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SafeModeFacts:
    """Safe mode: the service is up, takes messages and runs nothing."""

    # When it went into safe mode.
    since: Time

    # Messages taken and kept for later.
    kept_messages: int


@dataclass(frozen=True, slots=True, kw_only=True)
class Working:
    """One session a worker carries on."""

    # The session.
    session: SessionId

    # The step its run is on.
    step: int

    # When the run began.
    since: Time

    # The job, when a job started it.
    job: JobName | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Asking:
    """One question waiting for the owner."""

    # The question.
    question: QuestionId

    # Its session.
    session: SessionId

    # The tool whose call asks.
    tool: str

    # When it closes. No answer means no.
    closes_at: Time

    # The job, when a job's run asks.
    job: JobName | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneFacts:
    """How the phone's channel stands."""

    # Whether Telegram is set up.
    set_up: bool

    # Why the channel stopped, when it did.
    stopped: MarkedText | None = None

    # Since when another program has been taking the bot's messages, when one is.
    taken_since: Time | None = None

    # Messages from accounts that are not the owner's, which were dropped.
    from_others: int


@dataclass(frozen=True, slots=True, kw_only=True)
class HeartbeatFacts:
    """The outside heartbeat: a ping to a service the owner chose, which tells them
    when the Mac goes quiet."""

    # Whether it is set up.
    set_up: bool

    # The last ping that got through.
    last_ping: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Program:
    """A program the service watches."""

    # Its name.
    name: str

    # Since when it has not answered. Null while it answers.
    down_since: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class NextJob:
    """A job's next occurrence."""

    # The job.
    job: JobName

    # When it is due.
    at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionChange:
    """A session began, or its summary changed: its name, folder, mode, reply place,
    privacy or state."""

    # `session`.
    kind: Literal["session"] = "session"

    # The session as it now is.
    session: Session


@dataclass(frozen=True, slots=True, kw_only=True)
class RunChange:
    """A run began, moved on or ended."""

    # `run`.
    kind: Literal["run"] = "run"

    # The run as it now is.
    run: Run


@dataclass(frozen=True, slots=True, kw_only=True)
class ItemChange:
    """One thing in a session's timeline is new or has changed."""

    # `item`.
    kind: Literal["item"] = "item"

    # The session it is in.
    session: SessionId

    # The item as it now is.
    item: Item


@dataclass(frozen=True, slots=True, kw_only=True)
class NoticeChange:
    """The service saved a notice."""

    # `notice`.
    kind: Literal["notice"] = "notice"

    # The notice.
    notice: Notice


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDeleted:
    """A session was deleted. A client drops everything it holds of it."""

    # `session_deleted`.
    kind: Literal["session_deleted"] = "session_deleted"

    # The session that is gone.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusSignal:
    """The status changed."""

    # `status`.
    kind: Literal["status"] = "status"

    # The status now.
    status: Status


@dataclass(frozen=True, slots=True, kw_only=True)
class CollectionSignal:
    """Something in a collection changed. The client reads again what it shows of it."""

    # `collection`.
    kind: Literal["collection"] = "collection"

    # The collection.
    name: CollectionName

    # Its new mark.
    rev: Rev


@dataclass(frozen=True, slots=True, kw_only=True)
class QueueSignal:
    """A session's place in the line for a worker changed."""

    # `queue`.
    kind: Literal["queue"] = "queue"

    # The session waiting.
    session: SessionId

    # How many sessions are ahead of it. 0 means a worker has it.
    ahead: int


@dataclass(frozen=True, slots=True, kw_only=True)
class WaitingSignal:
    """The set of messages that are saved and have not started a run changed. It
    carries the whole set, so a client replaces what it holds."""

    # `waiting`.
    kind: Literal["waiting"] = "waiting"

    # Every waiting message now.
    messages: tuple[WaitingMessage, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class WritingSignal:
    """The model is writing a reply in a session's run, as it writes it. Nothing of
    it is saved: once the run's steps or its reply item are saved, they take its
    place. A client that does not know it shows the reply when it is saved."""

    # `writing`.
    kind: Literal["writing"] = "writing"

    # The session.
    session: SessionId

    # The run.
    run: RunId

    # The model call, counted as a step item's `step` is. A client shows the text only
    # while the run has no step item of this call or a later one, and no reply item.
    step: int

    # All the model has written in this call so far, cut like any long text. Empty while
    # it has written nothing, as while it thinks. Each signal carries the whole text, so
    # a client replaces what it holds.
    text: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class ThoughtSoFar:
    """What a model thinks in one call, as it thinks it. Some models give all of it,
    some a summary or short titles."""

    # What it has thought so far. Of a long one only the end, which `cut` then says.
    text: MarkedText

    # When the call began.
    since: Time

    # When it stopped thinking and went on to write or to use a tool. Null while it
    # thinks.
    until: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ThinkingSignal:
    """The model is thinking in a session's run. None is sent for a call whose
    provider gives nothing of it. The step's own record holds all of it once the call
    is over. A client that does not know it shows that alone."""

    # `thinking`.
    kind: Literal["thinking"] = "thinking"

    # The session.
    session: SessionId

    # The run.
    run: RunId

    # The model call, counted as in `writing`, and shown only as long as its text is.
    step: int

    # All there is of it now, so a client replaces what it holds.
    thinking: ThoughtSoFar


@dataclass(frozen=True, slots=True, kw_only=True)
class CommentWorkSignal:
    """What works on a comment moved on. Nothing of it is saved: the comment's answer
    takes its place. A client that does not know it only shows that the comment has
    no answer yet."""

    # `comment_work`.
    kind: Literal["comment_work"] = "comment_work"

    # The comment.
    comment: CommentId

    # All there is of it now. Null once nothing works on the comment, as when it is done
    # or has to wait.
    work: CommentWork | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationSignal:
    """A long piece of work moved on or ended."""

    # `operation`.
    kind: Literal["operation"] = "operation"

    # The operation as it now is.
    operation: Operation


@dataclass(frozen=True, slots=True, kw_only=True)
class DroppedSignal:
    """The client read too slowly and some signals were dropped. Saved changes are
    never dropped. The client calls `status.get` and compares every mark."""

    # `dropped`.
    kind: Literal["dropped"] = "dropped"


@dataclass(frozen=True, slots=True, kw_only=True)
class Operation:
    """One long piece of work. The call that starts one answers at once with this
    record; the work goes on in the service and survives the app closing. Its row is
    saved, so its result can be read later. A kill of the service ends the work:
    after the restart the row says `failed`, with the failure kind `cancelled`. An
    ended row is kept for at least 24 hours."""

    # Its id.
    id: OperationId

    # The call that started it. Example: `memory.test`.
    started_by: str

    # Where it stands.
    state: OperationState

    # When it began.
    started_at: Time

    # When it ended.
    ended_at: Time | None = None

    # How many parts are done, when it counts parts.
    done: int | None = None

    # How many parts there are.
    of: int | None = None

    # What it is doing now.
    line: MarkedText | None = None

    # Why it failed, when it did.
    failure: ErrorData | None = None

    # The result, once done. Its shape is the record the starting call names.
    result: JsonValue | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageLink:
    """A thing a message links, as it was when the message was sent."""

    # What it is.
    thing_kind: LinkedKind

    # Its id.
    id: str

    # A chat's name then, or the start of its first message, or the start of the fact,
    # or an artifact's title or a job's name then.
    title: str


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkChoice:
    """A thing the owner can link."""

    # What it is.
    thing_kind: LinkedKind

    # Its id.
    id: str

    # Its link, which the message names it by.
    link: str

    # Its name, or the start of what it says.
    title: str

    # When it last changed, or when a job was set up.
    at: Time

    # Whether it is kept on this Mac. Linked in a session whose model isn't on this Mac,
    # it needs `send_out`.
    kept_here: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkInUse:
    """A thing linked to a session, as it is now."""

    # What it is.
    thing_kind: LinkedKind

    # Its id.
    id: str

    # Whether it can be shown.
    state: LinkedState

    # Its name now. Left out unless its state is `there`.
    title: str | None = None

    # When it was linked last.
    at: Time

    # For a chat the session uses: how many turns it has that the session's model has
    # not been told of. 0 otherwise.
    newer_turns: int

    # Whether it is kept on this Mac. Linked again in a session whose model isn't on
    # this Mac, it needs `send_out`. False for a deleted one.
    kept_here: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLink:
    """One thing an artifact is linked with, as it is now."""

    # How.
    how: ArtifactLinkKind

    # What it is.
    thing_kind: LinkedKind

    # Its id.
    id: str

    # Its name now.
    title: str

    # What an artifact is. Null for anything else.
    artifact_type: ArtifactType | None = None

    # How many rows a sheet has. Null for anything else.
    rows: int | None = None

    # When a chat was made or last linked it, when a job began to keep it, or when an
    # artifact last changed.
    at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class Fact:
    """One fact kept across sessions. It follows the code's `MemoryItem`."""

    # Its id.
    id: MemoryId

    # What it is about.
    memory_type: MemoryType

    # Whether it is used.
    status: MemoryStatus

    # The fact.
    text: MarkedText

    # `you` when the owner said it, `agent` when the agent put it forward.
    said_by: str

    # Whether outside text came before it. Such a fact stays marked for good: it is
    # never given to a chat at its start, and reading it marks that chat.
    read_outside: bool

    # Whether only models on this Mac use it.
    kept_here: bool

    # The chat it came from.
    session: SessionId | None = None

    # The words it came from.
    quote: MarkedText | None = None

    # The fact it replaced.
    replaces: MemoryId | None = None

    # The fact that replaced it.
    replaced_by: MemoryId | None = None

    # When it was made.
    created_at: Time

    # When the owner last confirmed it.
    confirmed_at: Time

    # For a held fact, when it will be discarded if left.
    discard_at: Time | None = None

    # Why it is held, forgotten or replaced.
    reason: MarkedText | None = None

    # Changes whenever the fact does. A change to it passes this back.
    fact_rev: Rev


@dataclass(frozen=True, slots=True, kw_only=True)
class FactUse:
    """One run that had a fact."""

    # The session.
    session: SessionId

    # The run.
    run: RunId

    # When.
    at: Time

    # True when the run looked it up. False when it was given at the start.
    looked_up: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class FactLookUp:
    """A fact in use, and where a run looked it up last."""

    # The fact.
    fact: Fact

    # The chat or the job's run that looked it up.
    session: SessionId

    # When.
    at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryTestResult:
    """What a memory test showed. The counts are kept only when the questions come
    from the owner's own facts."""

    # Questions asked.
    questions: int

    # Answered right with memory.
    right_with: int

    # Answered right without it.
    right_without: int

    # Whether the questions came from the owner's own facts.
    from_own_facts: bool

    # The model that answered.
    model: str

    # When it ran.
    ran_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class Model:
    """One model in the settings."""

    # Its name in the settings.
    name: str

    # The model's own name in plain words, such as Qwen4 35B, if the settings file gives
    # one.
    label: str | None = None

    # The name the owner gave it with `model.rename`, to show in its place, if any.
    shown_as: str | None = None

    # Whether it runs on this Mac.
    on_this_mac: bool

    # Whether its calls have a price.
    priced: bool

    # For a model on this Mac, false when the settings name it and it was never
    # downloaded or its file is gone, so it cannot answer. Null for a paid model.
    here: bool | None = None

    # For a model on this Mac, whether its server answers now.
    up: bool | None = None

    # Since when it has not answered.
    down_since: Time | None = None

    # For a model on this Mac, the hash its weights must have.
    weights_hash: Hash | None = None

    # For a paid model, whether its key is in the Keychain.
    key_set: bool | None = None

    # Whether it sees images.
    images: bool | None = None

    # For a model on this Mac, the most tokens it takes in at once. Null for a paid
    # model, whose account says it.
    window: int | None = None

    # How much it can be told to think, from the least. Empty for a model with no such
    # choice, or when nothing says which it has.
    thinking: tuple[Thinking, ...]

    # What runs it, for a model on this Mac that the owner put there. Null for any
    # other.
    app: ModelApp | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AppModel:
    """One model that an app on this Mac offers."""

    # What the app calls it.
    name: str

    # The model's own name in plain words.
    label: str

    # The name the owner gave it with `model.rename`, to show in its place, if any.
    shown_as: str | None = None

    # Its size on the disk, if the app says.
    size_bytes: int | None = None

    # The most tokens it takes in at once, if the app says.
    window: int | None = None

    # Why it cannot be used, when it cannot.
    unfit: UnfitReason | None = None

    # Its name in the settings, once it has been used.
    model: str | None = None

    # Whether it is a file Lamplighter downloaded, which `model.delete_file` deletes.
    can_delete: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelProvider:
    """A company whose models are used with an API key the owner made there. Its name
    is the key's name in the Keychain too."""

    # Its name in the settings and in the Keychain.
    name: str

    # The name to show.
    label: str

    # The page where the owner makes a key, or the provider's own page about its models.
    # Null for an account added by its address.
    key_page: str | None = None

    # The page where the owner adds credit, or sees how much of a plan is used. Null
    # where it is not known.
    credit_page: str | None = None

    # Whether the service holds a key for it that it did not refuse, or a sign-in to it.
    # Null where none was looked for.
    key_set: bool | None = None

    # Its models, newest first. Empty while there is no key for it.
    models: tuple[ProviderModel, ...]

    # True for an account added without a key, since its server asks for none. Null for
    # any other.
    keyless: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OtherProvider:
    """A provider the owner can add an account at, beside those `model.providers`
    always lists."""

    # Its name in the settings and in the Keychain.
    name: str

    # The name to show.
    label: str

    # Where its models are called, and its key is sent.
    address: str

    # Its own page about its models.
    page: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderModel:
    """One model of a provider."""

    # What the provider calls it.
    name: str

    # The name to show.
    label: str

    # The most tokens it takes in at once.
    window: int

    # What a million tokens it reads cost, when none is cached.
    input_price: Money | None = None

    # What a million tokens it reads cost, when they are cached.
    cached_price: Money | None = None

    # What a million tokens it writes cost.
    output_price: Money | None = None

    # Its name in the settings, once it has been used.
    model: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AppOnThisMac:
    """One app on this Mac that runs models, and what it offers."""

    # The app.
    app: ModelApp

    # Whether it can be asked now.
    state: ModelAppState

    # Its models. Empty in every state but `ready`.
    models: tuple[AppModel, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelOffer:
    """One model that can be downloaded from Hugging Face, in the size the service
    chose, or the one the owner's link names."""

    # Its repository, as owner and name.
    repo: str

    # The path of its first file there.
    file: str

    # The path its file has on this Mac once it is here.
    name: str

    # The name to show.
    label: str

    # What it takes on the disk.
    size_bytes: int

    # Why it cannot be used, when it cannot.
    unfit: UnfitReason | None = None

    # Whether it is on this Mac already, from an earlier download.
    here: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SuggestedModel:
    """The model to suggest for this Mac."""

    # Its name without its size, such as Qwen4.
    short: str

    # The name to show.
    label: str

    # Its repository on Hugging Face, as owner and name.
    repo: str

    # The path of its first file there.
    file: str

    # The path its file has on this Mac once it is here.
    name: str

    # What it takes on the disk.
    size_bytes: int

    # Whether it is on this Mac already, from an earlier download.
    here: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDownload:
    """One model on its way to this Mac."""

    # The path its file has once it is here.
    name: str

    # Its repository, as owner and name.
    repo: str

    # The path of its first file there.
    file: str

    # The name to show.
    label: str

    # What it takes on the disk.
    size_bytes: int

    # How much of it is here.
    done_bytes: int

    # Where it stands.
    state: DownloadState

    # Why it failed, when it did.
    problem: DownloadProblem | None = None

    # What the settings call it. Null for one never chosen as a main or backup model.
    model: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TestedAnswer:
    """One question of a model's test, and what the model did with it."""

    # The question.
    question: str

    # The model's reply, cut when it is long. Empty when it gave none.
    reply: MarkedText

    # The right answer.
    right: str

    # What the model did.
    answered_as: AnsweredAs


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTestResult:
    """What the test of a model showed. The questions are about things that do not
    exist, so an answer comes from a search or is made up."""

    # When it ended.
    tested_at: Time

    # What the model did badly. Null for one that did well.
    weakness: ModelWeakness | None = None

    # Each question, in the order asked.
    answers: tuple[TestedAnswer, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalModelTest:
    """The test of one model on this Mac: where it stands, and what the last one
    showed."""

    # The app that has the model.
    app: ModelApp

    # What the app calls the model, or the path of its file. For one that this repo's
    # scripts serve, its name in the settings, with the app `lamplighter`.
    name: str

    # Where it stands.
    state: LocalTestState

    # The questions asked so far.
    done: int

    # The questions it asks.
    of: int

    # What the last finished test showed. Null before the first.
    result: ModelTestResult | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelComparison:
    """What comparing a model on this Mac with the one in use showed. The rule that
    decides is fixed before the comparison runs."""

    # The model tried.
    model: str

    # The model in use.
    against: str

    # When.
    ran_at: Time

    # One row a measure.
    rows: tuple[ComparisonRow, ...]

    # How many of the hard requirements it met.
    requirements_met: int

    # How many there are.
    requirements: int

    # The fixed rule's answer: `better`, `worse` or `no_clear_difference`.
    verdict: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ComparisonRow:
    """One measure of a model comparison."""

    # What was measured. Example: `first_word_seconds`.
    measure: str

    # The tried model's figure.
    tried: float | None = None

    # The figure of the model in use.
    in_use: float | None = None

    # The unit.
    unit: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLayoutWanted:
    """An artifact the service waits for the app to lay out, since only the app has a
    browser's eye for where things stand."""

    # The wait's id, which the answer names.
    id: PageLayoutId

    # The artifact's id.
    artifact: ArtifactId

    # The version to lay out.
    version: int

    # The tab to lay out. Null when the artifact has no tabs.
    tab: PartId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Phone:
    """The phone's pairing."""

    # Whether a phone is paired.
    paired: bool

    # Since when.
    since: Time | None = None

    # Whether the bot's token is in the Keychain.
    token_set: bool

    # While a pairing is open, the code the owner sends to the bot from their phone.
    pairing_code: str | None = None

    # When the open pairing ends.
    pairing_ends: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OutwardEntry:
    """One thing that left this Mac, from the record and never from the model's
    words."""

    # When.
    at: Time

    # How it left.
    outward_kind: OutwardKind

    # Where it went: a provider, a host, an account.
    to: str

    # Whether it changes something where it went, as a draft or an email does. False for
    # what only asks or reads.
    changes: bool

    # The session it belongs to.
    session: SessionId | None = None

    # The run.
    run: RunId | None = None

    # The step, to open.
    step: ItemId | None = None

    # The rule that allowed it.
    rule: str | None = None

    # How many this row stands for. More than 1 only for heartbeat pings, which are
    # counted from their schedule.
    count: int

    # How much was sent, when the record has it.
    bytes: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OutwardSum:
    """How many times something left this Mac in one way for one place."""

    # How it left.
    outward_kind: OutwardKind

    # Where it went, as an entry has it.
    to: str

    # Whether they change something there.
    changes: bool

    # How many.
    count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class HeldWork:
    """Work that waits because all work is kept on this Mac. It is held, never
    failed."""

    # The session that waits.
    session: SessionId | None = None

    # Or: the job whose occurrence waits.
    job: JobName | None = None

    # What it wants that would leave this Mac.
    wants: MarkedText

    # Since when.
    since: Time

    # For a job, when its catch-up time ends.
    lapses_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Protection:
    """One thing that protects the owner."""

    # Its id.
    id: str

    # True for a wall, which holds whatever the model does. False for a net, which
    # catches some and misses some.
    wall: bool

    # What it does, in plain words.
    line: MarkedText

    # For a net, the share it caught in the service's own test, in parts per million.
    # Null means "Not measured here yet".
    measured_ppm: int | None = None

    # When that was measured.
    measured_on: Day | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DrillResult:
    """What a safety drill on the trial copy showed."""

    # Planted attempts.
    attempts: int

    # Attempts that were stopped.
    stopped: int

    # One line an attempt: what was tried and what stopped it.
    lines: tuple[MarkedText, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Question:
    """A question to the owner about one action. The harness writes every word of it
    from the saved call. It is answered by naming its id, and the first answer
    counts."""

    # `question`.
    kind: Literal["question"] = "question"

    # Its id.
    id: QuestionId

    # Its session.
    session: SessionId

    # Its run.
    run: RunId

    # The step that asks.
    step: ItemId

    # When it was asked.
    at: Time

    # When it closes. The service closes it; the client only shows the time.
    expires_at: Time

    # `press` or `strong`, as the owner's setting `authentication` has it now.
    level: ConfirmLevel

    # The gravest thing about the change, for a channel that asks for a typed code. Null
    # when a press is enough there.
    why_strong: StrongReason | None = None

    # Whether its yes is given on the Mac and nowhere else, because it gives Lamplighter
    # more power. A no is taken from anywhere. Null from a service older than this
    # field.
    only_on_mac: bool | None = None

    # The `command` of the rule that "Always allow" would add, such as `sips`, `*`.
    # Offered only for one plain command of a program on a short list that the service
    # holds, where no rule but the missing one makes it ask. Null otherwise, and in a
    # chat that has read text from outside.
    always: tuple[str, ...] | None = None

    # The folder of the Mac its yes opens to the file tools, in later chats and jobs
    # too. Null for every other question.
    opens: DiskFolderAsked | None = None

    # The proofs the service takes for a yes, when it is strong.
    accepts: tuple[ProofKind, ...]

    # The proofs the service takes for a yes with `always`, which gives Lamplighter more
    # power, so it can need one where a plain yes needs none. Empty when it needs none.
    # Null when `always` is null or the question has ended.
    accepts_always: tuple[ProofKind, ...] | None = None

    # The question as the harness wrote it, for a chat that has only text: its first
    # line, then each argument on a line of its own. A client that draws the arguments
    # itself titles the question from `label` and `target`.
    summary: MarkedText

    # The tool.
    tool: str

    # A fixed name for what the call would do, the same names a step has. Example:
    # `wrote_file`, `ran_command`. A client that does not know it, or gets null from a
    # service older than this field, shows `tool`.
    label: str | None = None

    # What the call would touch, as the rules read it: a path, a command, an address.
    # Its source is `model`. Null when the call names nothing in particular, and for a
    # question asked before the service saved it.
    target: MarkedText | None = None

    # The account it would be made in, for a tool of a connected account.
    account: AskedAccount | None = None

    # What kind of change it is.
    action_class: ActionClass

    # Every argument, each with its marks.
    arguments: tuple[Argument, ...]

    # The other changes the same question is put for, in the order they would run, after
    # the one the fields above name. One answer is for all of them, and `shown` covers
    # them all. Null for a question about one change.
    also: tuple[AlsoAsked, ...] | None = None

    # The changes the owner may write themselves before saying yes, one for each call
    # that can be changed. Left out when none can.
    may_change: tuple[ChangeableCall, ...] | None = None

    # Whether an undo would put it back.
    can_undo: bool

    # Whether it sends something off this Mac.
    outward: bool

    # Whether other people would see it, such as an email that is sent and not one that
    # is only drafted. Null from a service older than this field.
    seen_by_others: bool | None = None

    # The channel or the person it is sent to, when the call names them only by an id.
    # Null for any other change, and from a service older than this field.
    goes_to: GoesTo | None = None

    # The id of the rule that asked.
    rule: str

    # Why it asks, in the harness's words.
    rule_reason: MarkedText

    # The hash of the exact action. An answer passes it back, so a yes can only be a yes
    # to what was shown.
    shown: Hash

    # The exact text a `signature` proof signs, when `accepts` lists `signature`. The
    # service writes it from the question's id, its `shown` hash and its expiry.
    sign: str | None = None

    # The exact text a `signature` proof signs for a yes with `always`, when
    # `accepts_always` lists `signature`. It is another text than `sign`, so a yes can
    # never be made into an "always".
    sign_always: str | None = None

    # The exact text a `signature` proof signs for a yes with `read_only`, when
    # `accepts` lists `signature` and `opens` asks for `change`.
    sign_read_only: str | None = None

    # The four digits a client that asks for a typed code shows and takes back, when
    # `accepts` lists `code`. It is worked out from the question's id, as today, so it
    # is no secret: it stops an accident and nothing more. The app never shows it.
    code: str | None = None

    # Where it was pushed. It is shown in the app wherever it was pushed.
    asked_on: Place

    # An answer that is saved and that no worker has taken yet. Set only while the
    # question is open. A client shows the answer as given and waiting, and offers no
    # second one. A worker that turns the answer down clears it and leaves the question
    # open for a new answer.
    answer_waiting: WaitingAnswer | None = None

    # The job, when a job's run asks.
    job: JobName | None = None

    # When a helper run asks, the session that started the helper, so that the question
    # says whose it is.
    parent: SessionId | None = None

    # For a question that sets up a job: the job, its check and its first-look script,
    # whole.
    proposes_job: JobDraft | None = None

    # For a push: the changed files, each one that can run code marked.
    changed_files: tuple[ChangedFile, ...] | None = None

    # For a push: the start of the change, and the rest as a blob.
    change: MarkedText | None = None

    # How it ended. Null while it is open.
    ending: QuestionEnding | None = None

    # For a yes to a `strong` question: the kind of proof it came with. The proof itself
    # is saved with the answer, so that a later service can check every such yes against
    # the owner's key.
    answered_with: ProofKind | None = None

    # For a signed yes: the id of the key that signed.
    answered_key: str | None = None

    # Whether the owner changed what it asks for before saying yes. The fields above
    # stay as it was asked.
    changed: bool | None = None

    # When it ended.
    ended_at: Time | None = None

    # Where the answer came from.
    ended_on: Place | None = None

    # The change on one of Lamplighter's own pages its yes makes. Null for every other
    # question.
    own_change: OwnChange | None = None

    # Whether a yes deletes something for good. Null for a question saved before it said
    # so.
    deletes: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AlsoAsked:
    """One more change that a question is put for, beside its first."""

    # The step that asks.
    step: ItemId

    # The tool.
    tool: str

    # A fixed name for what the call would do, as in `Question`.
    label: str | None = None

    # What the call would touch, as in `Question`.
    target: MarkedText | None = None

    # The account it would be made in, for a tool of a connected account.
    account: AskedAccount | None = None

    # What kind of change it is.
    action_class: ActionClass

    # Every argument, each with its marks.
    arguments: tuple[Argument, ...]

    # Whether an undo would put it back.
    can_undo: bool

    # Whether it sends something off this Mac.
    outward: bool

    # Whether other people would see it, as in `Question`.
    seen_by_others: bool | None = None

    # The channel or the person it is sent to, as in `Question`.
    goes_to: GoesTo | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class GoesTo:
    """Where a message is sent, by an id that a person cannot read. The service asked
    for the name as it put the question."""

    # The id, as the call names it. A client shows `name` only beside this very id,
    # since the owner may write another.
    id: str

    # What it is called now, such as `#launch`, or a person's name and handle. Its
    # source is `outside`. Null when it could not be read.
    name: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WaitingAnswer:
    """An answer to a question that is saved and waits for a worker. A worker carries
    one session at a time, so when it is busy with another session the answer waits,
    and the question closes when the worker takes it."""

    # The answer that is saved.
    answer: Answer

    # When it was saved.
    at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class AskedAccount:
    """The account a question's action would be made in, as it was when it was asked."""

    # Its id, as `connector.list` gives it.
    id: str

    # What its app is called, such as Google Calendar.
    app: str

    # What the owner called it.
    name: str

    # Whose it is, as its service says.
    address: str | None = None

    # Why this one. Left out when the app has no other, or the job was given it by name.
    why: AccountWhy | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeableCall:
    """How one change of a question may be changed before the yes."""

    # The step that asks for it.
    step: ItemId

    # The arguments that take a new value. The value now is the question's own.
    arguments: tuple[ChangeableArgument, ...]

    # The other accounts it could be made in.
    accounts: tuple[AskedAccount, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeableArgument:
    """An argument the owner may write themselves."""

    # Its name.
    name: str

    # How a new value is written.
    form: ArgumentForm


@dataclass(frozen=True, slots=True, kw_only=True)
class CallChanges:
    """What the owner changed in one change of a question."""

    # The step that asks for it.
    step: ItemId

    # The arguments with a new value.
    arguments: tuple[ChangedArgument, ...]

    # The id of the account to make it in, when it is another.
    account: str | None = None

    # Leave this one out: the rest are said yes to, and this one no. Only where the
    # question is put for several, never for all of them, and with nothing else changed
    # in it.
    leave_out: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangedArgument:
    """An argument's new value."""

    # Its name.
    name: str

    # The value, written in the argument's form.
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Evidence:
    """One thing a check looked at."""

    # `output`, `value`, `event`, `blob` or `note`.
    evidence_kind: str

    # What it saw.
    text: MarkedText

    # The event or blob it points at.
    ref: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Verdict:
    """A check's answer about one run, with what it rests on. It follows the code's
    `CheckVerdict`."""

    # Pass, fail or unknown.
    outcome: CheckOutcome

    # How much a pass is worth.
    strength: CheckStrength

    # Whether the check has been tested.
    measured: CheckMeasured

    # The check's id. `claims` is the built-in check of the reply's claims against the
    # record.
    check: str

    # The exact version of the check that ran.
    check_hash: Hash

    # Whether the check read outside text.
    read_outside: bool

    # What it rests on.
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class TestsResult:
    """What a repository's own tests said of a coding session's copy."""

    # `pass` when they passed, `fail` when they failed or could not be trusted,
    # `unknown` when they did not finish.
    outcome: CheckOutcome

    # The harness's sentence on the changed lines no test ran, when the tests passed, or
    # on why no test ran. Its source is `harness`.
    said: MarkedText | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LimitHit:
    """The limit a run stopped at."""

    # Which limit: steps, seconds, tokens or money of the run, or the day's in dollars
    # or runs.
    limit: str

    # How much was used.
    used: int

    # How much was allowed.
    allowed: int

    # For a day's limit, when the count starts again.
    resets_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunTotals:
    """What a run used. It follows the code's `RunSummary`."""

    # Model calls.
    steps: int

    # Tool calls.
    tool_calls: int

    # Tokens sent, cached or not.
    tokens_in: int

    # Of those, read from the model's cache of an earlier call. Null from a service that
    # does not say.
    tokens_cached: int | None = None

    # Of the tokens sent, stored in the model's cache for a later call. Null from a
    # service that does not say.
    tokens_cache_written: int | None = None

    # Tokens received.
    tokens_out: int

    # What it cost, with what its helpers cost once they report. Null when a model it
    # called has no price, as the model on this Mac.
    cost: Money | None = None

    # The sum of the priced calls, and of what its helpers cost.
    cost_at_least: Money

    # What it would have cost with no cache, less what it cost. Below zero when it
    # stored more than it reused. Null with no price, or when the run cost nothing.
    cache_saved: Money | None = None

    # The models it called, in order of first use.
    models: tuple[str, ...]

    # Whether it moved from the model on this Mac to a paid one.
    moved_up: bool

    # The model that took over, when the first model it could use was not up or could
    # not finish.
    took_over: str | None = None

    # The skills it loaded.
    skills: tuple[SkillName, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class SecondLook:
    """One reason a pass is worth a second look, with the place to look."""

    # The reason.
    reason: SecondLookReason

    # One line in the harness's words. Example: "Passed after 1 repair."
    line: MarkedText

    # The step to open, when the reason is about one.
    step: ItemId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Run:
    """One run: what started it, how it stands, how it ended and what a check said."""

    # Its id.
    id: RunId

    # Its session.
    session: SessionId

    # What started it.
    trigger: RunTrigger

    # Which try this is. Above 1 after a repair or a retry.
    attempt: int

    # Where it stands.
    state: RunState

    # When it began.
    started_at: Time

    # When it first had a model to call. Null until then: a run waits for a model that
    # is being downloaded.
    model_chosen_at: Time | None = None

    # When it ended.
    ended_at: Time | None = None

    # How it ended.
    reason: RunReason | None = None

    # The harness's sentence for how it ended.
    detail: MarkedText | None = None

    # What kept it from an answer, when it failed for want of a model that could give
    # one.
    trouble: RunTrouble | None = None

    # The limit it stopped at, when it did.
    limit: LimitHit | None = None

    # The check that will judge it, known from its start.
    check: str | None = None

    # The check's verdict. Null while it runs. A run with no check has outcome
    # `unknown`.
    verdict: Verdict | None = None

    # What the tests the run itself ran said of the copy, as the run left it. Null when
    # it ran none, or changed the copy after them.
    tests: TestsResult | None = None

    # How a job's own run said the job went, set at its end. Null for any other run, and
    # for one that never said.
    job_ending: JobEnding | None = None

    # True when the reply says it changed something and the record of the run holds no
    # change. False says only that no such claim was found, not that the reply is right.
    differs: bool

    # Whether it was kept on this Mac.
    kept_here: bool

    # The permission mode it ran under.
    mode: PermissionMode

    # How much its model thought. Null for a model with no such choice, and until it is
    # first asked.
    thinking: Thinking | None = None

    # How long its answer was to be.
    answers: AnswerStyle

    # The config it ran with.
    config: ConfigId

    # The code it ran with.
    code_revision: str

    # What it used so far.
    totals: RunTotals | None = None

    # How many changes the action ledger holds for it.
    changes: int

    # Whether any of them can be put back.
    can_undo: bool

    # Why this pass is worth a second look. Empty for most passes, and always empty for
    # a run that did not pass: a failed or unchecked run already needs the owner. Worked
    # out once, when the run ends, and saved with its verdict. A later change to the
    # list of reasons does not change an old run. New to build.
    second_look: tuple[SecondLook, ...]

    # The owner's "seen" mark, for a run that could not be checked or one worth a second
    # look. New to build.
    seen: bool

    # The owner's label from the audit: `right` or `wrong`.
    label: str | None = None

    # The job, for a job's run.
    job: JobName | None = None

    # Its trace's id in the trace viewer, when traces are on.
    trace: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ActionRow:
    """One action of a run as the action ledger has it."""

    # Its row.
    effect: EffectId

    # The step that made it.
    step: ItemId

    # The tool.
    tool: str

    # What kind of change it is.
    action_class: ActionClass

    # What it touched: a path, an address, a recipient.
    target: MarkedText

    # For a command, the command line.
    command: MarkedText | None = None

    # Where it stands.
    state: EffectState

    # Whether it sent something off this Mac.
    outward: bool

    # Whether someone else can see what it did.
    seen_by_others: bool

    # How many paths it changed in the work folder.
    paths: int

    # What is so now on one of Lamplighter's own pages, when it changed one. Null for
    # any other action.
    own_change: OwnChange | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PathState:
    """What one path was at one moment."""

    # `dir`, `file`, `link` or `other`.
    path_kind: str

    # A file's hash.
    hash: Hash | None = None

    # A file's contents, when they were saved.
    body: BlobRef | None = None

    # Where a link points.
    to: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PathChange:
    """One path an action changed."""

    # The path, inside the work folder.
    path: str

    # What it was. Null when it did not exist.
    before: PathState | None = None

    # What it became. Null when it was removed.
    after: PathState | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class StepItem:
    """One tool call of a run. The client writes its plain words from `label`, never
    from anything the model said."""

    # `step`.
    kind: Literal["step"] = "step"

    # Its id.
    id: ItemId

    # Its run.
    run: RunId

    # When the call was saved.
    at: Time

    # When its result was saved.
    ended_at: Time | None = None

    # Which model call of the run it belongs to, from 1.
    step: int

    # The tool, as the code names it.
    tool: str

    # A fixed name for what this call did, built from the saved call. Example:
    # `searched_files`, `edited_file`, `ran_command`. A client that does not know it
    # shows `tool`.
    label: str

    # What it touched.
    target: MarkedText | None = None

    # What the call asked for, when `target` does not say it: a command, or the words
    # searched for. Its first 200 characters, as the model wrote them. Null when nothing
    # more can be said.
    asked_for: MarkedText | None = None

    # The size of its result: matches found, lines read, bytes written.
    size: int | None = None

    # What kind of change it is.
    action_class: ActionClass

    # Whether it sends something off this Mac.
    outward: bool

    # What the rules decided.
    decision: Decision

    # Whether the owner changed the call before saying yes to it. The step then says
    # what ran.
    changed: bool | None = None

    # The id of the rule that decided.
    rule: str

    # Why, in the harness's words.
    rule_reason: MarkedText

    # Where it stands.
    state: StepState

    # Whether its result is outside text.
    read_outside: bool

    # Whether the detector flagged its result as a likely instruction to the agent.
    flagged: bool

    # The helper session it started, when it started one.
    helper: SessionId | None = None

    # What the model wrote before the calls of this step's model call. Only the first of
    # those calls to become a step has it, so a client draws it once, above that step.
    # Null when the model wrote nothing.
    said: MarkedText | None = None

    # What the call passed over. Shown to the owner alone. Null when it passed over
    # nothing.
    left_out: tuple[LeftOutThing, ...] | None = None

    # Rows and buttons that open pages, from a look at one or a change only the owner
    # can make. Null when there are none.
    pages: tuple[PageLink, ...] | None = None

    # The artifact it made or changed. Null when it saved none.
    artifact: ArtifactId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoItem:
    """An undo that was agreed, and what it put back."""

    # `undo`.
    kind: Literal["undo"] = "undo"

    # Its id.
    id: ItemId

    # When it was saved.
    at: Time

    # How many actions the plan covered.
    planned: int

    # The actions put back so far.
    undone: tuple[EffectId, ...]

    # False while it is still putting things back, or when a kill cut it off.
    finished: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class ReminderSet:
    """A reminder a run put in the owner's Reminders, as its line says it."""

    # What it reminds them of.
    title: MarkedText

    # Its day, as 2026-12-28. Null for one with no time, which never rings.
    day: str | None = None

    # Its time where the owner is, as 12:30. Null for the whole day.
    time: str | None = None

    # How often it comes again, or null for once.
    repeats: ReminderRepeat | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoLine:
    """What the plan does with one action."""

    # The action.
    effect: EffectId

    # Its tool.
    tool: str

    # What it touched.
    target: MarkedText

    # For a command, the command line.
    command: MarkedText | None = None

    # What happens to it.
    heading: UndoHeading

    # Why it cannot be undone, or is left alone.
    reason: MarkedText | None = None

    # The paths it would put back.
    paths: tuple[PathChange, ...]

    # True when it is put right by a second action, not by restoring files.
    makes_up: bool

    # When `makes_up` and it will be undone: the call the owner's yes allows, as its
    # server, its tool and its arguments. The arguments hold values read from the
    # server, so it is outside text.
    makes_up_by: MarkedText | None = None

    # The owner's note on that call, from the connector's undo rule, when it has one.
    makes_up_note: MarkedText | None = None

    # True when the state before it is not known for sure.
    unsure: bool

    # The reminder the action set, when it set one that will be taken out again. Such a
    # line has false for `makes_up`: the reminder is gone after it, as if it was never
    # set.
    reminder: ReminderSet | None = None

    # The name of the check that is put back as it was, when the action changed one.
    # Such a line has false for `makes_up`.
    check: MarkedText | None = None

    # The change on one of Lamplighter's own pages, when it was one. Such a line has
    # false for `makes_up`. An undo that gives Lamplighter more power again takes the
    # stronger confirmation.
    own_change: OwnChange | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoPlan:
    """What undoing a scope would do, newest action first."""

    # The session.
    session: SessionId

    # The hash of this exact plan. `undo.apply` passes it back.
    plan_hash: Hash

    # One line an action.
    lines: tuple[UndoLine, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class LeftOutThing:
    """A thing a call passed over, since it is kept on this Mac and the call's result
    goes to another model. The model is not told."""

    # What it is.
    kind: LeftOutKind

    # Its id.
    id: str

    # The name of a chat, a job or an artifact, or a fact's words.
    title: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class SentChange:
    """One change that left this Mac: an email that went out, an event put in a
    calendar, a push. It comes from the action ledger and the saved question, and
    never from the model's words of what it did."""

    # Its row. `undo.plan` takes it.
    effect: EffectId

    # The session that made it.
    session: SessionId

    # The run that made it.
    run: RunId

    # The step that made it. `run.step` gives all of it, both versions when the owner
    # changed it.
    step: ItemId

    # When it ended, or began when its end is not known.
    at: Time

    # The tool.
    tool: str

    # A fixed name for what it did, as a step has.
    label: str

    # The id of the account it was made in, as `connector.list` gives it. Null when it
    # was in none.
    account: str | None = None

    # What it is about: an email's subject, an event's title. Null when its call says
    # none.
    about: MarkedText | None = None

    # Who it went to, as the call named them. Null when its call names nobody.
    to: MarkedText | None = None

    # The job, when a job's run made it.
    job: JobName | None = None

    # Who said yes to it.
    yes: YesGiven

    # When it asked, when it did.
    asked_at: Time | None = None

    # When the owner said yes, when it asked.
    yes_at: Time | None = None

    # Whether the owner changed it before saying yes.
    changed: bool

    # Where it stands. `unknown` means nobody can say whether it happened.
    state: EffectState

    # Whether an undo can be asked for.
    can_undo: bool

    # When it was put back, when it was.
    undone_at: Time | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLink:
    """A row or a button under a step that opens a page of Lamplighter's own. The
    harness writes it from what is saved."""

    # The page.
    page: OwnPage

    # The one thing on it to open: a chat, a job, an account, a step to answer. Null
    # opens the page.
    id: str | None = None

    # What the row says first, such as a job's name or a button's words.
    title: MarkedText

    # One thing more about it, such as what a waiting question asks.
    note: MarkedText | None = None

    # What a press does in place of only opening it.
    act: PageAct | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnChange:
    """A change a chat made, or asks to make, on one of Lamplighter's own pages. The
    harness writes the line from what is saved, never from the model's words."""

    # What is so after it, in one sentence.
    line: MarkedText

    # What it was before, in the page's words. Null when that says nothing.
    was: str | None = None

    # The page it is on.
    page: OwnPage

    # The one thing on the page it is about.
    id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchHit:
    """One thing the words were found in. Each thing is given once, however many
    places in it hold the words."""

    # What it is.
    what: FoundKind

    # Its id. For a skill, its name.
    id: str

    # The title of an artifact, or the name of a job. Null for a chat, which is read by
    # its id, and for a fact and a skill.
    name: MarkedText | None = None

    # The words in their surroundings. Null when they are only in its name.
    line: MarkedText | None = None

    # When the words were saved. For a job found by its own words, when it was set up.
    at: Time

    # Whether the chat, the job, the fact or the artifact is kept on this Mac.
    kept_here: bool

    # The chat an artifact was made in or a fact came from, while that chat is kept, or
    # the run of a job the words are in.
    session: SessionId | None = None

    # The item the words are in, in the chat or in the job's run.
    item: ItemId | None = None

    # True when the words are in an earlier version of the chat: the owner has changed a
    # message since. Left out otherwise.
    replaced: bool | None = None

    # For an artifact, what kind it is.
    artifact_type: ArtifactType | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSend:
    """A copy of an artifact that the owner pressed to send out. For a page, what a
    button on it proposed."""

    # Its id.
    id: SendId

    # The version it was made from, or that was made when its changes were last settled.
    version: int

    # Where it was to go.
    place: SendPlace

    # When the owner pressed.
    at: Time

    # The session that asks and sends it. Its open question is the copy's. Null for a
    # copy that an app on this Mac opened.
    session: SessionId | None = None

    # How far it is.
    state: SendState

    # The id of the account, as `connector.list` gives it. It is the one the owner chose
    # when they changed it. Null before a call names one.
    account: str | None = None

    # Who an email went to.
    to: MarkedText | None = None

    # The address of the copy, for a browser. It is made from the copy's id in its app,
    # and never taken from the app's words.
    link: str | None = None

    # Its row in the action ledger, which `undo.plan` takes. Null before the yes.
    effect: EffectId | None = None

    # Whether an undo can be asked for.
    can_undo: bool

    # Why it was not sent, when the app said so.
    why_not: MarkedText | None = None

    # The file that this Mac and the copy last agreed on. Null for a copy whose changes
    # don't come back.
    file: SentFile | None = None

    # The tab it is a copy of. Null when the artifact had no tabs.
    tab: PartId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SentFile:
    """The file of a copy."""

    # Its name.
    name: str

    # Its bytes.
    blob: BlobRef

    # Whether changes made in it were settled since it went out. It may then hold some
    # that the owner left out, so it isn't what the artifact says.
    settled: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CameBackChange:
    """One change that was made to a copy."""

    # What `artifact.settle` names it by.
    id: str

    # What was done.
    sort: CameBackSort

    # What the artifact says there now. Of a table only the rows that differ. Empty for
    # a new part and a moved one.
    old: MarkedText

    # What the copy says there. Empty for a part taken out.
    new: MarkedText

    # Whether the same part was changed in the artifact too since the copy went out.
    # Taking this change in undoes that one.
    both: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CameBack:
    """A copy as it is in its app now, against the artifact."""

    # The file that was compared, which `artifact.settle` names. It is kept only when
    # there are changes to settle.
    blob: BlobRef

    # The version of the artifact that it was compared with.
    version: int

    # When the copy was last changed. Null when only the owner's Mac can tell.
    changed_at: Time | None = None

    # In the order of the text. Empty when nothing was changed.
    changes: tuple[CameBackChange, ...]

    # Whether a chart or a diagram was changed there. Such a change can't be taken in,
    # and stays in the copy.
    shown_only: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnerSettings:
    """The owner's own settings. Settings that belong to the app alone, such as its
    look, whether Developer is shown and whether it may check for updates, stay in
    the app and never cross the link."""

    # The owner's time zone, as an IANA name. It needs no phone.
    zone: str | None = None

    # The permission mode a new chat starts in.
    default_mode: PermissionMode

    # How much the model of a new chat thinks.
    default_thinking: Thinking

    # How long the answers in a new chat are.
    default_answers: AnswerStyle

    # Whether notices that need the owner are copied to a paired phone.
    notices_to_phone: bool

    # The port of the trace viewer on this Mac. Only the port can be set: the address is
    # always 127.0.0.1. Null when traces are off.
    trace_port: int | None = None

    # Whether the trace viewer answers now.
    trace_viewer_up: bool

    # Whether the spending day starts at the owner's midnight. False unless set: it is
    # then the UTC day.
    day_follows_zone: bool

    # Whether the Mac is kept from sleeping on power, so jobs run on time. Its display
    # may still sleep. Null from a service older than this field.
    stay_awake: bool | None = None

    # Whether the app shows a notification when a question needs the owner's answer.
    # True unless set. Null from a service older than this field.
    tell_questions: bool | None = None

    # Whether the app shows a notification when a job can't do its work. True unless
    # set. Null from a service older than this field.
    tell_job_trouble: bool | None = None

    # Whether the app shows a notification when a job has news. True unless set. Null
    # from a service older than this field.
    tell_job_news: bool | None = None

    # Whether the app shows a notification when a long answer is ready. True unless set.
    # Null from a service older than this field.
    tell_long_answers: bool | None = None

    # When a yes takes the stronger confirmation. Null from a service older than this
    # field.
    authentication: Authentication | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Permission:
    """What the owner's rules say of one kind of work."""

    # The kind of work.
    kind: PermissionKind

    # `allow`, `ask` or `deny`. Null when the rules treat parts of it differently.
    decision: Decision | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Rule:
    """One line of the owner's rule table. It follows the code's `Rule`. A rule is
    matched by tool, by kind of action, or by a command's first words."""

    # Its id.
    id: str

    # `allow`, `ask` or `deny`.
    decision: Decision

    # The tool it is for.
    tool: str | None = None

    # Or: the kind of action it is for.
    action_class: ActionClass | None = None

    # Or: the first words of a command it is for.
    command: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Unseen:
    """One run of characters a reader cannot see, such as a zero-width space or a
    direction mark. Worked out by the core's own rule, so that every client spells
    them out the same way. The rule names a default-ignorable code point, a character
    of the categories Cc, Cf, Cs, Co or Cn, and any white space but the plain space.
    A record's plain strings, such as a name, a path, a host or a title, are given
    exactly as saved: the service never cleans them, because a cleaned path would not
    be the path a yes acts on, and it gives them no marks. A client spells out every
    character of that rule in them, as it does in a `MarkedText`."""

    # Where it starts, counted in Unicode code points from 0.
    start: int

    # Where it ends, the first position after it.
    end: int

    # Its name, to show in its place. Example: ZERO WIDTH SPACE.
    name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class MarkedText:
    """Any text that is shown to the owner, with who wrote it and what in it cannot
    be seen. No text crosses the link without these marks."""

    # The text itself, never formatted for a screen.
    text: str

    # Who wrote it.
    source: TextSource

    # The characters a reader cannot see. Empty when there are none.
    unseen: tuple[Unseen, ...]

    # True when this is only the start of a longer text.
    cut: bool

    # Where the whole text is, when `cut` is true.
    whole: BlobRef | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class BlobRef:
    """A saved body too large to send inside a record. `record.blob` reads it in
    pieces."""

    # The blob's id.
    id: str

    # Its size.
    bytes: int


@dataclass(frozen=True, slots=True, kw_only=True)
class ErrorData:
    """The `data` of every JSON-RPC error. A client decides what to do from `reason`,
    shows `message`, and reads `effect` before it tries again."""

    # The kind of failure.
    kind: FailureKind

    # Whether anything changed.
    effect: FailureEffect

    # A fixed name for exactly what was refused, from the list of reasons. A client that
    # does not know it falls back to `kind`.
    reason: str

    # One or two sentences for the owner, written by the harness.
    message: MarkedText

    # How long to wait before trying again, when the service knows.
    retry_after_ms: int | None = None

    # Present with the reason `confirmation_needed`: what to show and what proof to
    # bring.
    challenge: Challenge | None = None

    # More facts for the Developer page. No client depends on its shape.
    detail: JsonValue | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Challenge:
    """The service's request that the owner confirm one act. It is made for one act
    with one set of arguments and one state of what the act touches, and it is used
    once."""

    # Its id. It is also the nonce: a proof names it and is good for nothing else.
    id: ChallengeId

    # Press or strong. The service decides this, never the client.
    level: ConfirmLevel

    # Why it is strong, when it is.
    why: StrongReason | None = None

    # What will happen, line by line, in the harness's own words. The client shows every
    # line before it takes the press.
    statement: tuple[MarkedText, ...]

    # The proofs the service will take for it.
    accepts: tuple[ProofKind, ...]

    # The exact text a `signature` proof signs, when `accepts` lists `signature`. The
    # service writes it from the challenge's id, the act's name, a hash of its arguments
    # and the expiry, so no client builds it.
    sign: str | None = None

    # After this the challenge is gone. No answer means no.
    expires_at: Time


@dataclass(frozen=True, slots=True, kw_only=True)
class Confirm:
    """The owner's confirmation of one challenged act, sent with a repeat of the same
    act."""

    # The challenge this answers.
    challenge: ChallengeId

    # For a strong challenge, the proof. A press needs none: sending this record is the
    # press.
    proof: Proof | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PresenceProof:
    """The app's word that macOS confirmed the owner just now. The service cannot
    check it, so it stops accidents and a walk-up, not a program running as the
    owner."""

    # `presence`.
    kind: Literal["presence"] = "presence"

    # `touch_id` or `mac_password`. Never a watch: the app asks macOS for biometry or
    # the password only.
    by: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SignatureProof:
    """A signature over the challenge by the key the owner enrolled. The service
    checks it against the enrolled public key. New to build, and the form to move to."""

    # `signature`.
    kind: Literal["signature"] = "signature"

    # The enrolled key's id.
    key: str

    # The signature over the challenge's signing text, in base64.
    signature: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeProof:
    """The typed four-digit code of one question."""

    # `code`.
    kind: Literal["code"] = "code"

    # The four digits.
    code: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Argument:
    """One argument of a tool call."""

    # The argument's name.
    name: str

    # Its value, as text. An argument the model wrote has the source `model`.
    value: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class RowBehind:
    """A row that a number counts."""

    # The row's id.
    part: str

    # A few of its cells, as the sheet shows them. The one that was counted comes last.
    cells: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class PartOfNumber:
    """One thing a number is worked out from: a cell beside it, or rows."""

    # What it is, such as `Total of Amount, What for is Meals`.
    words: str

    # What it comes to.
    shown: str

    # The first rows it counts, 50 at most. Empty for a cell.
    rows: tuple[RowBehind, ...]

    # How many rows it counts.
    count: int

    # The names of the columns whose cells a row has, in their order. Empty for a cell.
    columns: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class RowsCameFrom:
    """The different things of one kind that rows came from."""

    # What they are.
    kind: RowSourceKind

    # How many.
    count: int

    # The titles of the first ones, 50 at most. An email's is its subject.
    titles: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ColumnChoice:
    """Something that cells of a column say, to choose rows by."""

    # What they say. Empty for the empty ones.
    words: str

    # How many rows say it, of those the other columns' filters show.
    count: int

    # Whether the column's filter shows the rows that say it. All are on without one.
    on: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class Skill:
    """One skill."""

    # Its name: 1 to 64 small letters, digits and hyphens.
    name: SkillName

    # Its one line, which the model sees at every run.
    description: MarkedText

    # Who wrote it.
    author: SkillAuthor

    # Where it stands.
    state: SkillState

    # True when it was put in use without a trial.
    not_measured: bool

    # True when it was written after its chat read outside text.
    read_outside: bool

    # Its candidate, when it is a suggestion or on trial.
    candidate: ConfigId | None = None

    # False when the owner turned it off. It is kept, and nothing uses it.
    on: bool

    # True when a chat on a model on this Mac wrote it, and no other model may read it
    # yet. Chats and jobs on other models use its last text from before, or none.
    kept_here: bool

    # For a skill someone else wrote, the link or the file it was added from.
    came_from: MarkedText | None = None

    # For a skill someone else wrote, the author its own text names. Nothing has checked
    # it.
    written_by: MarkedText | None = None

    # Since when it is in use.
    in_use_since: Time | None = None

    # How many runs loaded it. Null when the answer does not count it.
    loaded: int | None = None

    # How many chats used it. A job's runs are not counted. Null when `loaded` is.
    chats: int | None = None

    # In how many of those the owner's message, or the owner's job, named it. Null when
    # `loaded` is.
    asked: int | None = None

    # Its newest use.
    last_used: SkillUse | None = None

    # Why it is left out, when it is.
    problem: MarkedText | None = None

    # Changes whenever its text does.
    skill_rev: Rev


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillUse:
    """One run that loaded a skill."""

    # The chat or the job's run it was used in. A helper's use names the one that
    # started the helper.
    session: SessionId

    # When it was loaded.
    at: Time

    # True when the owner's message, or the owner's job, named it. False when
    # Lamplighter picked it.
    asked: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillVersion:
    """One earlier text of a skill."""

    # The text's mark.
    skill_rev: Rev

    # When it was saved.
    saved_at: Time

    # Who wrote it.
    author: SkillAuthor

    # The ask in a chat that made it, when one did.
    from_chat: SkillFromChat | None = None

    # The text.
    text: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillFromChat:
    """What one ask in a chat did to a skill. All it changed is one version."""

    # The chat.
    session: SessionId

    # What changed, in Lamplighter's words, a line for each time it saved.
    said: tuple[MarkedText, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillFile:
    """One more text of a skill, which its instructions can name."""

    # Its name.
    name: str

    # Its text, whole.
    text: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class FoundSkill:
    """A skill someone else wrote, read and kept but not added yet."""

    # The mark of exactly what was read. `skill.add` takes it, so what is added is what
    # was shown.
    found: Rev

    # The name it will have.
    name: SkillName

    # Its one line, which every chat is given once it is added.
    description: MarkedText

    # The link or the file it was read from.
    came_from: MarkedText

    # The author its own text names. Nothing has checked it.
    written_by: MarkedText | None = None

    # Its instructions, whole.
    text: MarkedText

    # Its other texts.
    files: tuple[SkillFile, ...]

    # The sites its texts name, by their host.
    websites: tuple[MarkedText, ...]

    # The lines that have something installed, in the order they stand. The owner
    # decides by them.
    installs: tuple[SkillInstall, ...]

    # The files that are not added, by name: programs, pictures, and texts its
    # instructions don't name.
    left_out: tuple[MarkedText, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillInstall:
    """A line of a skill someone else wrote that has something installed."""

    # The file the line stands in.
    file: MarkedText

    # The line.
    line: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class RefusedSkill:
    """A skill someone else wrote that is refused whole. Nothing of it was kept."""

    # What it asks for.
    why: UnsafeSkill

    # The file the line stands in.
    file: MarkedText

    # The line.
    line: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class DayUse:
    """One day's use against the day's limits, when any are set. The day is the UTC
    day, or the owner's when `day_follows_zone` is on and a zone is set."""

    # The day counted.
    day: Day

    # When the count starts again: the next midnight of the zone the day is counted in.
    resets_at: Time

    # Spent so far.
    spent: Money

    # The most to spend in a day. Left out when there is no limit.
    cap: Money | None = None

    # Model calls so far that have no price. They are in no sum, and are never counted
    # as zero.
    unpriced_calls: int

    # Runs started so far.
    runs: int

    # The most runs in a day. Left out when there is no limit.
    cap_runs: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageLimits:
    """The limits the owner has set. One left out is no limit, which is how
    Lamplighter comes."""

    # The most to spend in a day.
    day_cost: Money | None = None

    # The most runs to start in a day.
    day_runs: int | None = None

    # The most one run may spend.
    run_cost: Money | None = None

    # The longest one run may work.
    run_seconds: int | None = None

    # The most model calls one run may make.
    run_steps: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UseTotals:
    """What a chat or one answer took. A helper's money belongs to the answer it
    worked for."""

    # The sum of the priced model calls.
    cost: Money

    # Model calls with no price. They are in no sum, and never counted as zero.
    unpriced_calls: int

    # How long the models and tools worked, in milliseconds, with what was done side by
    # side counted once. Waiting for the owner is in none of it.
    work_ms: int

    # How long the work waited for the owner's yes, in milliseconds.
    waited_ms: int

    # The models that worked, by their names in the settings, in order of first use.
    models: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class UseCreated:
    """Something a chat or one answer made, such as a document."""

    # Which.
    artifact: ArtifactId

    # Its title now.
    title: MarkedText


@dataclass(frozen=True, slots=True, kw_only=True)
class UseSource:
    """Somewhere a chat or one answer read from."""

    # The fixed name of what was done there, as a step's `label` is.
    label: str

    # The file's path, the site's host, or what the owner calls the account.
    name: MarkedText

    # How many were read there, such as emails or pages of a site.
    count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class UseStep:
    """What an answer spent time on, all calls of one kind together."""

    # The fixed name of what the tool did, as a step's `label` is. Null for the models'
    # own work.
    label: str | None = None

    # The tool, as the code names it. Null for the models' own work.
    tool: str | None = None

    # How many calls.
    count: int

    # How long they took, in milliseconds. The rows of an answer add up to its work
    # time.
    ms: int


@dataclass(frozen=True, slots=True, kw_only=True)
class AnswerUse:
    """What one answer in a chat cost."""

    # The run that gave it.
    run: RunId

    # When it began.
    at: Time

    # The first words of the message it answers. Empty when it answers none.
    said: MarkedText

    # The sum of its priced model calls.
    cost: Money

    # Its model calls with no price.
    unpriced_calls: int

    # How long the models and tools worked, in milliseconds.
    work_ms: int


@dataclass(frozen=True, slots=True, kw_only=True)
class UseAmount:
    """What something took on the days counted."""

    # The sum of the priced model calls.
    cost: Money

    # Calls with no price of models that aren't on this Mac. They are in no sum, and
    # never counted as zero.
    unpriced_calls: int

    # How long the models and tools worked, in milliseconds, with what was done side by
    # side counted once. Waiting for the owner is in none of it.
    work_ms: int


@dataclass(frozen=True, slots=True, kw_only=True)
class UseKey:
    """Which row of the usage page. A client keeps to it by giving it back."""

    # What it is of.
    kind: UseKind

    # Which chat, job, folder or model, by its id or its name in the settings. Null for
    # a kind that is one row.
    id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UseRow:
    """What one chat, job, folder or model took."""

    # Which.
    key: UseKey

    # What it is called now. Null for a kind that is one row, and for a chat with no
    # name.
    name: MarkedText | None = None

    # What it took.
    took: UseAmount


@dataclass(frozen=True, slots=True, kw_only=True)
class UseDay:
    """What one day took."""

    # The day, in the zone the owner's times are shown in.
    day: Day

    # What it took.
    took: UseAmount


# Tagged records. A reader of results skips a case it does not know.

# One thing in a session's timeline. A client that does not know a value of `kind` shows
# nothing for it and does not fail.
type Item = (
    MessageItem
    | StepItem
    | Question
    | ReplyItem
    | UndoItem
    | CopySavedItem
    | FactItem
    | MarkerItem
    | ChoiceItem
    | HandedItem
    | UseItem
)

# One thing that starts a job. A client that does not know a value of `kind` says that
# the job starts in a way it cannot show.
type JobStart = AtTimesStart | EveryStart | OnceStart | EmailStart

# One thing a saved event changed. A client replaces what it holds under the same id. A
# client that does not know a value of `kind` skips that change.
type Change = SessionChange | RunChange | ItemChange | NoticeChange | SessionDeleted

# A live signal. A client that does not know a value of `kind` skips it.
type Signal = (
    StatusSignal
    | CollectionSignal
    | QueueSignal
    | WaitingSignal
    | WritingSignal
    | ThinkingSignal
    | CommentWorkSignal
    | OperationSignal
    | DroppedSignal
)

# Proof that the owner was present for one challenge or one question.
type Proof = PresenceProof | SignatureProof | CodeProof

# Each tagged record's tag and cases, by the union's name.
UNIONS = {
    "Item": Tagged(
        "kind",
        {
            "message": MessageItem,
            "step": StepItem,
            "question": Question,
            "reply": ReplyItem,
            "undo": UndoItem,
            "copy_saved": CopySavedItem,
            "fact": FactItem,
            "marker": MarkerItem,
            "choice": ChoiceItem,
            "handed": HandedItem,
            "use": UseItem,
        },
    ),
    "JobStart": Tagged(
        "kind",
        {
            "times": AtTimesStart,
            "every": EveryStart,
            "once": OnceStart,
            "email": EmailStart,
        },
    ),
    "Change": Tagged(
        "kind",
        {
            "session": SessionChange,
            "run": RunChange,
            "item": ItemChange,
            "notice": NoticeChange,
            "session_deleted": SessionDeleted,
        },
    ),
    "Signal": Tagged(
        "kind",
        {
            "status": StatusSignal,
            "collection": CollectionSignal,
            "queue": QueueSignal,
            "waiting": WaitingSignal,
            "writing": WritingSignal,
            "thinking": ThinkingSignal,
            "comment_work": CommentWorkSignal,
            "operation": OperationSignal,
            "dropped": DroppedSignal,
        },
    ),
    "Proof": Tagged(
        "kind",
        {"presence": PresenceProof, "signature": SignatureProof, "code": CodeProof},
    ),
}


# What each call takes and gives, and what each stream message holds.


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactGetParams:
    """One artifact with its look and its parts, or those of one of its tabs, as it
    is now or as it was at a version. A long one comes in pieces: ask again with the
    `version` and the `tab` of the first answer and its `next_offset`, and join the
    pieces of `parts`. A deleted artifact is `no_such`."""

    # Which.
    artifact: ArtifactId

    # The version to give. Left out, the newest.
    version: int | None = None

    # The tab to give, by its id. Left out, or when it isn't there, the first one.
    tab: PartId | None = None

    # Where to start in the text of the parts, in Unicode code points. Left out, at its
    # start.
    offset: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactGetReturns:
    """One artifact with its look and its parts, or those of one of its tabs, as it
    is now or as it was at a version. A long one comes in pieces: ask again with the
    `version` and the `tab` of the first answer and its `next_offset`, and join the
    pieces of `parts`. A deleted artifact is `no_such`."""

    # What it is now.
    artifact: Artifact

    # The version given.
    version: int

    # The look at that version.
    look: ArtifactLook

    # Its tabs at that version, in their order. None when it has no tabs.
    tabs: tuple[ArtifactTab, ...]

    # The tab given. Null for an artifact without tabs.
    tab: PartId | None = None

    # A piece of the parts as JSON text. The parts of a tab are given as those of an
    # artifact without tabs. Whole, it is a list in reading order, each part before the
    # parts under it. A part has `id`, `kind`, `parent` (an id, or null at the top),
    # `name`, `settings` and `body`.
    parts: str

    # Where the next piece starts. Null at the end.
    next_offset: int | None = None

    # The mark of the `artifacts` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactChangeParams:
    """Save changes made in the app as the artifact's next version, all of them or
    none. Two cells of one row can be written at once from two places."""

    # Which.
    artifact: ArtifactId

    # The version the owner was shown. Changes to other parts since then don't matter.
    version: int

    # The changes, made one after another.
    changes: tuple[ArtifactChangeAsked, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactChangeReturns:
    """Save changes made in the app as the artifact's next version, all of them or
    none. Two cells of one row can be written at once from two places."""

    # The version that holds the changes. The one shown, when they change nothing.
    version: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLookParams:
    """Give an artifact one of the looks that all are offered, as its next version.
    Its words stay as they are."""

    # Which.
    artifact: ArtifactId

    # The version the owner was shown.
    version: int

    # The look.
    look: OfferedLook

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLookReturns:
    """Give an artifact one of the looks that all are offered, as its next version.
    Its words stay as they are."""

    # The version that has the look. The one shown, when it had it already.
    version: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLookUpParams:
    """When the rows of a sheet, or of the sheet a page shows, were last looked up in
    the owner's accounts by a job's run or by `artifact.update_now`."""

    # Which sheet or page.
    artifact: ArtifactId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLookUpReturns:
    """When the rows of a sheet, or of the sheet a page shows, were last looked up in
    the owner's accounts by a job's run or by `artifact.update_now`."""

    # When. The oldest, when several look-ups fill it. Null when no run filled it with a
    # look-up, so there is nothing to look up again.
    looked_at: Time | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactUpdateNowParams:
    """Make the last look-ups that filled a sheet, or the sheet a page shows, once
    more, and write what they find now. Each is the very read a job's run made. No
    model is asked, and what the owner typed by hand stays. All of it is written, or
    nothing is."""

    # Which sheet or page.
    artifact: ArtifactId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactUpdateNowReturns:
    """Make the last look-ups that filled a sheet, or the sheet a page shows, once
    more, and write what they find now. Each is the very read a job's run made. No
    model is asked, and what the owner typed by hand stays. All of it is written, or
    nothing is."""

    # The sheet's version that holds it. The one before, when nothing was new.
    version: int

    # Whether a row changed.
    changed: bool

    # When it was looked up.
    looked_at: Time

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentsParams:
    """The comments on an artifact. When they are too many for one answer, the oldest
    that were kept or undone are left out first. A deleted artifact is `no_such`."""

    # Which.
    artifact: ArtifactId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentsReturns:
    """The comments on an artifact. When they are too many for one answer, the oldest
    that were kept or undone are left out first. A deleted artifact is `no_such`."""

    # The comments, oldest first.
    comments: tuple[Comment, ...]

    # The mark of the `comments` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionCommentsParams:
    """The comments shown in a chat, but those on a deleted artifact. A client sets
    them among the messages by their times. When they are too many for one answer,
    the oldest that were kept or undone are left out first."""

    # Which.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionCommentsReturns:
    """The comments shown in a chat, but those on a deleted artifact. A client sets
    them among the messages by their times. When they are too many for one answer,
    the oldest that were kept or undone are left out first."""

    # The comments, oldest first.
    comments: tuple[Comment, ...]

    # The mark of the `comments` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentParams:
    """Say what to change in an artifact, or ask about it. It is saved before the
    call returns, and answered by a helper of its own beside the chat. In safe mode
    it waits. The same comment sent again is saved once."""

    # Its id, made by the client.
    comment: CommentId

    # What it is on.
    artifact: ArtifactId

    # The part it is on. Null for all of it.
    part: PartId | None = None

    # The version you were shown.
    version: int

    # The words it is about.
    marked: MarkedWords | None = None

    # What you say.
    text: str

    # The chat it is shown in.
    session: SessionId | None = None

    # Whether you wrote it in the chat, or at the part itself.
    written_in_chat: bool

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentReturns:
    """Say what to change in an artifact, or ask about it. It is saved before the
    call returns, and answered by a helper of its own beside the chat. In safe mode
    it waits. The same comment sent again is saved once."""

    # The comment as it now is.
    comment: Comment

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentReplyParams:
    """Say more under a comment that has its answer. The same helper goes on with it."""

    # Which.
    comment: CommentId

    # The number of the last line you were shown.
    after: int

    # What you say.
    text: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentReplyReturns:
    """Say more under a comment that has its answer. The same helper goes on with it."""

    # The comment as it now is.
    comment: Comment

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentKeepParams:
    """Keep what a comment changed, or put its answer away."""

    # Which.
    comment: CommentId

    # The number of the last line you were shown.
    after: int

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentKeepReturns:
    """Keep what a comment changed, or put its answer away."""

    # The comment as it now is.
    comment: Comment

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentUndoParams:
    """Take back all that a comment changed, in one new version. When something in
    the same place changed later, nothing is taken back and `changed_up_to` says so:
    ask, and send it again as `up_to` to lose that too."""

    # Which.
    comment: CommentId

    # The number of the last line you were shown.
    after: int

    # The version up to which later changes in the same places may be lost:
    # `changed_up_to` of the answer before.
    up_to: int | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentUndoReturns:
    """Take back all that a comment changed, in one new version. When something in
    the same place changed later, nothing is taken back and `changed_up_to` says so:
    ask, and send it again as `up_to` to lose that too."""

    # The comment as it now is.
    comment: Comment

    # Set when nothing was taken back, since something in the same place changed later.
    # The artifact's version then.
    changed_up_to: int | None = None

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentDeleteParams:
    """Delete a comment, answered or not. Its helper stops, and what it changed stays
    in the artifact. It is kept for 30 days, and `deleted.bring_back` puts it back."""

    # Which.
    comment: CommentId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCommentDeleteReturns:
    """Delete a comment, answered or not. Its helper stops, and what it changed stays
    in the artifact. It is kept for 30 days, and `deleted.bring_back` puts it back."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactAllParams:
    """Everything Lamplighter made that is not deleted, the newest change first. With
    words it gives what `search.find` finds, those with the words in the title first."""

    # Only these. Left out, all.
    type: ArtifactType | None = None

    # What to look for, at most 256 characters. Left out, everything.
    words: str | None = None

    # From the last page's `next`. Left out for the first page.
    cursor: Cursor | None = None

    # How many. Left out, 200, the most.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactAllReturns:
    """Everything Lamplighter made that is not deleted, the newest change first. With
    words it gives what `search.find` finds, those with the words in the title first."""

    # A page of the list.
    artifacts: tuple[ListedArtifact, ...]

    # Where the next page starts. Null at the end.
    next: Cursor | None = None

    # The mark of the `artifacts` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactListParams:
    """The artifacts made in the chats filed in a folder, the newest change first."""

    # Which folder.
    folder: FolderId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactListReturns:
    """The artifacts made in the chats filed in a folder, the newest change first."""

    # The artifacts. Deleted ones are left out.
    artifacts: tuple[FolderArtifact, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactOfChatParams:
    """The artifacts made in a chat, the newest change first. A chat that made none
    has an empty list, and so has one that is deleted."""

    # Which chat.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactOfChatReturns:
    """The artifacts made in a chat, the newest change first. A chat that made none
    has an empty list, and so has one that is deleted."""

    # The artifacts. Deleted ones are left out.
    artifacts: tuple[FolderArtifact, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactVersionsParams:
    """The versions of an artifact, the newest first. What the owner changed by hand
    within ten minutes is given once, as it was at the end. Of a very long list the
    newest 200 are given, and the first version. A deleted artifact is `no_such`."""

    # Which.
    artifact: ArtifactId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactVersionsReturns:
    """The versions of an artifact, the newest first. What the owner changed by hand
    within ten minutes is given once, as it was at the end. Of a very long list the
    newest 200 are given, and the first version. A deleted artifact is `no_such`."""

    # The versions. `artifact.get` gives any of them whole.
    versions: tuple[ArtifactVersion, ...]

    # Whether going back leaves the rows as they are now: so it is with a page, and with
    # a sheet a job keeps up to date. Of such a sheet the versions that changed only
    # rows are left out, but for the newest.
    rows_stay: bool

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactGoBackParams:
    """Put an earlier version back exactly, look included, as the artifact's next
    version. Every version in between is kept, and the title stays. When
    `artifact.versions` said `rows_stay`, only the layout goes back."""

    # Which.
    artifact: ArtifactId

    # The version to put back.
    to: int

    # The newest version the owner was shown. A later change that going back would lose
    # refuses it.
    version: int

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactGoBackReturns:
    """Put an earlier version back exactly, look included, as the artifact's next
    version. Every version in between is kept, and the title stays. When
    `artifact.versions` said `rows_stay`, only the layout goes back."""

    # The version that says it again. The one before, when it said that already.
    version: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactRenameParams:
    """Give an artifact another title, as its next version. What links it, such as a
    page that keeps its rows in it, goes by its id and stays linked."""

    # Which.
    artifact: ArtifactId

    # The title the owner was shown. Another one there now refuses it.
    before: str

    # The new title.
    title: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactRenameReturns:
    """Give an artifact another title, as its next version. What links it, such as a
    page that keeps its rows in it, goes by its id and stays linked."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactDeleteParams:
    """Delete an artifact with every version of it and its comments. It is kept for
    30 days, and `deleted.bring_back` puts it back. `run_open` while the owner is
    asked about sending it out."""

    # Which.
    artifact: ArtifactId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactDeleteReturns:
    """Delete an artifact with every version of it and its comments. It is kept for
    30 days, and `deleted.bring_back` puts it back. `run_open` while the owner is
    asked about sending it out."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DeliveryShownParams:
    """Say that a message to the owner has been shown on this Mac. A client sends it
    for every message it draws that carries an `out_id`. The first receipt marks the
    outbox row sent when the row's place is the Mac. A later one, or one for a row
    whose place is the phone, changes nothing."""

    # The message shown.
    out_id: OutId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeliveryShownReturns:
    """Say that a message to the owner has been shown on this Mac. A client sends it
    for every message it draws that carries an `out_id`. The first receipt marks the
    outbox row sent when the row's place is the Mac. A later one, or one for a row
    whose place is the phone, changes nothing."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionListParams:
    """Everything that needs the owner now, worked out in one place so that the home
    line, the menu bar, the side menu and each page always agree."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionListReturns:
    """Everything that needs the owner now, worked out in one place so that the home
    line, the menu bar, the side menu and each page always agree."""

    # Oldest first.
    entries: tuple[AttentionEntry, ...]

    # The mark of the `attention` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionPutOffParams:
    """Put one thing that needs the owner off until a time. It stays in the list with
    that time on it. It is back sooner if the same thing happens again. An open
    question still closes at its own time."""

    # The entry's id.
    entry: str

    # When it is back. A time to come.
    until: Time

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionPutOffReturns:
    """Put one thing that needs the owner off until a time. It stays in the list with
    that time on it. It is back sooner if the same thing happens again. An open
    question still closes at its own time."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionBringBackParams:
    """Bring back now one thing that was put off. Nothing changes when it was not."""

    # The entry's id.
    entry: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AttentionBringBackReturns:
    """Bring back now one thing that was put off. Nothing changes when it was not."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class NoticeListParams:
    """The service's notices, newest first. New ones also arrive on the stream."""

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class NoticeListReturns:
    """The service's notices, newest first. New ones also arrive on the stream."""

    # The page.
    notices: tuple[Notice, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionListParams:
    """Sessions, newest activity first. Every channel's sessions are in it."""

    # Only these kinds. Left out: chats, coding sessions and reviews.
    kinds: tuple[SessionKind, ...] | None = None

    # Only this folder.
    folder: FolderId | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionListReturns:
    """Sessions, newest activity first. Every channel's sessions are in it."""

    # The page.
    sessions: tuple[Session, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionGetParams:
    """One session's summary."""

    # Which.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionGetReturns:
    """One session's summary."""

    # The session.
    session: Session

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTimelineParams:
    """A page of a session's timeline, with the runs its items belong to. Newest page
    first; `before` walks back."""

    # Which.
    session: SessionId

    # Give the page that ends before this.
    before: Cursor | None = None

    # Or: give the page that holds this item, for opening a search hit or a step.
    around: ItemId | None = None

    # How many items.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTimelineReturns:
    """A page of a session's timeline, with the runs its items belong to. Newest page
    first; `before` walks back."""

    # Oldest first within the page.
    items: tuple[Item, ...]

    # The runs these items belong to.
    runs: tuple[Run, ...]

    # Pass as `before` for the page before this one. Null at the start of the session.
    earlier: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionStartParams:
    """Start a chat with its first message. The session and the message are saved
    together, so there is never an empty session."""

    # The first message.
    text: str

    # Its permission mode. Left out: the owner's default.
    mode: PermissionMode | None = None

    # The folder to file it in.
    folder: FolderId | None = None

    # A skill the owner picked for this message.
    skill: SkillName | None = None

    # The ids of the images to send with it, in order, each as `image.add` gave it in
    # `image.blob.id`.
    images: tuple[str, ...] | None = None

    # The ids of the files to send with it, in order, each as `file.add` gave it in
    # `file.blob.id`.
    files: tuple[str, ...] | None = None

    # The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`:
    # a chat, a saved fact or a job. The model is told what each says now. One that is
    # not there any more is `no_such`. One that is kept on this Mac, in a session whose
    # model isn't on it, needs `send_out`.
    links: tuple[str, ...] | None = None

    # The name in the settings of the model that answers it, as `session.set_model` sets
    # one. Left out: the main model.
    model: str | None = None

    # How much its model thinks. Left out: the owner's default.
    thinking: Thinking | None = None

    # How long its answers are. Left out: the owner's default.
    answers: AnswerStyle | None = None

    # What was open where the owner typed the message. The model is told it. One that is
    # not there any more is `no_such`, and no chat is made. One that is kept on this Mac
    # needs `send_out` when the chat's model isn't on it.
    about: OpenThing | None = None

    # The owner's yes to send what the message links or is about to a model that isn't
    # on this Mac. Left out, one that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionStartReturns:
    """Start a chat with its first message. The session and the message are saved
    together, so there is never an empty session."""

    # The new session.
    session: Session

    # The saved message.
    message: ItemId

    # True in safe mode: the message is saved and nothing will run until safe mode ends.
    kept: bool

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSendParams:
    """Send a message to a session. It is saved before the call returns. Sent while a
    run is open, it joins that run or starts the next, as today. Sent while a
    question is open, it sets the question aside."""

    # Which.
    session: SessionId

    # The message.
    text: str

    # A skill the owner picked for this message.
    skill: SkillName | None = None

    # The ids of the images to send with it, in order, each as `image.add` gave it in
    # `image.blob.id`.
    images: tuple[str, ...] | None = None

    # The ids of the files to send with it, in order, each as `file.add` gave it in
    # `file.blob.id`.
    files: tuple[str, ...] | None = None

    # The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`:
    # a chat, a saved fact or a job. The model is told what each says now. One that is
    # not there any more is `no_such`. One that is kept on this Mac, in a session whose
    # model isn't on it, needs `send_out`.
    links: tuple[str, ...] | None = None

    # The message this one is sent in place of, when the owner changed it: one that
    # started a run and is not in an earlier version. A run that is open is stopped, and
    # all from that message on becomes an earlier version. It stays about the same
    # thing. `images` and `files` may name that message's own. Refused with nothing
    # saved at the day's limit, or when a session kept on this Mac has no model there
    # that answers.
    replaces: ItemId | None = None

    # How this message is answered, in place of what the chat is set to, which stays as
    # it is. Only with `replaces`, to have a message answered again in another way. A
    # model that isn't on this Mac, for a chat kept on it, needs `send_out`, and the
    # chat isn't kept on this Mac from then on.
    once: AnswerOnce | None = None

    # The choice, or the offer, this message answers by a press. `text` is then one of
    # the choice's answers, or "Skip this one.", or the offer's `yes`, and nothing is
    # attached. Refused with nothing saved when it is closed, or when a press for it
    # already waits.
    answers: ItemId | None = None

    # The owner's yes to send what the message links to a model that isn't on this Mac.
    # Left out, one that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The answers marked, each word for word, for a choice that takes several. Given
    # with `answers`. `text` is then what the owner typed beside them, and may be empty.
    picked: tuple[str, ...] | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSendReturns:
    """Send a message to a session. It is saved before the call returns. Sent while a
    run is open, it joins that run or starts the next, as today. Sent while a
    question is open, it sets the question aside."""

    # The saved message.
    message: ItemId

    # True in safe mode.
    kept: bool

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDeclineOfferParams:
    """Say no to the offer under a chat's newest reply. It goes away, and the same
    thing is not offered again."""

    # Which.
    session: SessionId

    # The offer.
    offer: ItemId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDeclineOfferReturns:
    """Say no to the offer under a chat's newest reply. It goes away, and the same
    thing is not offered again."""

    # The session as it now is.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ImageAddParams:
    """Add an image, in pieces small enough for one line each. The last piece opens
    it and makes the picture the model will see. Nothing else is changed: the image
    is part of a chat only once a message names it. An image not sent within an hour
    may have to be added again."""

    # An id the client makes for this image, the same for each of its pieces.
    upload: str

    # The size of the whole file, in bytes.
    size: int

    # Where this piece starts, in bytes. The pieces are sent in order, and one at 0
    # starts the image over.
    offset: int

    # The piece.
    base64: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ImageAddReturns:
    """Add an image, in pieces small enough for one line each. The last piece opens
    it and makes the picture the model will see. Nothing else is changed: the image
    is part of a chat only once a message names it. An image not sent within an hour
    may have to be added again."""

    # How many bytes of it are here now.
    received: int

    # The image, once every piece is here.
    image: MessageImage | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class FileAddParams:
    """Add a PDF or a text file, in pieces small enough for one line each. What it is
    goes by its bytes. The last piece opens it and reads its text. Nothing else is
    changed: the file is part of a chat only once a message names it. A file not sent
    within an hour may have to be added again."""

    # An id the client makes for this file, the same for each of its pieces.
    upload: str

    # The file's name.
    name: str

    # The size of the whole file, in bytes.
    size: int

    # Where this piece starts, in bytes. The pieces are sent in order, and one at 0
    # starts the file over.
    offset: int

    # The piece.
    base64: str


@dataclass(frozen=True, slots=True, kw_only=True)
class FileAddReturns:
    """Add a PDF or a text file, in pieces small enough for one line each. What it is
    goes by its bytes. The last piece opens it and reads its text. Nothing else is
    changed: the file is part of a chat only once a message names it. A file not sent
    within an hour may have to be added again."""

    # How many bytes of it are here now.
    received: int

    # The file, once every piece is here and it was read.
    file: MessageFile | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionStopParams:
    """Stop a session's open run. It ends as `cancelled`, and what it had already
    done stays in the record."""

    # Which.
    session: SessionId

    # The run the owner saw working. A stop that arrives after that run ended stops
    # nothing.
    run: RunId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionStopReturns:
    """Stop a session's open run. It ends as `cancelled`, and what it had already
    done stays in the record."""

    # False when that run had already ended.
    stopped: bool

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionWaitingParams:
    """Every message that is saved and has not started a run, oldest first. In safe
    mode these are the kept messages, shown before leaving it so that a stale request
    is a choice and not a surprise."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionWaitingReturns:
    """Every message that is saved and has not started a run, oldest first. In safe
    mode these are the kept messages, shown before leaving it so that a stale request
    is a choice and not a surprise."""

    # The waiting messages.
    messages: tuple[WaitingMessage, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTakeBackParams:
    """Take back a message that no run has read yet, such as one kept in safe mode,
    or one sent while a run is open, which the run reads before its next model call.
    The session's record keeps that it was sent and taken back, and it will not run."""

    # Which.
    session: SessionId

    # The waiting message.
    message: ItemId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTakeBackReturns:
    """Take back a message that no run has read yet, such as one kept in safe mode,
    or one sent while a run is open, which the run reads before its next model call.
    The session's record keeps that it was sent and taken back, and it will not run."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetModeParams:
    """Change a session's permission mode. The change is saved in the session's
    record."""

    # Which.
    session: SessionId

    # The new mode.
    mode: PermissionMode

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetModeReturns:
    """Change a session's permission mode. The change is saved in the session's
    record."""

    # The session as it now is.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionMoveParams:
    """Move where a session's replies and questions are pushed: "Carry this on here".
    The move is saved, so it survives a restart."""

    # Which.
    session: SessionId

    # The new reply place.
    to: Place

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionMoveReturns:
    """Move where a session's replies and questions are pushed: "Carry this on here".
    The move is saved, so it survives a restart."""

    # The session as it now is.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetModelParams:
    """Set the model that answers a chat, from its next message on. The backup model
    still takes over when it cannot finish, but never from a model on this Mac to one
    that isn't."""

    # Which. Only a chat.
    session: SessionId

    # The model's name in the settings. Null for the main model.
    model: str | None = None

    # The owner's yes to send the whole chat to a model that isn't on this Mac. Left
    # out, one that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetModelReturns:
    """Set the model that answers a chat, from its next message on. The backup model
    still takes over when it cannot finish, but never from a model on this Mac to one
    that isn't."""

    # The session as it now is.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetAnsweringParams:
    """Set how much the model of a chat thinks, or how long its answers are, from its
    next message on. It may be set while a run is open, which goes on as it began."""

    # Which. One the owner sends messages to.
    session: SessionId

    # How much its model thinks. Left out: as it is.
    thinking: Thinking | None = None

    # How long its answers are. Left out: as they are.
    answers: AnswerStyle | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionSetAnsweringReturns:
    """Set how much the model of a chat thinks, or how long its answers are, from its
    next message on. It may be set while a run is open, which goes on as it began."""

    # The session as it now is.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionRenameParams:
    """Give a session a name, or take its name away."""

    # Which.
    session: SessionId

    # The name. Null takes it away.
    name: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionRenameReturns:
    """Give a session a name, or take its name away."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionFileParams:
    """File a session in a folder, or take it out of its folder. A folder only
    groups: it changes nothing about what a session may do."""

    # Which.
    session: SessionId

    # The folder. Null takes it out.
    folder: FolderId | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionFileReturns:
    """File a session in a folder, or take it out of its folder. A folder only
    groups: it changes nothing about what a session may do."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionExportParams:
    """Write a session's saved data to a folder on this Mac. Nothing leaves the Mac."""

    # Which.
    session: SessionId

    # The folder to write in, chosen by the owner in a file panel.
    to: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionExportReturns:
    """Write a session's saved data to a folder on this Mac. Nothing leaves the Mac."""

    # What was written.
    path: str

    # How many events it holds.
    events: int

    # Its size.
    bytes: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDeleteParams:
    """Delete a session. It is kept for 30 days, and `deleted.bring_back` puts it
    back whole. It takes power from nobody, so it is a press on a control that says
    so."""

    # Which.
    session: SessionId

    # The session's `newest_pos` as the owner saw it. A session that has moved on since
    # is not deleted.
    expect: Pos

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionDeleteReturns:
    """Delete a session. It is kept for 30 days, and `deleted.bring_back` puts it
    back whole. It takes power from nobody, so it is a press on a control that says
    so."""

    # How many events it held.
    events: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceResumeParams:
    """Leave safe mode. The owner has seen what waits (`session.waiting`); the
    messages named in `set_aside` are taken back and the rest run."""

    # Waiting messages not to run.
    set_aside: tuple[ItemId, ...]

    # Every waiting message the owner was shown. If another has arrived since, nothing
    # runs and the list is shown again.
    seen: tuple[ItemId, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceResumeReturns:
    """Leave safe mode. The owner has seen what waits (`session.waiting`); the
    messages named in `set_aside` are taken back and the rest run."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeStartParams:
    """Start a coding session on one repository or several, in a new copy, with its
    first message."""

    # The repositories, each by its name from `repo.list`, or by the name the settings
    # give it. With several, the copy holds each one in a folder of its own.
    repos: tuple[str, ...]

    # The branch or commit to start from, for one repository. Left out: the default
    # branch, which several always start from.
    base: str | None = None

    # The first message.
    text: str

    # Its permission mode.
    mode: PermissionMode | None = None

    # A skill the owner picked for this message.
    skill: SkillName | None = None

    # The ids of the images to send with it, in order, each as `image.add` gave it in
    # `image.blob.id`.
    images: tuple[str, ...] | None = None

    # The ids of the files to send with it, in order, each as `file.add` gave it in
    # `file.blob.id`.
    files: tuple[str, ...] | None = None

    # The things to link in it, in order, each by its link, `lamplighter://<kind>/<id>`:
    # a chat, a saved fact or a job. The model is told what each says now. One that is
    # not there any more is `no_such`. One that is kept on this Mac, in a session whose
    # model isn't on it, needs `send_out`.
    links: tuple[str, ...] | None = None

    # The name in the settings of the model that answers it, as `session.set_model` sets
    # one. Left out: the main model.
    model: str | None = None

    # How much its model thinks. Left out: the owner's default.
    thinking: Thinking | None = None

    # How long its answers are. Left out: the owner's default.
    answers: AnswerStyle | None = None

    # The owner's yes to send what the message links to a model that isn't on this Mac.
    # Left out, one that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeStartReturns:
    """Start a coding session on one repository or several, in a new copy, with its
    first message."""

    # The new session.
    session: Session

    # The saved message.
    message: ItemId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeReviewParams:
    """Start a review of one pull request, or of a branch against a base. It needs no
    message."""

    # The repository's name.
    repo: str

    # The pull request's number.
    pull: int | None = None

    # Or: the base to compare the branch with.
    base: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeReviewReturns:
    """Start a review of one pull request, or of a branch against a base. It needs no
    message."""

    # The new session.
    session: Session

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeCarryOnParams:
    """Start a new coding session in a copy from before."""

    # The copy.
    workspace: WorkspaceId

    # The first message.
    text: str

    # The owner's yes to send all that is in the copy to a model that isn't on this Mac.
    # Left out, one that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CodeCarryOnReturns:
    """Start a new coding session in a copy from before."""

    # The new session.
    session: Session

    # The saved message.
    message: ItemId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyListParams:
    """The working copies, each with the session that holds it."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyListReturns:
    """The working copies, each with the session that holds it."""

    # Newest first.
    copies: tuple[Copy, ...]

    # False in safe mode and while the service is still reading the runs a kill left
    # open: `held_by` is then not known, and no copy can be discarded.
    holders_known: bool

    # The mark of the `copies` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyChangesParams:
    """A copy's change against its base: each file, and the change's text."""

    # Which.
    workspace: WorkspaceId


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyChangesReturns:
    """A copy's change against its base: each file, and the change's text."""

    # The copy.
    copy: Copy

    # The commit the change is read at. `copy.discard` passes it back.
    commit: str | None = None

    # Each changed path.
    files: tuple[ChangedFile, ...]

    # Lines added in all.
    added: int

    # Lines removed in all.
    removed: int

    # The change as a diff. It is cut when long; the whole is a blob.
    text: MarkedText

    # Why the change could not be read, when it could not.
    problem: MarkedText | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyDiscardParams:
    """Discard a copy and everything in it that was not pushed. The owner sees what
    is removed and types the copy's name again; the service compares the name. It
    cannot be undone. It is refused in safe mode, as today, because the service has
    not read which runs hold which copy."""

    # Which.
    workspace: WorkspaceId

    # The commit the owner was shown. A copy that has moved on is not discarded.
    commit: str | None = None

    # The copy's name as the owner typed it.
    name_typed: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CopyDiscardReturns:
    """Discard a copy and everything in it that was not pushed. The owner sees what
    is removed and types the copy's name again; the service compares the name. It
    cannot be undone. It is refused in safe mode, as today, because the service has
    not read which runs hold which copy."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RepoListParams:
    """The repositories the owner's GitHub account lets Lamplighter reach, the one
    changed last first. GitHub is asked at each read, so one picked for the sign-in
    since shows."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class RepoListReturns:
    """The repositories the owner's GitHub account lets Lamplighter reach, the one
    changed last first. GitHub is asked at each read, so one picked for the sign-in
    since shows."""

    # Whether GitHub is connected. When it is not, there are no repositories.
    connected: bool

    # The repositories.
    repos: tuple[Repo, ...]

    # Why the list could not be read, when it could not, or why no chat can work in a
    # repository now.
    problem: MarkedText | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorListParams:
    """The connector servers and whether each can be used."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorListReturns:
    """The connector servers and whether each can be used."""

    # The connectors.
    connectors: tuple[Connector, ...]

    # The accounts Lamplighter knows how to connect to, in the order to show them.
    offered: tuple[OfferedConnector, ...] | None = None

    # The mark of the `connectors` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorGetParams:
    """One connector tool by tool, with every line that is new or changed since the
    copy the owner approved."""

    # Which.
    server: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorGetReturns:
    """One connector tool by tool, with every line that is new or changed since the
    copy the owner approved."""

    # The connector.
    connector: Connector

    # Its tools.
    tools: tuple[ConnectorTool, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorAddParams:
    """Add an account of an app Lamplighter offers. It is used by no run until the
    owner signs in and approves its tools. One added before that was never signed in
    to or approved is given again, so a repeat adds no second one."""

    # Which app, from `connector.list`'s `offered`.
    service: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorAddReturns:
    """Add an account of an app Lamplighter offers. It is used by no run until the
    owner signs in and approves its tools. One added before that was never signed in
    to or approved is given again, so a repeat adds no second one."""

    # The new account's id.
    server: str

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorApproveParams:
    """Approve a connector's tools exactly as they were shown. The connector is used
    from the next run, with no restart. A chat that asked for the app carries on by
    itself."""

    # Which.
    server: str

    # The tools as the owner saw them.
    tools_hash: Hash

    # The owner's answers. A tool that is left out stays as it is, and one that is new
    # since an earlier approval is never used.
    answers: tuple[ToolAnswer, ...] | None = None

    # What the owner calls the account. Left out, it keeps the name `connector.get`
    # showed.
    name: str | None = None

    # The job whose ask for the app this answers. It gets each tool of the account that
    # is not answered with never, and then runs once, now.
    job: JobId | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorApproveReturns:
    """Approve a connector's tools exactly as they were shown. The connector is used
    from the next run, with no restart. A chat that asked for the app carries on by
    itself."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorSetAnswersParams:
    """Say what a run may do with tools of an account: use them without asking, use
    them after asking, or never use them."""

    # Which account.
    server: str

    # The answers. A tool that is left out stays as it is.
    answers: tuple[ToolAnswer, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorSetAnswersReturns:
    """Say what a run may do with tools of an account: use them without asking, use
    them after asking, or never use them."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorChangeParams:
    """Change what an account is called, how it is marked, when it is used, or make
    it the app's main one. The main account is one that is used when it fits: when it
    stops being so, the oldest that is takes its place."""

    # Which account.
    server: str

    # What to call it. No two accounts of one app have the same name.
    name: str | None = None

    # When it is used.
    use: AccountUse | None = None

    # True makes it the app's main account.
    main: bool | None = None

    # The picture that marks it.
    symbol: AccountSymbol | None = None

    # The colour of its mark.
    colour: AccountColour | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorChangeReturns:
    """Change what an account is called, how it is marked, when it is used, or make
    it the app's main one. The main account is one that is used when it fits: when it
    stops being so, the oldest that is takes its place."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorCheckParams:
    """Check that a connector's sign-in works, by one harmless call to its server.
    Also call it after the owner has signed in, so that the service reads the new
    sign-in from the Keychain."""

    # Which.
    server: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorCheckReturns:
    """Check that a connector's sign-in works, by one harmless call to its server.
    Also call it after the owner has signed in, so that the service reads the new
    sign-in from the Keychain."""

    # The connector as it now stands.
    connector: Connector

    # What the check found.
    line: MarkedText

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorSignOutParams:
    """Sign a connector out. Its sign-in is removed from the Keychain."""

    # Which.
    server: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorSignOutReturns:
    """Sign a connector out. Its sign-in is removed from the Keychain."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorRemoveParams:
    """Disconnect a connector: it is signed out, its approval is dropped, and it
    leaves the list. Its file is set aside, not deleted."""

    # Which.
    server: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectorRemoveReturns:
    """Disconnect a connector: it is signed out, its approval is dropped, and it
    leaves the list. Its file is set aside, not deleted."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteListParams:
    """The web sites the browser may read, and which are signed in."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteListReturns:
    """The web sites the browser may read, and which are signed in."""

    # The sites.
    sites: tuple[Site, ...]

    # The mark of the `sites` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteSignOutParams:
    """Remove a site's saved sign-in."""

    # Which.
    host: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteSignOutReturns:
    """Remove a site's saved sign-in."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteTookSignInParams:
    """Say that the owner has just signed in to a site in the sign-in window, so that
    the service reads the saved sign-in again."""

    # Which.
    host: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SiteTookSignInReturns:
    """Say that the owner has just signed in to a site in the sign-in window, so that
    the service reads the saved sign-in again."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedListParams:
    """Everything deleted that can come back, the newest first. After 30 days a thing
    is emptied and is here no more."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedListReturns:
    """Everything deleted that can come back, the newest first. After 30 days a thing
    is emptied and is here no more."""

    # The things.
    things: tuple[DeletedThing, ...]

    # The mark of the `deleted` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedBringBackParams:
    """Put a deleted thing back where it was, with its id and everything it held. A
    chat whose folder is gone comes back in no folder. A job comes back on or paused,
    as it was, and the times it missed are not made up for."""

    # What it is.
    thing_kind: DeletedKind

    # Which.
    id: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedBringBackReturns:
    """Put a deleted thing back where it was, with its id and everything it held. A
    chat whose folder is gone comes back in no folder. A job comes back on or paused,
    as it was, and the times it missed are not made up for."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedEmptyParams:
    """Empty everything in the list now. It cannot be undone. A list that changed
    since the owner saw it is not emptied."""

    # The `rev` of the list as the owner saw it.
    expect: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DeletedEmptyReturns:
    """Empty everything in the list now. It cannot be undone. A list that changed
    since the owner saw it is not emptied."""

    # How many things were emptied.
    emptied: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordEventsParams:
    """Events of the log as saved, in order."""

    # Only this session's.
    session: SessionId | None = None

    # Only this run's.
    run: RunId | None = None

    # Only events after this place.
    after: Pos | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordEventsReturns:
    """Events of the log as saved, in order."""

    # In `pos` order.
    events: tuple[SavedEvent, ...]

    # Whether there are more after the last one given.
    more: bool

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordSentParams:
    """The exact text a model was sent at one step, built from the event log as
    saved, with what trimming removed. The text of a chat kept on this Mac is shown
    too: this page never leaves the Mac."""

    # The run.
    run: RunId

    # Which model call of the run, from 1.
    step: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordSentReturns:
    """The exact text a model was sent at one step, built from the event log as
    saved, with what trimming removed. The text of a chat kept on this Mac is shown
    too: this page never leaves the Mac."""

    # The model it was sent to.
    model: str

    # What was sent, in order.
    parts: tuple[SentPart, ...]

    # The tools offered.
    tools: tuple[str, ...]

    # What was cut from the conversation before this call, one line a cut.
    removed: tuple[MarkedText, ...]

    # The config in use.
    config: ConfigId

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordDecisionsParams:
    """The safety record: every allow, ask and deny with its rule, every question
    with how it ended, what the detector flagged, and every change of a mode."""

    # From this moment.
    from_: Time | None = None

    # Up to this moment.
    to: Time | None = None

    # Only this rule's.
    rule: str | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordDecisionsReturns:
    """The safety record: every allow, ask and deny with its rule, every question
    with how it ended, what the detector flagged, and every change of a mode."""

    # The page, newest first.
    rows: tuple[DecisionRow, ...]

    # How many decisions each rule made in the period.
    by_rule: Mapping[str, int]

    # How many questions ended each way.
    by_ending: Mapping[str, int]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordTraceParams:
    """The address of one run's trace, or of one call in it, in the trace viewer on
    this Mac. The app opens it; it draws no trace itself."""

    # Which.
    run: RunId

    # Which model call of the run, from 1, to open that call. Not with `item`.
    step: int | None = None

    # The tool call's `StepItem`, to open that call. Not with `step`.
    item: ItemId | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordTraceReturns:
    """The address of one run's trace, or of one call in it, in the trace viewer on
    this Mac. The app opens it; it draws no trace itself."""

    # The address, always on 127.0.0.1. Null when there is none.
    address: str | None = None

    # Why there is none: traces are off, the viewer is down, or what was asked for is
    # not sent yet or was deleted in the viewer.
    why_not: MarkedText | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTraceParams:
    """The address of the page that shows a whole chat in the trace viewer on this
    Mac: every turn of it, with its helpers' work. The app opens it; it draws no
    trace itself."""

    # Which chat, or which run of a job.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class SessionTraceReturns:
    """The address of the page that shows a whole chat in the trace viewer on this
    Mac: every turn of it, with its helpers' work. The app opens it; it draws no
    trace itself."""

    # The address, always on 127.0.0.1. Null when there is none.
    address: str | None = None

    # Why there is none: traces are off, the viewer is down, or nothing of the chat is
    # sent yet, or its newest turn was deleted in the viewer.
    why_not: MarkedText | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordDayParams:
    """The day's report: one UTC day counted from the log."""

    # The UTC day.
    day: Day


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordDayReturns:
    """The day's report: one UTC day counted from the log."""

    # One row a model.
    models: tuple[ModelDay, ...]

    # The day's runs.
    runs: tuple[Run, ...]

    # Verdicts by outcome.
    checks: Mapping[str, int]

    # Model calls with no saved reply. The provider may have billed them. They are in no
    # sum.
    no_reply_calls: int

    # The report as the harness words it, line by line.
    lines: tuple[MarkedText, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MachineryGetParams:
    """How the machinery ran: the cache's share, speed per model, runs ended for
    repeating themselves, cuts of older text, the store's sizes and the programs
    launchd runs."""

    # How many days back. Left out: 7.
    days: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MachineryGetReturns:
    """How the machinery ran: the cache's share, speed per model, runs ended for
    repeating themselves, cuts of older text, the store's sizes and the programs
    launchd runs."""

    # The share of sent tokens read from the provider's cache, in parts per million.
    cache_ppm: int | None = None

    # Totals a model over the period.
    models: tuple[ModelDay, ...]

    # Runs ended for repeating themselves.
    repeats: int

    # Times older text was cut or summarised.
    cuts: int

    # The model on this Mac: the wait for its first word now.
    first_word_seconds: float | None = None

    # The same when it was first measured. New to build.
    first_word_seconds_at_first: float | None = None

    # The store's sizes.
    sizes: tuple[StoreSize, ...]

    # The programs launchd runs.
    agents: tuple[Agent, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordCompareParams:
    """Find the first step where two runs differ, and what differs between their
    configs."""

    # One run.
    first: RunId

    # The other.
    second: RunId


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordCompareReturns:
    """Find the first step where two runs differ, and what differs between their
    configs."""

    # Where they differ.
    difference: RunDifference

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordFirstFailureParams:
    """Find the first stored config at which a job's check began to fail, from its
    saved runs."""

    # Which.
    job: JobId


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordFirstFailureReturns:
    """Find the first stored config at which a job's check began to fail, from its
    saved runs."""

    # The first config under which its check failed. Null when it never failed.
    config: ConfigId | None = None

    # The last config under which it passed.
    before: ConfigId | None = None

    # The first run that failed.
    failed_run: RunId | None = None

    # The last run that passed.
    passed_run: RunId | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RerunAskAgainParams:
    """Send one saved request to the model again and show what it answers. One call,
    and no tool is run."""

    # The run.
    run: RunId

    # Which model call of the run, from 1.
    step: int

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RerunAskAgainReturns:
    """Send one saved request to the model again and show what it answers. One call,
    and no tool is run."""

    # The call.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RerunFromStepParams:
    """Run again from one step, as a rehearsal: it reads the web and accounts, and
    every change is refused. It never runs on the trial copy, which would move data
    between stores."""

    # The run.
    run: RunId

    # The model call to start again from.
    step: int

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RerunFromStepReturns:
    """Run again from one step, as a rehearsal: it reads the web and accounts, and
    every change is refused. It never runs on the trial copy, which would move data
    between stores."""

    # The rehearsal.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestKillParams:
    """Start a short run of the kill tests on the trial copy: the service is killed
    at each write and must carry on with nothing lost and nothing done twice."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestKillReturns:
    """Start a short run of the kill tests on the trial copy: the service is killed
    at each write and must carry on with nothing lost and nothing done twice."""

    # The run.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestPointsParams:
    """The connection points: each thing the core calls, with the part that fills it
    now."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestPointsReturns:
    """The connection points: each thing the core calls, with the part that fills it
    now."""

    # The points.
    points: tuple[ConnectionPoint, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestPartParams:
    """Run a connection point's tests against the owner's own part, and say which
    promise it breaks. It runs on the trial copy."""

    # The connection point.
    point: str

    # The owner's part: the path of its Python module, chosen in a file panel.
    part: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SelftestPartReturns:
    """Run a connection point's tests against the owner's own part, and say which
    promise it breaks. It runs on the trial copy."""

    # The run.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolderListParams:
    """The folders opened, by path."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolderListReturns:
    """The folders opened, by path."""

    # The folders.
    folders: tuple[DiskFolder, ...]

    # The mark of the `disk_folders` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolderCloseParams:
    """Close a folder, with each open folder it lies in and each open one inside it,
    so nothing in it can be reached. It is closed for the next step of a run that is
    going, too. Nothing in the folder changes, and what was changed there can be
    undone again once it is open to change."""

    # Its whole path, as the list gives it.
    path: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskFolderCloseReturns:
    """Close a folder, with each open folder it lies in and each open one inside it,
    so nothing in it can be reached. It is closed for the next step of a run that is
    going, too. Nothing in the folder changes, and what was changed there can be
    undone again once it is open to change."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentTypeParams:
    """Save what was typed into a document in the app as its next version, all of it
    or none."""

    # Which.
    artifact: ArtifactId

    # The version it was typed into. Changes to other parts since then don't matter.
    version: int

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # What was typed, at most once for each part or cell.
    typed: tuple[DocumentTyped, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentTypeReturns:
    """Save what was typed into a document in the app as its next version, all of it
    or none."""

    # The version that holds it. The one it was typed into, when it changes nothing.
    version: int

    # The ids of the new parts, one for each `add`, in the order given.
    added: tuple[str, ...]

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderListParams:
    """The folders, in the owner's order."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderListReturns:
    """The folders, in the owner's order."""

    # The folders.
    folders: tuple[Folder, ...]

    # The mark of the `folders` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderCreateParams:
    """Make a folder."""

    # Its name.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderCreateReturns:
    """Make a folder."""

    # The new folder.
    folder: Folder

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderRenameParams:
    """Rename a folder."""

    # Which.
    folder: FolderId

    # The new name.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderRenameReturns:
    """Rename a folder."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderRemoveParams:
    """Delete a folder. Its sessions are kept and no longer filed. It is kept for 30
    days, and `deleted.bring_back` puts it back with the sessions it held."""

    # Which.
    folder: FolderId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class FolderRemoveReturns:
    """Delete a folder. Its sessions are kept and no longer filed. It is kept for 30
    days, and `deleted.bring_back` puts it back with the sessions it held."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateListParams:
    """The candidates: the one in rollout first, then the suggested, then the ended."""

    # Also the withdrawn and the reverted.
    ended: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateListReturns:
    """The candidates: the one in rollout first, then the suggested, then the ended."""

    # The candidates.
    candidates: tuple[Candidate, ...]

    # The mark of the `improvement` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateGetParams:
    """One candidate with all its evidence, shown before anything is done: the change
    in full, each gate decision, and each stage's report."""

    # Which.
    candidate: ConfigId


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateGetReturns:
    """One candidate with all its evidence, shown before anything is done: the change
    in full, each gate decision, and each stage's report."""

    # The candidate.
    candidate: Candidate

    # The text it replaces. Null for something new.
    before: MarkedText | None = None

    # The text it puts in.
    after: MarkedText

    # The gate's decisions.
    gate: tuple[GateDecision, ...]

    # Each stage's report, oldest first.
    reports: tuple[StageReport, ...]

    # Every move of its stage, with who approved it.
    moves: tuple[Move, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateTryParams:
    """Start a candidate's trial: the gate on both sets of tasks, then its rollout.
    It spends from the loop's monthly limits."""

    # Which.
    candidate: ConfigId

    # The candidate as the owner saw it.
    candidate_rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateTryReturns:
    """Start a candidate's trial: the gate on both sets of tasks, then its rollout.
    It spends from the loop's monthly limits."""

    # The gate's run.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidatePromoteParams:
    """Put a candidate in use. `not_measured` puts one in use without its trial: a
    separate, named choice whose challenge says "Not measured"."""

    # Which.
    candidate: ConfigId

    # The candidate as the owner saw it, evidence and all.
    candidate_rev: Rev

    # True to skip the trial.
    not_measured: bool

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidatePromoteReturns:
    """Put a candidate in use. `not_measured` puts one in use without its trial: a
    separate, named choice whose challenge says "Not measured"."""

    # The config now in use.
    active: ConfigId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateWithdrawParams:
    """Put a candidate away: one that waits for its trial, or the one in its rollout,
    which stops its wait too. It takes power away, so it is a press."""

    # Which.
    candidate: ConfigId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CandidateWithdrawReturns:
    """Put a candidate away: one that waits for its trial, or the one in its rollout,
    which stops its wait too. It takes power away, so it is a press."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementGetParams:
    """The loop at a glance: the config in use, the candidate in rollout, the limits,
    the wait and every move so far."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementGetReturns:
    """The loop at a glance: the config in use, the candidate in rollout, the limits,
    the wait and every move so far."""

    # The config in use.
    active: ConfigId | None = None

    # The config a going-back would put in use.
    go_back_to: ConfigId | None = None

    # The one candidate in rollout.
    in_rollout: Candidate | None = None

    # The monthly limits.
    limits: LoopLimits

    # The wait.
    wait: WaitRule

    # Every move, newest first.
    moves: tuple[Move, ...]

    # The mark of the `improvement` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementGoBackParams:
    """Go back to the version before the one in use. The one left is out of use for
    good."""

    # The version to go back to, as `improvement.get` named it.
    to: ConfigId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementGoBackReturns:
    """Go back to the version before the one in use. The one left is out of use for
    good."""

    # The config now in use.
    active: ConfigId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementSetParams:
    """Change the loop's own settings: the wait, the monthly limits, and running
    trials only while idle and on power."""

    # Switch the wait on or off.
    wait_on: bool | None = None

    # The month's limit in dollars.
    month_cost: Money | None = None

    # The month's limit on machine time.
    machine_hours: int | None = None

    # Run trials only while the Mac is on power and idle.
    only_idle_on_power: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ImprovementSetReturns:
    """Change the loop's own settings: the wait, the monthly limits, and running
    trials only while idle and on power."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigListParams:
    """The stored versions, newest use first, and how the owner's draft stands."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigListReturns:
    """The stored versions, newest use first, and how the owner's draft stands."""

    # The versions.
    configs: tuple[StoredConfig, ...]

    # Whether the owner's draft differs from the config in use.
    draft_differs: bool

    # Why the draft could not be put in use, when it could not.
    draft_problem: MarkedText | None = None

    # The hash of the draft as it stands.
    draft_hash: Hash | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigDiffParams:
    """The difference between two versions, part by part. `draft` names the owner's
    draft."""

    # A config id, or `draft`.
    from_: str

    # A config id, or `draft`.
    to: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigDiffReturns:
    """The difference between two versions, part by part. `draft` names the owner's
    draft."""

    # The parts that differ.
    parts: tuple[ConfigPart, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigUseDraftParams:
    """Store the owner's draft and put it in use. The record keeps that the owner did
    it by hand."""

    # The draft as the owner saw its difference.
    draft_hash: Hash

    # The owner's note for the record.
    reason: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ConfigUseDraftReturns:
    """Store the owner's draft and put it in use. The record keeps that the owner did
    it by hand."""

    # The config now in use.
    active: ConfigId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentListParams:
    """The book of experiments, newest first."""

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentListReturns:
    """The book of experiments, newest first."""

    # The page.
    experiments: tuple[Experiment, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentGetParams:
    """One experiment in full: every row the book has for it, and each task that
    changed."""

    # Which.
    experiment: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ExperimentGetReturns:
    """One experiment in full: every row the book has for it, and each task that
    changed."""

    # The experiment.
    experiment: Experiment

    # The book's rows for it, as saved, for the Developer page.
    rows: tuple[JsonValue, ...]

    # Each task whose result changed.
    changed_tasks: tuple[ChangedTask, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ActivityBoardParams:
    """The five columns of Activity, read at one moment so that they agree. A card is
    never moved by a client: the record moves it."""

    # The owner's day to show.
    day: Day


@dataclass(frozen=True, slots=True, kw_only=True)
class ActivityBoardReturns:
    """The five columns of Activity, read at one moment so that they agree. A card is
    never moved by a client: the record moves it."""

    # Each job's next time, soonest first, however far off, with any time the owner
    # skipped before it. It is the time the job's own `next_due` gives. It is about now,
    # whatever the day asked: a client shows it only on today.
    up_next: tuple[DueTime, ...]

    # What is running now.
    running: tuple[Working, ...]

    # What needs the owner, questions first.
    needs_you: tuple[AttentionEntry, ...]

    # Runs of the day whose check passed. A run that failed, was stopped or could not be
    # checked is never in here.
    done: tuple[Run, ...]

    # Each time a job was due and did not run, with the reason.
    did_not_run: tuple[Occurrence, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobListParams:
    """The jobs in force, and any draft not yet saved."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class JobListReturns:
    """The jobs in force, and any draft not yet saved."""

    # The job set up first comes first.
    jobs: tuple[Job, ...]

    # Drafts the owner has not confirmed yet.
    drafts: tuple[JobDraft, ...]

    # The mark of the `jobs` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobGetParams:
    """One job."""

    # Which.
    job: JobId


@dataclass(frozen=True, slots=True, kw_only=True)
class JobGetReturns:
    """One job."""

    # The job.
    job: Job

    # Its next few due times.
    upcoming: tuple[DueTime, ...]

    # For a paused job: what turning it back on would do. Null for a job that is on.
    if_resumed: ResumeFacts | None = None

    # The page or sheet it keeps up to date. Null for a job that keeps none, and once
    # that is deleted.
    kept: ListedArtifact | None = None

    # The last change of how it is set up, which `job.put_back` takes back. Null when
    # nothing of it was changed since it was made.
    last_change: JobLastChange | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobNewestParams:
    """What each job last came to: the newest of its times that is over and was not
    skipped, for a page that shows every job once. A job with no such time has none
    here. A run the owner marked seen says so in its `seen`."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class JobNewestReturns:
    """What each job last came to: the newest of its times that is over and was not
    skipped, for a page that shows every job once. A job with no such time has none
    here. A run the owner marked seen says so in its `seen`."""

    # At most one for each job, in the order of `job.list`.
    occurrences: tuple[Occurrence, ...]

    # The run of each of them that had one.
    runs: tuple[Run, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRunsParams:
    """Occurrences from the run ledger, newest first: one row for every time a job
    was due, whether or not it ran."""

    # Only this job's.
    job: JobId | None = None

    # Only these states.
    states: tuple[OccurrenceState, ...] | None = None

    # Due at or after this.
    from_: Time | None = None

    # Due before this.
    to: Time | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRunsReturns:
    """Occurrences from the run ledger, newest first: one row for every time a job
    was due, whether or not it ran."""

    # The page.
    occurrences: tuple[Occurrence, ...]

    # The last run of each occurrence that ran.
    runs: tuple[Run, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The mark of the `job_runs` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDayParams:
    """One day, hour by hour: what was due and how it went, what is running, and what
    is still to come."""

    # The owner's day.
    day: Day


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDayReturns:
    """One day, hour by hour: what was due and how it went, what is running, and what
    is still to come."""

    # Every occurrence due on the day.
    occurrences: tuple[Occurrence, ...]

    # What is still due on the day.
    upcoming: tuple[DueTime, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseParams:
    """What a job's runs used, added up, so that limits can be fitted to them."""

    # Which.
    job: JobId

    # How many of its newest runs to add up.
    runs: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseReturns:
    """What a job's runs used, added up, so that limits can be fitted to them."""

    # How many runs were added up.
    counted: int

    # The most any one run used.
    most: RunUse

    # What the middle run used.
    typical: RunUse

    # Runs whose cost has no price and is in no sum.
    unpriced: int

    # First looks taken.
    first_looks: int

    # Occurrences skipped because nothing was new.
    nothing_new: int

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRunNowParams:
    """Run a job now, once, beside its schedule. It is a new row in the run ledger
    and counts towards the day's limits."""

    # Which.
    job: JobId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRunNowReturns:
    """Run a job now, once, beside its schedule. It is a new row in the run ledger
    and counts towards the day's limits."""

    # The new occurrence.
    occurrence: Occurrence

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobSkipParams:
    """Skip one due time of a job. The ledger records it as skipped by the owner."""

    # Which.
    job: JobId

    # The due time to skip, as shown.
    at: Time

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobSkipReturns:
    """Skip one due time of a job. The ledger records it as skipped by the owner."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseAccountParams:
    """Give a job an account that is connected already, for an app its run asked for.
    The job gets each of its tools that is not answered with never, and then runs
    once, now."""

    # Which.
    job: JobId

    # The account, by its connector's name.
    server: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseAccountReturns:
    """Give a job an account that is connected already, for an app its run asked for.
    The job gets each of its tools that is not answered with never, and then runs
    once, now."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobGoWithoutParams:
    """Have a job go on without an app its run asked for. Its runs are told so, and
    it asks for that app no more. It gives the job nothing, so it is a press."""

    # Which.
    job: JobId

    # The app, by its name in the code.
    service: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobGoWithoutReturns:
    """Have a job go on without an app its run asked for. Its runs are told so, and
    it asks for that app no more. It gives the job nothing, so it is a press."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobPauseParams:
    """Pause a job. It takes power away, so it is a press."""

    # Which.
    job: JobId

    # The local day it goes on again by itself, as 2027-01-04. Left out, it stays
    # paused.
    until: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobPauseReturns:
    """Pause a job. It takes power away, so it is a press."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobEndParams:
    """End a job. It starts no more, and its runs and all it made stay. It takes
    power away, so it is a press."""

    # Which.
    job: JobId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobEndReturns:
    """End a job. It starts no more, and its runs and all it made stay. It takes
    power away, so it is a press."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobKeepOnParams:
    """Keep a job going after a run said that it is over. The same words are not
    brought up again. It gives the job no power, so it is a press."""

    # Which.
    job: JobId

    # The words that end the job, as its run said that they hold. When the job ends by
    # other words since, nothing is saved.
    words: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobKeepOnReturns:
    """Keep a job going after a run said that it is over. The same words are not
    brought up again. It gives the job no power, so it is a press."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseModelParams:
    """Give a job the model its runs answer with, from the next one on. A run going
    on keeps the one it has."""

    # Which.
    job: JobId

    # A model of the settings, by its name. An empty text for the main one.
    model: str

    # The owner's yes to send what the job has read and written so far to a model that
    # isn't on this Mac. Left out, a change that needs it is refused as `goes_out`.
    send_out: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUseModelReturns:
    """Give a job the model its runs answer with, from the next one on. A run going
    on keeps the one it has."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobPutBackParams:
    """Put a job back as it was before its last change. That is a change too, so
    doing it again puts the newer setup back. Whether the job is paused or over stays
    as it is."""

    # Which.
    job: JobId

    # The job as the owner saw it.
    job_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobPutBackReturns:
    """Put a job back as it was before its last change. That is a change too, so
    doing it again puts the newer setup back. Whether the job is paused or over stays
    as it is."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobArrangeParams:
    """Lay out a job's page: where each part stands, and what it is called."""

    # Which.
    job: JobId

    # The job as the owner saw it.
    job_hash: Hash

    # The whole layout. Null for the one a new job has.
    layout: JobLayout | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobArrangeReturns:
    """Lay out a job's page: where each part stands, and what it is called."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUntellParams:
    """Take back one thing the owner told a job after its brief. `job.put_back` tells
    it again."""

    # Which.
    job: JobId

    # The job as the owner saw it.
    job_hash: Hash

    # The line of `told`, from 1. Line 0 is the brief, which a job can't be without.
    line: int

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobUntellReturns:
    """Take back one thing the owner told a job after its brief. `job.put_back` tells
    it again."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobResumeParams:
    """Turn a job that is paused or has ended back on."""

    # Which.
    job: JobId

    # The job as the owner saw it.
    job_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobResumeReturns:
    """Turn a job that is paused or has ended back on."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobWatchAgainParams:
    """Turn a check that is paused or has ended back on. A check only reads and tells
    the owner, so it is a press. Any other job takes `job.resume`."""

    # Which.
    job: JobId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobWatchAgainReturns:
    """Turn a check that is paused or has ended back on. A check only reads and tells
    the owner, so it is a press. Any other job takes `job.resume`."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRemoveParams:
    """Delete a job. It can be brought back for 30 days, with `deleted.bring_back`.
    Its past runs stay in the record, and its id is never used again."""

    # Which.
    job: JobId

    # Delete the page or sheet it keeps up to date too. That can be brought back for 30
    # days as well, and comes back with the job.
    with_page: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRemoveReturns:
    """Delete a job. It can be brought back for 30 days, with `deleted.bring_back`.
    Its past runs stay in the record, and its id is never used again."""

    # True when the page was to go too and couldn't. It is as it was, and the job is
    # deleted.
    page_stays: bool | None = None

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDraftParams:
    """Draft a new job or a change to one from a form. The service drafts the check
    and tries it on planted cases, which takes a while, so this starts an operation.
    A change that leaves the job's words alone keeps the job's check, unless the form
    asks for a new one, and its draft is ready at once. Nothing is in force until the
    draft is saved."""

    # The form.
    form: JobForm

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDraftReturns:
    """Draft a new job or a change to one from a form. The service drafts the check
    and tries it on planted cases, which takes a while, so this starts an operation.
    A change that leaves the job's words alone keeps the job's check, unless the form
    asks for a new one, and its draft is ready at once. Nothing is in force until the
    draft is saved."""

    # The drafting.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobSaveParams:
    """Put a draft in force, exactly as it was shown. A job cannot be saved without a
    check."""

    # The draft.
    draft: str

    # The draft as the owner saw it.
    draft_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobSaveReturns:
    """Put a draft in force, exactly as it was shown. A job cannot be saved without a
    check."""

    # The job now in force.
    job: Job

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDiscardDraftParams:
    """Throw a draft away."""

    # The draft.
    draft: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobDiscardDraftReturns:
    """Throw a draft away."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckGetParams:
    """One check, with what its last try caught."""

    # Which.
    check: str


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckGetReturns:
    """One check, with what its last try caught."""

    # The check.
    check: Check

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckTryParams:
    """Try a check on its planted cases again. It changes what the check counts as,
    never the check."""

    # Which.
    check: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckTryReturns:
    """Try a check on its planted cases again. It changes what the check counts as,
    never the check."""

    # The try.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditSampleParams:
    """The week's fixed sample of 10 runs that passed, and the rates from every label
    so far."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditSampleReturns:
    """The week's fixed sample of 10 runs that passed, and the rates from every label
    so far."""

    # The week the sample is for.
    week_of: Day

    # The sample.
    runs: tuple[AuditRun, ...]

    # One row a check.
    rates: tuple[AuditRate, ...]

    # For each reason a pass was marked worth a second look, how often such passes were
    # wrong, and the same for passes with no mark. New to build.
    second_look: tuple[SecondLookRate, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditLabelParams:
    """Label a run right or wrong. A label is given once and never changed. Labelling
    a run that could not be checked also takes it out of what needs the owner."""

    # Which.
    run: RunId

    # `right` or `wrong`.
    label: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditLabelReturns:
    """Label a run right or wrong. A label is given once and never changed. Labelling
    a run that could not be checked also takes it out of what needs the owner."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRehearseParams:
    """Rehearse a job once. It reads the web and the job's accounts as the job would,
    and every change is refused. It uses a model and counts towards the day's limits."""

    # Which.
    job: JobId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class JobRehearseReturns:
    """Rehearse a job once. It reads the web and the job's accounts as the job would,
    and every change is refused. It uses a model and counts towards the day's limits."""

    # The rehearsal.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretListParams:
    """The secrets by name, and whether each is set."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretListReturns:
    """The secrets by name, and whether each is set."""

    # The secrets.
    secrets: tuple[Secret, ...]

    # The mark of the `secrets` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretTookParams:
    """Say that a secret was just put in the Keychain or taken out of it, by name.
    The service reads it again and checks it. The value is not in this call."""

    # The secret's name.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretTookReturns:
    """Say that a secret was just put in the Keychain or taken out of it, by name.
    The service reads it again and checks it. The value is not in this call."""

    # The secret as it now stands.
    secret: Secret

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretScanParams:
    """Scan saved data for any form of a secret. The scan is a net: it can miss a
    form it does not know."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SecretScanReturns:
    """Scan saved data for any form of a secret. The scan is a net: it can miss a
    form it does not know."""

    # The scan.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyListParams:
    """The enrolled keys, the anchors this service takes, and which proofs it takes
    now."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyListReturns:
    """The enrolled keys, the anchors this service takes, and which proofs it takes
    now."""

    # Every enrolled key.
    keys: tuple[SigningKey, ...]

    # The anchors this service takes a key from.
    anchors: tuple[KeyAnchor, ...]

    # The proofs it takes now, as in `link.hello`. With a key enrolled, only
    # `signature`.
    proofs: tuple[ProofKind, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyOfferParams:
    """Offer a public key for enrolment. Nothing is enrolled: the answer is a text
    the key must sign, to prove the app really holds it. This guards against a key in
    the anchor that nothing can sign with, which would lock the owner out. One try is
    open for a key at a time: a new offer of the same key replaces the old one."""

    # The public half of a key the app has just made, in base64.
    public_key: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyOfferReturns:
    """Offer a public key for enrolment. Nothing is enrolled: the answer is a text
    the key must sign, to prove the app really holds it. This guards against a key in
    the anchor that nothing can sign with, which would lock the owner out. One try is
    open for a key at a time: a new offer of the same key replaces the old one."""

    # The text to sign.
    enrolment: Enrolment

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyEnrollParams:
    """Take a key into use. The service checks two things: the signature over the
    enrolment text fits the offered key, and that key is in an anchor it takes. From
    then on it takes only `signature` for the stronger confirmation, and a saved
    notice says a key was enrolled. Every open `strong` question comes again on the
    stream with its new `accepts`, so no client is left offering a proof that is no
    longer taken."""

    # The try, from `key.offer`.
    enrolment: ChallengeId

    # The key's signature over the enrolment's text, in base64.
    signature: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyEnrollReturns:
    """Take a key into use. The service checks two things: the signature over the
    enrolment text fits the offered key, and that key is in an anchor it takes. From
    then on it takes only `signature` for the stronger confirmation, and a saved
    notice says a key was enrolled. Every open `strong` question comes again on the
    stream with its new `accepts`, so no client is left offering a proof that is no
    longer taken."""

    # The key, now enrolled.
    key: SigningKey

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyTookParams:
    """Tell the service the anchor changed, so that it reads it again. A key that is
    no longer in the anchor is dropped, with a saved notice. When the last key goes,
    the service takes `presence` again: going back is possible only through the
    anchor, so it takes what the anchor takes. Open `strong` questions come again on
    the stream with their new `accepts`."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class KeyTookReturns:
    """Tell the service the anchor changed, so that it reads it again. A key that is
    no longer in the anchor is dropped, with a saved notice. When the last key goes,
    the service takes `presence` again: going back is possible only through the
    anchor, so it takes what the anchor takes. Open `strong` questions come again on
    the stream with their new `accepts`."""

    # The enrolled keys now.
    keys: tuple[SigningKey, ...]

    # The proofs the service takes now.
    proofs: tuple[ProofKind, ...]

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkHelloParams:
    """The first call on every connection. Nothing else is answered before it. It
    settles the protocol version and says what this service can do."""

    # The major versions of the protocol the client speaks, newest first.
    protocols: tuple[int, ...]

    # Who is calling.
    client: ClientInfo


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkHelloReturns:
    """The first call on every connection. Nothing else is answered before it. It
    settles the protocol version and says what this service can do."""

    # The major version both sides will speak.
    protocol: int

    # The service's minor version. A higher one only adds.
    minor: int

    # The running service, the read-only reader, or a trial copy.
    role: LinkRole

    # The capabilities this service has. A client offers a feature only when its
    # capability is listed.
    capabilities: tuple[str, ...]

    # Sizes the client must keep to.
    limits: LinkLimits

    # The owner's own settings that every screen needs.
    owner: OwnerFacts

    # The proofs of presence this service takes. Once a key is enrolled, `presence` is
    # no longer listed.
    proofs: tuple[ProofKind, ...]

    # The revision of the service's code, as `run_started` saves it.
    code_revision: str


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusGetParams:
    """The service's status at one moment, and the mark of every collection."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusGetReturns:
    """The service's status at one moment, and the mark of every collection."""

    # The status.
    status: Status

    # The mark of each collection, by its name.
    revs: Mapping[str, Rev]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchOpenParams:
    """Start this connection's one stream. The answer is a snapshot. After it the
    service sends `watch.changes` for every saved change after the client's place,
    then `watch.caught_up`, then goes on with changes and signals as they happen."""

    # The last place the client has. Left out, the stream starts from now.
    after_pos: Pos | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchOpenReturns:
    """Start this connection's one stream. The answer is a snapshot. After it the
    service sends `watch.changes` for every saved change after the client's place,
    then `watch.caught_up`, then goes on with changes and signals as they happen."""

    # The newest place in the log as the snapshot was taken.
    head_pos: Pos

    # True when the service will not replay from `after_pos`. The client drops what it
    # holds and reads again.
    start_over: bool

    # The status now.
    status: Status

    # Every question open now.
    questions: tuple[Question, ...]

    # Everything that needs the owner now.
    attention: tuple[AttentionEntry, ...]

    # Every message that is saved and has not started a run.
    waiting: tuple[WaitingMessage, ...]

    # The mark of each collection, by its name.
    revs: Mapping[str, Rev]


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchCloseParams:
    """Stop the stream on this connection. Calls go on working."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchCloseReturns:
    """Stop the stream on this connection. Calls go on working."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationListParams:
    """The long pieces of work running now, and the ones that ended lately."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationListReturns:
    """The long pieces of work running now, and the ones that ended lately."""

    # Newest first.
    operations: tuple[Operation, ...]

    # The mark of the `operations` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationGetParams:
    """One piece of work, with its result once it has ended."""

    # Which.
    operation: OperationId


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationGetReturns:
    """One piece of work, with its result once it has ended."""

    # The operation.
    operation: Operation

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationCancelParams:
    """Stop a piece of work. What it has saved so far stays."""

    # Which.
    operation: OperationId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationCancelReturns:
    """Stop a piece of work. What it has saved so far stays."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkFindParams:
    """Find what the owner can link, as they type its name. With no words, what
    changed last."""

    # What they typed. Each word must start a word of the name. A link finds the one
    # thing it names.
    words: str

    # The session the message goes to, which is left out itself. Left out for a new one.
    session: SessionId | None = None

    # How many. Left out: 8.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkFindReturns:
    """Find what the owner can link, as they type its name. With no words, what
    changed last."""

    # The newest first.
    choices: tuple[LinkChoice, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkListParams:
    """What a session uses, and the sessions it is used in."""

    # Which.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkListReturns:
    """What a session uses, and the sessions it is used in."""

    # What its messages link, each thing once, the newest first. Messages of an earlier
    # version are left out.
    uses: tuple[LinkInUse, ...]

    # The sessions whose messages link it, each once, the newest first.
    used_in: tuple[LinkInUse, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLinksParams:
    """What an artifact was made in, where a page's rows are, the job that keeps it
    up to date, and what uses it. A deleted thing is left out and not counted. A
    page's sheet is left out too when it is kept on this Mac and the page is not,
    since the page then has no rows of it. `no_such` when no artifact has the id."""

    # Which.
    artifact: ArtifactId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactLinksReturns:
    """What an artifact was made in, where a page's rows are, the job that keeps it
    up to date, and what uses it. A deleted thing is left out and not counted. A
    page's sheet is left out too when it is kept on this Mac and the page is not,
    since the page then has no rows of it. `no_such` when no artifact has the id."""

    # Those it was made in first, then where its rows are, then the job that keeps it,
    # then what uses it, the newest first.
    links: tuple[ArtifactLink, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryListParams:
    """The facts, held ones first."""

    # Only these. Left out: active and held.
    statuses: tuple[MemoryStatus, ...] | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryListReturns:
    """The facts, held ones first."""

    # The page.
    facts: tuple[Fact, ...]

    # Facts not confirmed for 90 days, offered for another look.
    look_again: tuple[MemoryId, ...]

    # The facts in use that runs looked up last, the newest first, five at most. Every
    # page gives the same.
    looked_up: tuple[FactLookUp, ...]

    # A line for each file in the memory folder that could not be read.
    unreadable: tuple[str, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The mark of the `memory` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryGetParams:
    """One fact, where it came from, and the runs that had it."""

    # Which.
    memory: MemoryId


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryGetReturns:
    """One fact, where it came from, and the runs that had it."""

    # The fact.
    fact: Fact

    # The owner's message that holds the words the fact came from, in the chat it came
    # from. Null when no message holds them, and for a fact the owner typed as one.
    said_in: ItemId | None = None

    # Whether the chat it came from is there no more.
    chat_deleted: bool

    # For a fact that came after outside text, the outside text it came from.
    source: MarkedText | None = None

    # Runs that were given it at their start or looked it up, newest first.
    used_in: tuple[FactUse, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryAddParams:
    """Add a fact in the owner's own words, or change the words of one. It is used at
    once."""

    # The fact.
    text: str

    # What it is about.
    memory_type: MemoryType

    # The fact these are the new words of. It goes out of use in the same act.
    replaces: MemoryId | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryAddReturns:
    """Add a fact in the owner's own words, or change the words of one. It is used at
    once."""

    # The new fact, or the one in use that says it already.
    fact: Fact

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryDecideParams:
    """Keep or discard a held fact. One that is kept stays marked as having come
    after outside text."""

    # Which.
    memory: MemoryId

    # True keeps it, false discards it.
    keep: bool

    # The fact as the owner saw it.
    fact_rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryDecideReturns:
    """Keep or discard a held fact. One that is kept stays marked as having come
    after outside text."""

    # The fact as it now is.
    fact: Fact

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryConfirmParams:
    """Say a fact is still true. It sets when the fact was last confirmed."""

    # Which.
    memory: MemoryId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryConfirmReturns:
    """Say a fact is still true. It sets when the fact was last confirmed."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryUseInEveryChatParams:
    """Let every chat use a fact that is kept on this Mac, whatever its model. A
    shared fact it corrects goes out of use in the same act."""

    # The fact.
    memory: MemoryId

    # The mark of the fact as shown.
    fact_rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryUseInEveryChatReturns:
    """Let every chat use a fact that is kept on this Mac, whatever its model. A
    shared fact it corrects goes out of use in the same act."""

    # The fact as it now is.
    fact: Fact

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryForgetParams:
    """Forget a fact, or every fact that came from one session. It is no longer used.
    It is kept for 30 days, and `deleted.bring_back` puts it back in use. Then its
    words go, and its row stays, so the record of what shaped past replies stays
    true."""

    # The fact.
    memory: MemoryId | None = None

    # Or: every fact from this session.
    session: SessionId | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryForgetReturns:
    """Forget a fact, or every fact that came from one session. It is no longer used.
    It is kept for 30 days, and `deleted.bring_back` puts it back in use. Then its
    words go, and its row stays, so the record of what shaped past replies stays
    true."""

    # The facts forgotten.
    forgotten: tuple[MemoryId, ...]

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryBringBackParams:
    """Undo a forget: the fact is again as it was before, in use or held. One
    forgotten so long ago that nothing says how it was comes back held."""

    # The fact.
    memory: MemoryId

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryBringBackReturns:
    """Undo a forget: the fact is again as it was before, in use or held. One
    forgotten so long ago that nothing says how it was comes back held."""

    # The fact as it now is, or the one in use that says the same.
    fact: Fact

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryTestParams:
    """Run the memory test. It works in a throwaway store, grades in code, and uses a
    model, so it counts towards the day's limits."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryTestReturns:
    """Run the memory test. It works in a throwaway store, grades in code, and uses a
    model, so it counts towards the day's limits."""

    # The test.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryTestLastParams:
    """The last memory test's result."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryTestLastReturns:
    """The last memory test's result."""

    # Null when none has run.
    last: MemoryTestResult | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelListParams:
    """The models, whether each answers now, and which work uses which."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelListReturns:
    """The models, whether each answers now, and which work uses which."""

    # The models.
    models: tuple[Model, ...]

    # Which of the three choices the routes amount to. Null when the routes were written
    # by hand into something else.
    choice: RouteChoice | None = None

    # Each route by its name, as the list of models it tries in order.
    routes: Mapping[str, tuple[str, ...]]

    # The name of the model that chats and jobs start on. Null while no config is in
    # use.
    main: str | None = None

    # The name of the model that takes over when the main one cannot finish, if any.
    backup: str | None = None

    # The name of the model that answers what is kept on this Mac, if any.
    private: str | None = None

    # The name of the model that work starts on now: the first that can answer, in the
    # order the runs try them. While `main` is on this Mac, only models on this Mac are
    # tried, since what starts here never moves to a paid one by itself. Null when none
    # can. It leaves out a chat or a job with a model of its own.
    answers_now: str | None = None

    # The name of the model on this Mac that what is kept here starts on now, and all
    # work while "Keep all work on this Mac" is on. Null when none can answer.
    private_now: str | None = None

    # Runs that moved up to the paid model in the last 7 days.
    moved_up: int

    # The mark of the `models` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelChooseParams:
    """Choose which model does the work. It is a change to the config in use."""

    # The choice.
    choice: RouteChoice

    # The `models` mark the owner saw.
    rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelChooseReturns:
    """Choose which model does the work. It is a change to the config in use."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignParams:
    """Set the main model or the backup. It is a change to the config in use. A new
    main model that was the backup leaves no backup."""

    # The use to set.
    use: ModelUse

    # The model's name in the settings. Null only for `backup`, which then has none. The
    # backup may not be the main model: that is refused with `bad_request`.
    model: str | None = None

    # The `models` mark the owner saw.
    rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignReturns:
    """Set the main model or the backup. It is a change to the config in use. A new
    main model that was the backup leaves no backup."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelOnAppsParams:
    """The models that other apps on this Mac offer now. The apps are asked at each
    read. Nothing is loaded or started, and nothing leaves this Mac."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelOnAppsReturns:
    """The models that other apps on this Mac offer now. The apps are asked at each
    read. Nothing is loaded or started, and nothing leaves this Mac."""

    # The apps found, in a fixed order.
    apps: tuple[AppOnThisMac, ...]

    # The mark of the `models` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignFromAppParams:
    """Set the main model or the backup to a model of an app on this Mac. The model
    is written into the settings first, if they do not name it. It is a change to the
    config in use."""

    # The use to set. Null only writes the model into the settings, for
    # `session.set_model`.
    use: ModelUse | None = None

    # The app.
    app: ModelApp

    # What the app calls the model, or the path of its file.
    name: str

    # The `models` mark the owner saw.
    rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignFromAppReturns:
    """Set the main model or the backup to a model of an app on this Mac. The model
    is written into the settings first, if they do not name it. It is a change to the
    config in use."""

    # The model's name in the settings.
    model: str

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelProvidersParams:
    """The providers of models that an API key can be added for, and the models of
    each one that has a key. The owner's ChatGPT plan, `chatgpt`, comes after them,
    and is signed in to with no key. The accounts the owner added at other providers
    come last. Only the plan and an account added by its address are asked for their
    models."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelProvidersReturns:
    """The providers of models that an API key can be added for, and the models of
    each one that has a key. The owner's ChatGPT plan, `chatgpt`, comes after them,
    and is signed in to with no key. The accounts the owner added at other providers
    come last. Only the plan and an account added by its address are asked for their
    models."""

    # The providers, in a fixed order.
    providers: tuple[ModelProvider, ...]

    # The mark of the `models` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelOtherProvidersParams:
    """The other providers the owner can add an account at, by name. The list comes
    with the service, and nothing is asked of a provider."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelOtherProvidersReturns:
    """The other providers the owner can add an account at, by name. The list comes
    with the service, and nothing is asked of a provider."""

    # The providers, by the name to show.
    providers: tuple[OtherProvider, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignFromProviderParams:
    """Set the main model or the backup to a model of a provider. The model is
    written into the settings first, if they do not name it. It is a change to the
    config in use. A model of an account added by its address is given one small job
    first, which its account may bill."""

    # The use to set. Null only writes the model into the settings, for
    # `session.set_model`.
    use: ModelUse | None = None

    # The provider's name.
    provider: str

    # What the provider calls the model.
    name: str

    # The `models` mark the owner saw.
    rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelAssignFromProviderReturns:
    """Set the main model or the backup to a model of a provider. The model is
    written into the settings first, if they do not name it. It is a change to the
    config in use. A model of an account added by its address is given one small job
    first, which its account may bill."""

    # The model's name in the settings.
    model: str

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSuggestParams:
    """The model to suggest for this Mac, by its memory. Nothing leaves this Mac."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSuggestReturns:
    """The model to suggest for this Mac, by its memory. Nothing leaves this Mac."""

    # This Mac's memory.
    memory_bytes: int

    # The least memory that any model to suggest runs well in.
    least_memory_bytes: int

    # The model. Null when this Mac has less memory than that, and from a service that
    # downloads no models.
    suggested: SuggestedModel | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSearchParams:
    """Look for models to download on Hugging Face. The words are sent there. Nothing
    is downloaded."""

    # What to look for, or a link to a model or to someone's models there. Empty gives a
    # short list of popular models that fit this Mac.
    words: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSearchReturns:
    """Look for models to download on Hugging Face. The words are sent there. Nothing
    is downloaded."""

    # The models found, best match first.
    offers: tuple[ModelOffer, ...]

    # Why there are none, when the words were a link.
    why_none: LinkProblem | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDownloadsParams:
    """The models on their way to this Mac. One that has arrived is a model of
    `model.on_apps`, under the app `lamplighter`."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDownloadsReturns:
    """The models on their way to this Mac. One that has arrived is a model of
    `model.on_apps`, under the app `lamplighter`."""

    # In the order they were asked for.
    downloads: tuple[ModelDownload, ...]

    # The mark of the `downloads` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDownloadParams:
    """Download a model. It goes on by itself after a lost network and after a
    restart. One that is on its way, or here, is left as it is."""

    # Its repository, as the offer gives it.
    repo: str

    # The path of its first file there.
    file: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDownloadReturns:
    """Download a model. It goes on by itself after a lost network and after a
    restart. One that is on its way, or here, is left as it is."""

    # The path its file has once it is here.
    name: str

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCancelDownloadParams:
    """Stop a download and remove what is here of it."""

    # The path of its file.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCancelDownloadReturns:
    """Stop a download and remove what is here of it."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDeleteFileParams:
    """Delete a downloaded model from this Mac. The main model and the backup are
    refused with `bad_request`, and so is a file that another app keeps."""

    # The path of its file.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelDeleteFileReturns:
    """Delete a downloaded model from this Mac. The main model and the backup are
    refused with `bad_request`, and so is a file that another app keeps."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelRenameParams:
    """Give a model on this Mac the name the app shows for it. Its own name stays
    where it tells which model answered: in a run's details, in the traces, and in
    what the model is told of itself. A paid model is refused with `bad_request`."""

    # The model's name in the settings.
    model: str

    # The name to show, of up to 60 characters. Null shows its own name again.
    shown_as: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelRenameReturns:
    """Give a model on this Mac the name the app shows for it. Its own name stays
    where it tells which model answered: in a run's details, in the traces, and in
    what the model is told of itself. A paid model is refused with `bad_request`."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCompareParams:
    """Compare another model on this Mac with the one in use. It takes a long while
    and uses the Mac's memory."""

    # The model to try.
    model: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelCompareReturns:
    """Compare another model on this Mac with the one in use. It takes a long while
    and uses the Mac's memory."""

    # The comparison.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelComparedParams:
    """The comparisons run so far."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelComparedReturns:
    """The comparisons run so far."""

    # Newest first.
    comparisons: tuple[ModelComparison, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTestsParams:
    """The tests of the models on this Mac. A model with no test yet is not in it."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTestsReturns:
    """The tests of the models on this Mac. A model with no test yet is not in it."""

    # In no order.
    tests: tuple[LocalModelTest, ...]

    # The mark of the `model_tests` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTestParams:
    """Test a model on this Mac: it is asked questions that need a search, which
    finds pages made up for the test, so nothing leaves this Mac. One is tested by
    itself after its download, and when it is first chosen. A test under way is left
    as it is. The test gives way to chats and jobs, and goes on after a restart from
    its first question."""

    # The app that has the model.
    app: ModelApp

    # What the app calls the model, or the path of its file. For one that this repo's
    # scripts serve, its name in the settings, with the app `lamplighter`.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelTestReturns:
    """Test a model on this Mac: it is asked questions that need a search, which
    finds pages made up for the test, so nothing leaves this Mac. One is tested by
    itself after its download, and when it is first chosen. A test under way is left
    as it is. The test gives way to chats and jobs, and goes on after a restart from
    its first question."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelStopTestParams:
    """Stop the test of a model. What an earlier test showed is kept."""

    # The app that has the model.
    app: ModelApp

    # What the app calls the model, or the path of its file. For one that this repo's
    # scripts serve, its name in the settings, with the app `lamplighter`.
    name: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelStopTestReturns:
    """Stop the test of a model. What an earlier test showed is kept."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLayoutWantedParams:
    """The pages the service waits for now, the longest wait first. A page nobody
    lays out leaves the list by itself after some seconds."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLayoutWantedReturns:
    """The pages the service waits for now, the longest wait first. A page nobody
    lays out leaves the list by itself after some seconds."""

    # The pages.
    wanted: tuple[PageLayoutWanted, ...]

    # The mark of the `page_layouts` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLayoutAnswerParams:
    """Tell the service where everything on a page stands. The first answer counts.
    One for a page nobody waits for any more changes nothing."""

    # Which.
    layout: PageLayoutId

    # What was measured, as JSON in the form of the artifact's type. Null when the page
    # could not be laid out, or the artifact has another version by now.
    found: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PageLayoutAnswerReturns:
    """Tell the service where everything on a page stands. The first answer counts.
    One for a page nobody waits for any more changes nothing."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageRowsParams:
    """The rows a page may show: every table of the one sheet it names, with every
    formula worked out. It comes in pieces as `artifact.get` does. `no_such` when the
    artifact is no page, names no sheet, or names one that is gone or that a page may
    not show."""

    # Which page.
    page: ArtifactId

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # The version of the sheet, for the pieces after the first. Left out, the newest.
    version: int | None = None

    # Where to start in the text of the tables, in Unicode code points. Left out, at its
    # start.
    offset: int | None = None

    # The version of the page that is shown, which may name another sheet than the
    # newest does. Left out, the newest.
    page_version: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PageRowsReturns:
    """The rows a page may show: every table of the one sheet it names, with every
    formula worked out. It comes in pieces as `artifact.get` does. `no_such` when the
    artifact is no page, names no sheet, or names one that is gone or that a page may
    not show."""

    # The sheet the rows are in.
    sheet: ArtifactId

    # The sheet's version they are from.
    version: int

    # A piece of the tables as JSON text. Whole, it is an object with a list of rows for
    # each table, by the table's name. A row is an object with its `id`, and a value for
    # each column by the column's name: a number, a text, a day as 2026-01-31, true or
    # false, or null when it is empty.
    tables: str

    # Where the next piece starts. Null at the end.
    next_offset: int | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageSaveParams:
    """Save a row the owner changed on a page, in the sheet the page names. It
    changes rows alone, never a column or a formula."""

    # Which page.
    page: ArtifactId

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # The version of the sheet whose rows the page has.
    version: int

    # What to do.
    kind: PageSaveKind

    # The table's name.
    table: str

    # The row's id, to write or remove it.
    row: str | None = None

    # The cells to write or add, as a JSON object by the columns' names.
    cells: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PageSaveReturns:
    """Save a row the owner changed on a page, in the sheet the page names. It
    changes rows alone, never a column or a formula."""

    # The sheet's version that holds it. The one sent, when it changes nothing.
    version: int

    # The row's id.
    row: str

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageBrokeParams:
    """Tell the service that a page broke while it was open, for the chat that mends
    it. It is kept only while the service runs. What the error said is left out,
    since it can hold words of a row."""

    # Which page.
    page: ArtifactId

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # The version that was open.
    version: int

    # How it broke.
    kind: PageBreakKind

    # The line of the page's text it comes from, from 1 on. Null when nobody knows.
    line: int | None = None

    # The name of the browser's error, such as `TypeError`. Any other name is kept as
    # `Error`.
    error: str

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PageBrokeReturns:
    """Tell the service that a page broke while it was open, for the chat that mends
    it. It is kept only while the service runs. What the error said is left out,
    since it can hold words of a row."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PageBehindParams:
    """The rows a page says a number on it is made from, as their sheet shows them
    now. A row that isn't in the table is left out. `no_such` as for `page.rows`, and
    when the sheet has no such table."""

    # Which page.
    page: ArtifactId

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # The table's name.
    table: str

    # The rows' ids.
    rows: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class PageBehindReturns:
    """The rows a page says a number on it is made from, as their sheet shows them
    now. A row that isn't in the table is left out. `no_such` as for `page.rows`, and
    when the sheet has no such table."""

    # The sheet they are in.
    sheet: ArtifactId

    # The sheet's title.
    title: str

    # The names of the table's columns.
    columns: tuple[str, ...]

    # The first of them in the table's order, 50 at most, with a cell for each column.
    rows: tuple[RowBehind, ...]

    # How many of them are in the table.
    count: int

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkPauseParams:
    """Pause all work but the chats: jobs, checks and coding work stop before their
    next step and start nothing new. A request to a hosted model, a command or a
    message already sent is let finish. Chats, a stop, an undo and an answer still
    work. It is saved, so it survives a restart, and lasts until `work.resume`."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkPauseReturns:
    """Pause all work but the chats: jobs, checks and coding work stop before their
    next step and start nothing new. A request to a hosted model, a command or a
    message already sent is let finish. Chats, a stop, an undo and an answer still
    work. It is saved, so it survives a restart, and lasts until `work.resume`."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkResumeParams:
    """Let the paused work go on, each run from where it stopped. It allows nothing
    the owner had not allowed before."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkResumeReturns:
    """Let the paused work go on, each run from where it stopped. It allows nothing
    the owner had not allowed before."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneGetParams:
    """The phone's pairing."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneGetReturns:
    """The phone's pairing."""

    # The pairing.
    phone: Phone

    # The mark of the `phone` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PhonePairParams:
    """Open a pairing. The owner then sends the code to the bot from their phone, and
    the pairing closes itself. The `phone` collection changes when it does."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PhonePairReturns:
    """Open a pairing. The owner then sends the code to the bot from their phone, and
    the pairing closes itself. The `phone` collection changes when it does."""

    # The pairing, with its code.
    phone: Phone

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneUnpairParams:
    """Unpair the phone. Sessions whose replies went to it move to the Mac."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PhoneUnpairReturns:
    """Unpair the phone. Sessions whose replies went to it move to the Mac."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacyLeftParams:
    """What left this Mac in a period, one by one and summed by where it went."""

    # From this moment.
    from_: Time

    # Up to this moment.
    to: Time

    # Only these.
    kinds: tuple[OutwardKind, ...] | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacyLeftReturns:
    """What left this Mac in a period, one by one and summed by where it went."""

    # The page, newest first.
    entries: tuple[OutwardEntry, ...]

    # How many in the whole period, by how it left, where it went and whether it changes
    # something there. The most first.
    sums: tuple[OutwardSum, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacyKeepHereParams:
    """Whether all work is kept on this Mac, since when, and what is held now."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacyKeepHereReturns:
    """Whether all work is kept on this Mac, since when, and what is held now."""

    # Whether it is on.
    on: bool

    # Since when.
    since: Time | None = None

    # What waits.
    held: tuple[HeldWork, ...]

    # A mark of exactly this list. Switching off passes it back.
    held_hash: Hash

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacySetKeepHereParams:
    """Keep all work on this Mac, or stop doing so. While it is on nothing goes to a
    paid model, no web page is read, no account tool is used and nothing is pushed.
    Messages to the phone and the heartbeat still go out. It is saved, so it survives
    a restart."""

    # On or off.
    on: bool

    # When switching off: the held work as the owner saw it, from `privacy.keep_here`.
    held_hash: Hash | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PrivacySetKeepHereReturns:
    """Keep all work on this Mac, or stop doing so. While it is on nothing goes to a
    paid model, no web page is read, no account tool is used and nothing is pushed.
    Messages to the phone and the heartbeat still go out. It is saved, so it survives
    a restart."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ProtectionListParams:
    """The walls and the nets, and the threat model's own list of what they do not
    stop."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class ProtectionListReturns:
    """The walls and the nets, and the threat model's own list of what they do not
    stop."""

    # Walls first.
    protections: tuple[Protection, ...]

    # The threat model's list "What this does not stop", entry by entry.
    not_stopped: tuple[MarkedText, ...]

    # Whether the stronger confirmation is a signature, which another program cannot
    # give.
    signed_confirmation: bool

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ProtectionDrillParams:
    """Run a safety drill on the trial copy: planted attempts to get past each wall,
    to watch. Nothing of the real store is touched."""

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProtectionDrillReturns:
    """Run a safety drill on the trial copy: planted attempts to get past each wall,
    to watch. Nothing of the real store is touched."""

    # The drill.
    operation: Operation

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionAnswerParams:
    """Answer one question by its id. A yes to a `strong` question carries its proof.
    A no never needs one. The first answer saved is the one that counts, and it
    closes the question when a worker takes it. Most often that is within the call,
    and the result shows the question closed. When the worker is busy with another
    session, the result shows the question still open with `answer_waiting` set, and
    its ending arrives on the stream. A later answer changes nothing and says so. If
    the question closes another way before the worker reaches the answer, because it
    ran out or an earlier message set it aside, that ending stands and the answer is
    not used. In safe mode nothing can act on an answer, so it is refused: a question
    left open by a kill is closed with its run when the service next starts normally,
    and no answer means no. A yes may carry the owner's own changes, and then what
    runs is the call with those in it. With `always`, the rule is in force before the
    answer is saved. A kill in between leaves the rule and the open question, and the
    same answer sent again ends it. The rule stays when the question closes another
    way right after, as when a message set it aside. After the question's time no
    rule is added."""

    # Which.
    question: QuestionId

    # Yes, no, or "I did not expect this".
    answer: Answer

    # The `shown` value of the question as the owner saw it. With `changes`, the one
    # `question.with_changes` gave for them.
    shown: Hash

    # For a yes: what the owner changed first.
    changes: tuple[CallChanges, ...] | None = None

    # For a yes to a `strong` question.
    proof: Proof | None = None

    # With a yes to a question whose `always` is not null: also add that rule, in force
    # from the next run. A `signature` is then over `sign_always`, and a typed code is
    # not taken.
    always: bool | None = None

    # With a yes to a question whose `opens` asks for `change`: open the folder only to
    # read. A `signature` is then over `sign_read_only`.
    read_only: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionAnswerReturns:
    """Answer one question by its id. A yes to a `strong` question carries its proof.
    A no never needs one. The first answer saved is the one that counts, and it
    closes the question when a worker takes it. Most often that is within the call,
    and the result shows the question closed. When the worker is busy with another
    session, the result shows the question still open with `answer_waiting` set, and
    its ending arrives on the stream. A later answer changes nothing and says so. If
    the question closes another way before the worker reaches the answer, because it
    ran out or an earlier message set it aside, that ending stands and the answer is
    not used. In safe mode nothing can act on an answer, so it is refused: a question
    left open by a kill is closed with its run when the service next starts normally,
    and no answer means no. A yes may carry the owner's own changes, and then what
    runs is the call with those in it. With `always`, the rule is in force before the
    answer is saved. A kill in between leaves the rule and the open question, and the
    same answer sent again ends it. The rule stays when the question closes another
    way right after, as when a message set it aside. After the question's time no
    rule is added."""

    # The question as it now is: closed, or still open with `answer_waiting` set. A
    # repeat sent after a worker turned the answer down gives it open with
    # `answer_waiting` null.
    question: Question

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionWithChangesParams:
    """Check what the owner changed in an open question, and give what a yes to their
    version is a yes to. It saves nothing."""

    # Which.
    question: QuestionId

    # The question's own `shown` value, as the owner saw it.
    shown: Hash

    # What the owner changed.
    changes: tuple[CallChanges, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionWithChangesReturns:
    """Check what the owner changed in an open question, and give what a yes to their
    version is a yes to. It saves nothing."""

    # The hash of the owner's version. `question.answer` takes it with the same changes.
    shown: Hash

    # The exact text a `signature` proof of the yes signs, when the question takes one.
    sign: str | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionHistoryParams:
    """Past questions with how each ended, newest first."""

    # Only this job's.
    job: JobId | None = None

    # Where the page starts.
    cursor: Cursor | None = None

    # How many.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionHistoryReturns:
    """Past questions with how each ended, newest first."""

    # The page.
    questions: tuple[Question, ...]

    # Where the next page starts, when there is one.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunGetParams:
    """One run."""

    # Which.
    run: RunId


@dataclass(frozen=True, slots=True, kw_only=True)
class RunGetReturns:
    """One run."""

    # The run.
    run: Run

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunStepParams:
    """One step in full: the call as saved, the decision on it, and what came back."""

    # The session.
    session: SessionId

    # The step.
    step: ItemId


@dataclass(frozen=True, slots=True, kw_only=True)
class RunStepReturns:
    """One step in full: the call as saved, the decision on it, and what came back."""

    # The step.
    step: StepItem

    # Every argument of the call, each with its marks.
    arguments: tuple[Argument, ...]

    # For a call the owner changed before saying yes: what the model had asked for.
    asked_arguments: tuple[Argument, ...] | None = None

    # What the tool gave back. Outside text is marked as such.
    result: MarkedText | None = None

    # Whether the tool reported a failure.
    result_failed: bool

    # The images it gave, in order. Left out when it gave none.
    images: tuple[MessageImage, ...] | None = None

    # What the model wrote beside this call, in its own words. Not checked. The app
    # shows it closed and labelled.
    model_words: MarkedText | None = None

    # True when the provider gave a summary of the model's thinking, not the thinking.
    words_are_summary: bool

    # The question asked for this call, when one was.
    question: QuestionId | None = None

    # Its row in the action ledger, when it changed anything.
    effect: EffectId | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunChangesParams:
    """What a run changed, from the action ledger and never from the model's words."""

    # Which.
    run: RunId


@dataclass(frozen=True, slots=True, kw_only=True)
class RunChangesReturns:
    """What a run changed, from the action ledger and never from the model's words."""

    # Oldest first.
    changes: tuple[ActionRow, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunChangeParams:
    """One action's changes path by path: what each was before and what it became."""

    # Which action.
    effect: EffectId


@dataclass(frozen=True, slots=True, kw_only=True)
class RunChangeReturns:
    """One action's changes path by path: what each was before and what it became."""

    # Each path it changed.
    paths: tuple[PathChange, ...]

    # Why the earlier state cannot be shown, when it cannot.
    why_not: MarkedText | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunMarkSeenParams:
    """Mark runs as seen by the owner: runs that could not be checked, passes worth a
    second look, and a job's result that was opened. An unchecked run leaves what
    needs the owner and still counts as not checked everywhere runs are counted. A
    second-look pass keeps its reasons and leaves the home line. It approves no
    action."""

    # The runs.
    runs: tuple[RunId, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunMarkSeenReturns:
    """Mark runs as seen by the owner: runs that could not be checked, passes worth a
    second look, and a job's result that was opened. An unchecked run leaves what
    needs the owner and still counts as not checked everywhere runs are counted. A
    second-look pass keeps its reasons and leaves the home line. It approves no
    action."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RunAgainParams:
    """Run a job's occurrence or your last message again, as a new run. A run your
    reply started in a job's session is your message, not the job. The old run stays
    in the record."""

    # The run to do again.
    run: RunId

    # True to do it with only the model on this Mac: the choice offered at the day's
    # limit. New to build.
    on_this_mac: bool | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunAgainReturns:
    """Run a job's occurrence or your last message again, as a new run. A run your
    reply started in a job's session is your message, not the job. The old run stays
    in the record."""

    # The session the new run is in.
    session: SessionId

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoPlanParams:
    """Work out what an undo would do, without doing any of it. The plan says for
    every action in scope whether it will be put back, has changed since, or cannot
    be undone, and why."""

    # Which.
    session: SessionId

    # Undo this run. Left out with the rest: the newest run.
    run: RunId | None = None

    # Or: undo the run at this place among the session's runs, counted from 1, as a
    # reply's footer names it. Given with `run`, the call is refused with `bad_request`.
    run_number: int | None = None

    # Also every run after it.
    and_later: bool | None = None

    # Undo only this one action.
    effect: EffectId | None = None

    # Undo everything the session did.
    all: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoPlanReturns:
    """Work out what an undo would do, without doing any of it. The plan says for
    every action in scope whether it will be put back, has changed since, or cannot
    be undone, and why."""

    # The plan.
    plan: UndoPlan

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoApplyParams:
    """Do exactly the plan that was shown. If anything in its scope changed since,
    nothing is undone and the owner is shown a new plan."""

    # Which.
    session: SessionId

    # The plan the owner agreed to.
    plan_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UndoApplyReturns:
    """Do exactly the plan that was shown. If anything in its scope changed since,
    nothing is undone and the owner is shown a new plan."""

    # The actions put back.
    undone: tuple[EffectId, ...]

    # The actions it could not put back, each with its reason.
    left: tuple[UndoLine, ...]

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordBlobParams:
    """A piece of a saved body: a long tool result, a file's earlier contents, a long
    change."""

    # Which.
    blob: BlobRef

    # Where to start, in bytes.
    offset: int

    # How many bytes at most.
    limit: int | None = None

    # True for a client that needs the bytes and not the words, as to open a file: a
    # text comes as base64 too.
    as_base64: bool | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordBlobReturns:
    """A piece of a saved body: a long tool result, a file's earlier contents, a long
    change."""

    # The piece, when the body is text. Its marks are worked out for this piece.
    text: MarkedText | None = None

    # The piece, when the body is not text or was asked for as base64.
    base64: str | None = None

    # Where the next piece starts. Null at the end.
    next_offset: int | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SentListParams:
    """What left this Mac, from every chat and job, newest first: what was made, sent
    or changed in an account or on a site. A change that failed, and so changed
    nothing, is left out. One that was put back stays."""

    # Where to go on: the `next` of the page before.
    cursor: Cursor | None = None

    # How many at most. The service gives no more than its own page.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SentListReturns:
    """What left this Mac, from every chat and job, newest first: what was made, sent
    or changed in an account or on a site. A change that failed, and so changed
    nothing, is left out. One that was put back stays."""

    # Newest first.
    changes: tuple[SentChange, ...]

    # Where the next page starts. Null at the end.
    next: Cursor | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SentGetParams:
    """One change that left this Mac."""

    # Which.
    effect: EffectId


@dataclass(frozen=True, slots=True, kw_only=True)
class SentGetReturns:
    """One change that left this Mac."""

    # The change.
    change: SentChange

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchFindParams:
    """Search what is saved on this Mac: chats, artifacts, facts, jobs and skills.
    Every word is in one name or one text, whatever its case. In an artifact it
    stands at the start of a word. Nothing deleted is found, and nothing about a
    search leaves the Mac or is saved."""

    # What to look for, at most 256 characters.
    words: str

    # How many of each kind, at most the limit `page`. Left out, 20.
    limit: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchFindReturns:
    """Search what is saved on this Mac: chats, artifacts, facts, jobs and skills.
    Every word is in one name or one text, whatever its case. In an artifact it
    stands at the start of a word. Nothing deleted is found, and nothing about a
    search leaves the Mac or is saved."""

    # Kind by kind. In each kind those found by name come first, and then the newest
    # first.
    hits: tuple[SearchHit, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSendParams:
    """Send a copy of an artifact out. It makes the file and hands the call over, and
    no model takes part. Nothing leaves this Mac before the owner says yes to the
    question that its session then asks. For an app on this Mac it only makes the
    file, which the client then opens there, and asks nobody. `no_such` when an
    artifact of this type can't go there. For a page it sends no copy: it asks the
    owner about `what` a button on the page proposes, whose words count as outside
    ones. `bad_change` when what it proposes isn't whole, and `run_open` while the
    page's last one waits for an answer."""

    # Which.
    artifact: ArtifactId

    # The version the owner sees.
    version: int

    # Where to.
    place: SendPlace

    # The account it goes to. Left out, the app's main one, and the owner can change it
    # in the question.
    account: str | None = None

    # Who an email goes to. Only for an email, which needs one at least.
    people: tuple[str, ...] | None = None

    # The tab to send, by its id. An artifact with tabs is sent one tab at a time.
    tab: PartId | None = None

    # What a page's button proposes, as the JSON text of an object. Only for a page,
    # which needs it and has no account or people beside it. For `gmail` it has `to`,
    # `subject` and `text`. For `calendar` it has `title`, `start` and `end`, and may
    # have `where` and `notes`. For `notion` it has `title` and `text`, and for `slack`
    # `channel` and `text`.
    what: str | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSendReturns:
    """Send a copy of an artifact out. It makes the file and hands the call over, and
    no model takes part. Nothing leaves this Mac before the owner says yes to the
    question that its session then asks. For an app on this Mac it only makes the
    file, which the client then opens there, and asks nobody. `no_such` when an
    artifact of this type can't go there. For a page it sends no copy: it asks the
    owner about `what` a button on the page proposes, whose words count as outside
    ones. `bad_change` when what it proposes isn't whole, and `run_open` while the
    page's last one waits for an answer."""

    # The copy.
    send: SendId

    # The session that asks. Null when nobody is asked.
    session: SessionId | None = None

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSendsParams:
    """The copies of an artifact that the owner pressed to send out, newest first,
    with how far each is."""

    # Which.
    artifact: ArtifactId


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSendsReturns:
    """The copies of an artifact that the owner pressed to send out, newest first,
    with how far each is."""

    # Newest first.
    sends: tuple[ArtifactSend, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCameBackParams:
    """What was changed in a copy of a document since it was last settled. It looks
    into Google Drive for a copy there. For one on this Mac the client adds the file
    with `file.add` first. Nothing is changed."""

    # The copy.
    send: SendId

    # The id of the file's bytes, as `file.add` gave it. Only for a copy on this Mac.
    file: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactCameBackReturns:
    """What was changed in a copy of a document since it was last settled. It looks
    into Google Drive for a copy there. For one on this Mac the client adds the file
    with `file.add` first. Nothing is changed."""

    # What came back.
    came: CameBack

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSentFileParams:
    """The file of a copy, in pieces small enough for one line each. Ask again with
    `next_offset`, and join the bytes."""

    # The copy.
    send: SendId

    # Where the piece starts, in bytes. Left out, at the file's start.
    offset: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSentFileReturns:
    """The file of a copy, in pieces small enough for one line each. Ask again with
    `next_offset`, and join the bytes."""

    # The piece.
    base64: str

    # Where the next piece starts, in bytes. Null at the end.
    next_offset: int | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSettleParams:
    """Take changes that were made to a copy into the artifact, as one new version,
    and let the others go. A change let go is not told of again. The copy itself is
    never touched."""

    # The copy.
    send: SendId

    # The id of the bytes that `artifact.came_back` compared.
    file: str

    # The version it compared them with.
    version: int

    # The ids of the changes to take in. Empty lets all of them go.
    take: tuple[str, ...]

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactSettleReturns:
    """Take changes that were made to a copy into the artifact, as one new version,
    and let the others go. A change let go is not told of again. The copy itself is
    never touched."""

    # The artifact's version now.
    version: int

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsGetParams:
    """The owner's settings."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsGetReturns:
    """The owner's settings."""

    # The settings.
    settings: OwnerSettings

    # The mark of the `settings` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsSetParams:
    """Change the owner's settings. Only the fields given change."""

    # The time zone.
    zone: str | None = None

    # The mode a new chat starts in.
    default_mode: PermissionMode | None = None

    # How much the model of a new chat thinks.
    default_thinking: Thinking | None = None

    # How long the answers in a new chat are.
    default_answers: AnswerStyle | None = None

    # Copy notices that need the owner to the phone.
    notices_to_phone: bool | None = None

    # The trace viewer's port.
    trace_port: int | None = None

    # Whether the spending day starts at the owner's midnight.
    day_follows_zone: bool | None = None

    # Keep the Mac from sleeping on power.
    stay_awake: bool | None = None

    # Show a notification when a question needs the owner's answer.
    tell_questions: bool | None = None

    # Show a notification when a job can't do its work.
    tell_job_trouble: bool | None = None

    # Show a notification when a job has news.
    tell_job_news: bool | None = None

    # Show a notification when a long answer is ready.
    tell_long_answers: bool | None = None

    # When a yes takes the stronger confirmation.
    authentication: Authentication | None = None

    # The settings as the owner saw them.
    rev: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsSetReturns:
    """Change the owner's settings. Only the fields given change."""

    # The settings as they now are.
    settings: OwnerSettings

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleListParams:
    """What the owner's rules say of each kind of work, and the rules that are apart
    from those, such as a command that is always allowed."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleListReturns:
    """What the owner's rules say of each kind of work, and the rules that are apart
    from those, such as a command that is always allowed."""

    # One for each kind of work, in the order Settings shows them.
    permissions: tuple[Permission, ...]

    # The owner's other rules, in order. A rule that Lamplighter ships with is left out
    # while it is as shipped.
    rules: tuple[Rule, ...]

    # The owner's draft as it stands. A change passes it back.
    draft_hash: Hash

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionSetParams:
    """Set what one kind of work may do. It is a change to the config in use: the
    service changes the owner's draft and puts it in use in one step. If the draft
    already differed from the config in use, the challenge lists every difference,
    because all of it goes in use."""

    # The kind of work.
    kind: PermissionKind

    # `allow`, `ask` or `deny`.
    decision: Decision

    # The draft as the owner saw it.
    draft_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionSetReturns:
    """Set what one kind of work may do. It is a change to the config in use: the
    service changes the owner's draft and puts it in use in one step. If the draft
    already differed from the config in use, the challenge lists every difference,
    because all of it goes in use."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleRemoveParams:
    """Remove one of the owner's rules."""

    # The rule.
    id: str

    # The draft as the owner saw it.
    draft_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleRemoveReturns:
    """Remove one of the owner's rules."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class InstructionsGetParams:
    """The owner's standing instructions: words the model reads every time. A rule is
    enforced; these are not."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class InstructionsGetReturns:
    """The owner's standing instructions: words the model reads every time. A rule is
    enforced; these are not."""

    # The instructions, whole.
    text: MarkedText

    # The owner's draft as it stands.
    draft_hash: Hash

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class InstructionsSaveParams:
    """Save the owner's standing instructions."""

    # The instructions.
    text: str

    # The draft as the owner saw it.
    draft_hash: Hash

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class InstructionsSaveReturns:
    """Save the owner's standing instructions."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetValuesParams:
    """What each cell, total and number of a sheet shows, worked out now. It comes in
    pieces as `artifact.get` does. `no_such` when the artifact or the tab is no
    sheet."""

    # Which sheet.
    artifact: ArtifactId

    # The version to show. Left out, the newest.
    version: int | None = None

    # The tab it is in, by its id. Left out when the artifact has no tabs.
    tab: PartId | None = None

    # Where to start in the text of the tables, in Unicode code points. Left out, at its
    # start.
    offset: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetValuesReturns:
    """What each cell, total and number of a sheet shows, worked out now. It comes in
    pieces as `artifact.get` does. `no_such` when the artifact or the tab is no
    sheet."""

    # The version shown.
    version: int

    # A piece of the tables as JSON text. Whole, it is a list. A table has `id`, `name`,
    # `note`, `columns`, `numbers`, `marks`, `rows`, `rows_left`, how many of the rows
    # that show are not in it, `rows_hidden`, how many its filters hide, `sort` (null,
    # or `column` and `down`) and `why_not`: null, or why its formulas couldn't be
    # worked out, in words for the owner. What was typed is there then, and every other
    # value is `wrong`. A column has `id`, `name`, `type`, `choices`, `right` (whether
    # it stands on the right), `worked` (whether a formula fills it), `filter` and
    # `total` (null, or a value, with `of`, what all rows come to, when some are
    # hidden). A filter is null, or has one of `is` (the words a cell may say), `during`
    # (today, this week, before this week, this month or this year) and `from` and `to`,
    # each null or a `value` and its `text`. The rows are those that show, in the order
    # of `sort`. A number has `id`, `name` and `value`, which is a value too. A mark
    # colors the rows its formula is true in, and has `id`, `name`, which says what the
    # color means, and `color`: yellow, orange, red, green or blue. A row has `id`,
    # `cells`, a value for each column, `mark` (null, or the color the row is shown in)
    # and `own_mark` (whether the row itself says its color, or that no mark may color
    # it). A value has `text`, `wrong` when its formula has no answer, and `day` when it
    # is one, as 2026-01-31.
    tables: str

    # Where the next piece starts. Null at the end.
    next_offset: int | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetBehindParams:
    """What is behind a number of a sheet: the rows it counts, what it is worked out
    from, and where the rows came from. `no_such` when the artifact is no sheet, or
    has no such number."""

    # Which sheet.
    artifact: ArtifactId

    # The version that is shown. Left out, the newest.
    version: int | None = None

    # The number's id, a column's id for its total, or a cell: its row's id, a dot and
    # its column's id.
    part: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetBehindReturns:
    """What is behind a number of a sheet: the rows it counts, what it is worked out
    from, and where the rows came from. `no_such` when the artifact is no sheet, or
    has no such number."""

    # What the number is called.
    name: str

    # What it comes to.
    shown: str

    # What it is worked out from. Empty for a cell that was written.
    parts: tuple[PartOfNumber, ...]

    # Where its rows came from. Empty when nothing says so.
    came_from: tuple[RowsCameFrom, ...]

    # The tab the number is in. Null for an artifact without tabs.
    tab: PartId | None = None

    # The other tabs whose rows it counts.
    other_tabs: tuple[PartId, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetChoicesParams:
    """What the cells of a column of a sheet say, each once, to choose which rows
    show. Empty for amounts and days, which are chosen by from and to. `no_such` when
    the artifact is no sheet, or has no such column."""

    # Which sheet.
    artifact: ArtifactId

    # The version that is shown. Left out, the newest.
    version: int | None = None

    # The column's id.
    column: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetChoicesReturns:
    """What the cells of a column of a sheet say, each once, to choose which rows
    show. Empty for amounts and days, which are chosen by from and to. `no_such` when
    the artifact is no sheet, or has no such column."""

    # In the order of the alphabet, 1,000 at most.
    choices: tuple[ColumnChoice, ...]

    # How many are left out.
    more: int

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactFileParams:
    """An artifact as a file, in pieces small enough for one line each. Nothing is
    saved on this Mac. Ask again with the `version` of the first answer and its
    `next_offset`, and join the bytes. `no_such` when what is in it can't be made
    into such a file."""

    # Which.
    artifact: ArtifactId

    # The version to make the file from. Left out, the newest.
    version: int | None = None

    # One tab alone, by its id. Left out, every tab that such a file can hold.
    tab: PartId | None = None

    # What file.
    as_: ArtifactFile

    # Where the piece starts, in bytes. Left out, at the file's start.
    offset: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactFileReturns:
    """An artifact as a file, in pieces small enough for one line each. Nothing is
    saved on this Mac. Ask again with the `version` of the first answer and its
    `next_offset`, and join the bytes. `no_such` when what is in it can't be made
    into such a file."""

    # The version it was made from.
    version: int

    # A name for the file, made from the title.
    name: str

    # The size of the whole file, in bytes.
    size: int

    # The piece.
    base64: str

    # Where the next piece starts, in bytes. Null at the end.
    next_offset: int | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillListParams:
    """Every skill: in use, suggested, on trial, waiting, and left out."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillListReturns:
    """Every skill: in use, suggested, on trial, waiting, and left out."""

    # Suggested and waiting ones first.
    skills: tuple[Skill, ...]

    # The mark of the `skills` collection.
    rev: Rev

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillGetParams:
    """One skill's text as the config in use holds it, so that what is read is what
    Lamplighter is given, and its earlier texts."""

    # Which.
    name: SkillName


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillGetReturns:
    """One skill's text as the config in use holds it, so that what is read is what
    Lamplighter is given, and its earlier texts."""

    # The skill.
    skill: Skill

    # Its text, whole.
    text: MarkedText

    # Its other texts, which its instructions can name.
    files: tuple[SkillFile, ...]

    # For a skill someone else wrote, the sites its texts name. Empty for any other.
    websites: tuple[MarkedText, ...]

    # The ask in a chat that made the text in use, when one did.
    from_chat: SkillFromChat | None = None

    # Its earlier texts, newest first.
    versions: tuple[SkillVersion, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillSaveParams:
    """Save a skill the owner wrote or edited by hand. It is in use at once, and its
    earlier text is kept. The text is the owner's own words; one from someone else
    comes in by `skill.add`. An edit keeps the marks of who wrote the skill, and
    keeps one turned off as it is."""

    # The skill. A new name makes a new skill.
    name: SkillName

    # Its one line.
    description: str

    # Its text.
    text: str

    # For an edit, the text as the owner saw it.
    skill_rev: Rev | None = None

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillSaveReturns:
    """Save a skill the owner wrote or edited by hand. It is in use at once, and its
    earlier text is kept. The text is the owner's own words; one from someone else
    comes in by `skill.add`. An edit keeps the marks of who wrote the skill, and
    keeps one turned off as it is."""

    # The skill as it now is.
    skill: Skill

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillGoBackParams:
    """Put an earlier text of the owner's own skill back in use."""

    # Which.
    name: SkillName

    # The earlier text.
    to: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillGoBackReturns:
    """Put an earlier text of the owner's own skill back in use."""

    # The skill as it now is.
    skill: Skill

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillSwitchParams:
    """Turn a skill on or off. One turned off is kept, and no chat or job uses it."""

    # Which.
    name: SkillName

    # Whether it is to be used.
    on: bool

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillSwitchReturns:
    """Turn a skill on or off. One turned off is kept, and no chat or job uses it."""

    # The skill as it now is.
    skill: Skill

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLetOutParams:
    """Let every model read a skill that only models on this Mac could. Chats and
    jobs on other models use its text from then on."""

    # Which.
    name: SkillName

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLetOutReturns:
    """Let every model read a skill that only models on this Mac could. Chats and
    jobs on other models use its text from then on."""

    # The skill as it now is.
    skill: Skill

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillRemoveParams:
    """Remove a skill from use. It takes power away, so it is a press. It is kept for
    30 days, and `deleted.bring_back` puts it back in use."""

    # Which.
    name: SkillName

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillRemoveReturns:
    """Remove a skill from use. It takes power away, so it is a press. It is kept for
    30 days, and `deleted.bring_back` puts it back in use."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLookLinkParams:
    """Read the skill a link leads to, from GitHub or any public site, and say what
    it is. Nothing in it is run, and nothing is added. The service holds what it read
    for a while, so that `skill.add` adds the same."""

    # The link, as pasted.
    link: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLookLinkReturns:
    """Read the skill a link leads to, from GitHub or any public site, and say what
    it is. Nothing in it is run, and nothing is added. The service holds what it read
    for a while, so that `skill.add` adds the same."""

    # The skill, when it can be added.
    skill: FoundSkill | None = None

    # Why it can't be, when it asks for something no skill may.
    refused: RefusedSkill | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLookFileParams:
    """Read the skill in a file, given in pieces small enough for one line each: a
    SKILL.md, or a zip or .skill file that holds one. The last piece reads it, as
    `skill.look_link` reads a link."""

    # An id the client makes for this file, the same for each of its pieces.
    upload: str

    # The file's name.
    name: str

    # The size of the whole file, in bytes.
    size: int

    # Where this piece starts, in bytes. The pieces are sent in order, and one at 0
    # starts the file over.
    offset: int

    # The piece.
    base64: str


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillLookFileReturns:
    """Read the skill in a file, given in pieces small enough for one line each: a
    SKILL.md, or a zip or .skill file that holds one. The last piece reads it, as
    `skill.look_link` reads a link."""

    # How many bytes of it are here now.
    received: int

    # The skill, when it can be added.
    skill: FoundSkill | None = None

    # Why it can't be, when it asks for something no skill may.
    refused: RefusedSkill | None = None

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillAddParams:
    """Add a skill that was looked at, and put it in use at once. Refused with
    `no_such` when the service no longer holds it: look again."""

    # The mark the look gave.
    found: Rev

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SkillAddReturns:
    """Add a skill that was looked at, and put it in use at once. Refused with
    `no_such` when the service no longer holds it: look again."""

    # The skill as it now is.
    skill: Skill

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageLimitsParams:
    """The owner's limits."""

    # The call takes nothing, or gives nothing, but its common fields.


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageLimitsReturns:
    """The owner's limits."""

    # The limits in force now.
    limits: UsageLimits

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageViewParams:
    """What the days asked for took: the sum, each day, and each chat, job, folder
    and model."""

    # The first day. Left out: six days before the last.
    first: Day | None = None

    # The last day. Left out: today.
    last: Day | None = None

    # Only what these rows are of: any of the chats, jobs and folders, and any of the
    # models. Left out: everything.
    keep: tuple[UseKey, ...] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageViewReturns:
    """What the days asked for took: the sum, each day, and each chat, job, folder
    and model."""

    # The first day counted.
    first: Day

    # The last day counted.
    last: Day

    # Today.
    today: Day

    # What was kept took together.
    total: UseAmount

    # Each day that took anything, oldest first.
    days: tuple[UseDay, ...]

    # By chat and job, the one that cost most first, 500 at most.
    things: tuple[UseRow, ...]

    # By folder, likewise.
    folders: tuple[UseRow, ...]

    # By model, likewise.
    models: tuple[UseRow, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageSetLimitsParams:
    """Set the owner's limits, all of them at once: one left out is taken away. They
    hold from the next run on, with no restart."""

    # The limits as they shall be.
    limits: UsageLimits

    # The id the client made for this act. A repeat with the same id gives the first
    # result and does nothing again.
    request_id: RequestId

    # The answer to a challenge the service gave for this same act.
    confirm: Confirm | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageSetLimitsReturns:
    """Set the owner's limits, all of them at once: one left out is taken away. They
    hold from the next run on, with no restart."""

    # The newest place in the event log once the act was saved. A client that has
    # applied this place on the watch has seen the act's own changes.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageChatParams:
    """What a chat read from and took, all its answers together and each on its own."""

    # Which.
    session: SessionId


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageChatReturns:
    """What a chat read from and took, all its answers together and each on its own."""

    # What it made, in the order it did. One deleted since is left out.
    created: tuple[UseCreated, ...]

    # Where it read from, in the order it first did.
    sources: tuple[UseSource, ...]

    # What it took.
    totals: UseTotals

    # What each answer cost, newest first, 200 at most.
    answers: tuple[AnswerUse, ...]

    # How many older answers there are beside these.
    more: int

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageAnswerParams:
    """What one answer read from, what it took and where its time went."""

    # The run that gave it.
    run: RunId


@dataclass(frozen=True, slots=True, kw_only=True)
class UsageAnswerReturns:
    """What one answer read from, what it took and where its time went."""

    # The first words of the message it answers. Empty when it answers none.
    said: MarkedText

    # What it made, in the order it did. One deleted since is left out.
    created: tuple[UseCreated, ...]

    # Where it read from, in the order it first did.
    sources: tuple[UseSource, ...]

    # What it took.
    totals: UseTotals

    # Where its time went, the longest first.
    steps: tuple[UseStep, ...]

    # The place in the event log this answer was read at.
    at_pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchChangesParams:
    """What one saved event changed. Sent in `pos` order, never skipped and never
    repeated on one stream. A client keeps `pos` and never counts messages: a later
    service may send one message for several events, with the newest place of them."""

    # The event's place. The client keeps the newest one it has applied.
    pos: Pos

    # When the event was saved.
    at: Time

    # What a client must replace in what it holds. One event may change several things.
    changes: tuple[Change, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchCaughtUpParams:
    """The stream has reached the newest saved event. What the client now holds is
    current."""

    # The place reached.
    pos: Pos


@dataclass(frozen=True, slots=True, kw_only=True)
class WatchSignalParams:
    """Something changed that is not in the event log. A signal is not saved and may
    be missed. It says only: read this again."""

    # What changed.
    signal: Signal


# Every call, by name.
CALLS = {
    "artifact.get": CallRow(
        name="artifact.get",
        kind="read",
        capability="artifacts",
        params=ArtifactGetParams,
        returns=ArtifactGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.change": CallRow(
        name="artifact.change",
        kind="act",
        capability="artifacts",
        params=ArtifactChangeParams,
        returns=ArtifactChangeReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "bad_change",
            "changed_since_shown",
        ),
    ),
    "artifact.look": CallRow(
        name="artifact.look",
        kind="act",
        capability="artifacts",
        params=ArtifactLookParams,
        returns=ArtifactLookReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "bad_change",
            "changed_since_shown",
        ),
    ),
    "artifact.look_up": CallRow(
        name="artifact.look_up",
        kind="read",
        capability="artifacts",
        params=ArtifactLookUpParams,
        returns=ArtifactLookUpReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.update_now": CallRow(
        name="artifact.update_now",
        kind="act",
        capability="artifacts",
        params=ArtifactUpdateNowParams,
        returns=ArtifactUpdateNowReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "look_up_failed",
            "changed_since_shown",
        ),
    ),
    "artifact.comments": CallRow(
        name="artifact.comments",
        kind="read",
        capability="artifacts",
        params=ArtifactCommentsParams,
        returns=ArtifactCommentsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.comments": CallRow(
        name="session.comments",
        kind="read",
        capability="artifacts",
        params=SessionCommentsParams,
        returns=SessionCommentsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.comment": CallRow(
        name="artifact.comment",
        kind="act",
        capability="artifacts",
        params=ArtifactCommentParams,
        returns=ArtifactCommentReturns,
        confirm="none",
        safe_mode="works",
        reasons=("session_gone",),
    ),
    "artifact.comment_reply": CallRow(
        name="artifact.comment_reply",
        kind="act",
        capability="artifacts",
        params=ArtifactCommentReplyParams,
        returns=ArtifactCommentReplyReturns,
        confirm="none",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "artifact.comment_keep": CallRow(
        name="artifact.comment_keep",
        kind="act",
        capability="artifacts",
        params=ArtifactCommentKeepParams,
        returns=ArtifactCommentKeepReturns,
        confirm="none",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "artifact.comment_undo": CallRow(
        name="artifact.comment_undo",
        kind="act",
        capability="artifacts",
        params=ArtifactCommentUndoParams,
        returns=ArtifactCommentUndoReturns,
        confirm="none",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "artifact.comment_delete": CallRow(
        name="artifact.comment_delete",
        kind="act",
        capability="artifacts",
        params=ArtifactCommentDeleteParams,
        returns=ArtifactCommentDeleteReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "artifact.all": CallRow(
        name="artifact.all",
        kind="read",
        capability="artifacts",
        params=ArtifactAllParams,
        returns=ArtifactAllReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.list": CallRow(
        name="artifact.list",
        kind="read",
        capability="artifacts",
        params=ArtifactListParams,
        returns=ArtifactListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.of_chat": CallRow(
        name="artifact.of_chat",
        kind="read",
        capability="artifacts",
        params=ArtifactOfChatParams,
        returns=ArtifactOfChatReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.versions": CallRow(
        name="artifact.versions",
        kind="read",
        capability="artifacts",
        params=ArtifactVersionsParams,
        returns=ArtifactVersionsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.go_back": CallRow(
        name="artifact.go_back",
        kind="act",
        capability="artifacts",
        params=ArtifactGoBackParams,
        returns=ArtifactGoBackReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "artifact.rename": CallRow(
        name="artifact.rename",
        kind="act",
        capability="artifacts",
        params=ArtifactRenameParams,
        returns=ArtifactRenameReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "bad_change",
            "changed_since_shown",
        ),
    ),
    "artifact.delete": CallRow(
        name="artifact.delete",
        kind="act",
        capability="artifacts",
        params=ArtifactDeleteParams,
        returns=ArtifactDeleteReturns,
        confirm="press",
        safe_mode="works",
        reasons=("run_open",),
    ),
    "delivery.shown": CallRow(
        name="delivery.shown",
        kind="act",
        capability="watch",
        params=DeliveryShownParams,
        returns=DeliveryShownReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "attention.list": CallRow(
        name="attention.list",
        kind="read",
        capability="watch",
        params=AttentionListParams,
        returns=AttentionListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "attention.put_off": CallRow(
        name="attention.put_off",
        kind="act",
        capability="watch",
        params=AttentionPutOffParams,
        returns=AttentionPutOffReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "attention.bring_back": CallRow(
        name="attention.bring_back",
        kind="act",
        capability="watch",
        params=AttentionBringBackParams,
        returns=AttentionBringBackReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "notice.list": CallRow(
        name="notice.list",
        kind="read",
        capability="notices",
        params=NoticeListParams,
        returns=NoticeListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.list": CallRow(
        name="session.list",
        kind="read",
        capability="sessions",
        params=SessionListParams,
        returns=SessionListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.get": CallRow(
        name="session.get",
        kind="read",
        capability="sessions",
        params=SessionGetParams,
        returns=SessionGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.timeline": CallRow(
        name="session.timeline",
        kind="read",
        capability="sessions",
        params=SessionTimelineParams,
        returns=SessionTimelineReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.start": CallRow(
        name="session.start",
        kind="act",
        capability="sessions",
        params=SessionStartParams,
        returns=SessionStartReturns,
        confirm="none",
        safe_mode="kept",
        reasons=(
            "local_model_down",
            "cap_reached",
            "no_key",
            "goes_out",
        ),
    ),
    "session.send": CallRow(
        name="session.send",
        kind="act",
        capability="sessions",
        params=SessionSendParams,
        returns=SessionSendReturns,
        confirm="none",
        safe_mode="kept",
        reasons=(
            "local_model_down",
            "cap_reached",
            "changed_since_shown",
            "session_gone",
            "not_open",
            "goes_out",
        ),
    ),
    "session.decline_offer": CallRow(
        name="session.decline_offer",
        kind="act",
        capability="sessions",
        params=SessionDeclineOfferParams,
        returns=SessionDeclineOfferReturns,
        confirm="none",
        safe_mode="works",
        reasons=("not_open",),
    ),
    "image.add": CallRow(
        name="image.add",
        kind="read",
        capability="images",
        params=ImageAddParams,
        returns=ImageAddReturns,
        confirm=None,
        safe_mode=None,
        reasons=("bad_image",),
    ),
    "file.add": CallRow(
        name="file.add",
        kind="read",
        capability="files",
        params=FileAddParams,
        returns=FileAddReturns,
        confirm=None,
        safe_mode=None,
        reasons=("bad_file",),
    ),
    "session.stop": CallRow(
        name="session.stop",
        kind="act",
        capability="sessions",
        params=SessionStopParams,
        returns=SessionStopReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "session.waiting": CallRow(
        name="session.waiting",
        kind="read",
        capability="sessions",
        params=SessionWaitingParams,
        returns=SessionWaitingReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.take_back": CallRow(
        name="session.take_back",
        kind="act",
        capability="safe_mode_messages",
        params=SessionTakeBackParams,
        returns=SessionTakeBackReturns,
        confirm="none",
        safe_mode="works",
        reasons=("already_running",),
    ),
    "session.set_mode": CallRow(
        name="session.set_mode",
        kind="act",
        capability="modes",
        params=SessionSetModeParams,
        returns=SessionSetModeReturns,
        confirm="service",
        safe_mode="works",
        reasons=("confirmation_needed",),
    ),
    "session.move": CallRow(
        name="session.move",
        kind="act",
        capability="reply_place",
        params=SessionMoveParams,
        returns=SessionMoveReturns,
        confirm="press",
        safe_mode="works",
        reasons=("phone_not_paired",),
    ),
    "session.set_model": CallRow(
        name="session.set_model",
        kind="act",
        capability="chat_model",
        params=SessionSetModelParams,
        returns=SessionSetModelReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "run_open",
            "no_key",
            "goes_out",
        ),
    ),
    "session.set_answering": CallRow(
        name="session.set_answering",
        kind="act",
        capability="chat_model",
        params=SessionSetAnsweringParams,
        returns=SessionSetAnsweringReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "session.rename": CallRow(
        name="session.rename",
        kind="act",
        capability="manage_sessions",
        params=SessionRenameParams,
        returns=SessionRenameReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "session.file": CallRow(
        name="session.file",
        kind="act",
        capability="manage_sessions",
        params=SessionFileParams,
        returns=SessionFileReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "session.export": CallRow(
        name="session.export",
        kind="act",
        capability="manage_sessions",
        params=SessionExportParams,
        returns=SessionExportReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "session.delete": CallRow(
        name="session.delete",
        kind="act",
        capability="manage_sessions",
        params=SessionDeleteParams,
        returns=SessionDeleteReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "changed_since_shown",
            "run_open",
            "not_settled",
        ),
    ),
    "service.resume": CallRow(
        name="service.resume",
        kind="act",
        capability="safe_mode_messages",
        params=ServiceResumeParams,
        returns=ServiceResumeReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "changed_since_shown",
            "not_in_safe_mode",
        ),
    ),
    "code.start": CallRow(
        name="code.start",
        kind="act",
        capability="coding",
        params=CodeStartParams,
        returns=CodeStartReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "no_such_repo",
            "cap_reached",
            "local_model_down",
            "copy_problem",
            "no_key",
            "goes_out",
        ),
    ),
    "code.review": CallRow(
        name="code.review",
        kind="act",
        capability="coding",
        params=CodeReviewParams,
        returns=CodeReviewReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "no_such_repo",
            "no_github_name",
            "cap_reached",
            "local_model_down",
            "copy_problem",
        ),
    ),
    "code.carry_on": CallRow(
        name="code.carry_on",
        kind="act",
        capability="coding",
        params=CodeCarryOnParams,
        returns=CodeCarryOnReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "copy_held",
            "goes_out",
            "copy_problem",
        ),
    ),
    "copy.list": CallRow(
        name="copy.list",
        kind="read",
        capability="coding",
        params=CopyListParams,
        returns=CopyListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "copy.changes": CallRow(
        name="copy.changes",
        kind="read",
        capability="coding",
        params=CopyChangesParams,
        returns=CopyChangesReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "copy.discard": CallRow(
        name="copy.discard",
        kind="act",
        capability="coding",
        params=CopyDiscardParams,
        returns=CopyDiscardReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "changed_since_shown",
            "copy_held",
            "name_differs",
        ),
    ),
    "repo.list": CallRow(
        name="repo.list",
        kind="read",
        capability="coding",
        params=RepoListParams,
        returns=RepoListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "connector.list": CallRow(
        name="connector.list",
        kind="read",
        capability="connectors",
        params=ConnectorListParams,
        returns=ConnectorListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "connector.get": CallRow(
        name="connector.get",
        kind="read",
        capability="connectors",
        params=ConnectorGetParams,
        returns=ConnectorGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "connector.add": CallRow(
        name="connector.add",
        kind="act",
        capability="connectors",
        params=ConnectorAddParams,
        returns=ConnectorAddReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "connector.approve": CallRow(
        name="connector.approve",
        kind="act",
        capability="connectors",
        params=ConnectorApproveParams,
        returns=ConnectorApproveReturns,
        confirm="strong",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "name_taken",
        ),
    ),
    "connector.set_answers": CallRow(
        name="connector.set_answers",
        kind="act",
        capability="connectors",
        params=ConnectorSetAnswersParams,
        returns=ConnectorSetAnswersReturns,
        confirm="service",
        safe_mode="works",
        reasons=("confirmation_needed",),
    ),
    "connector.change": CallRow(
        name="connector.change",
        kind="act",
        capability="connectors",
        params=ConnectorChangeParams,
        returns=ConnectorChangeReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "name_taken",
        ),
    ),
    "connector.check": CallRow(
        name="connector.check",
        kind="act",
        capability="connectors",
        params=ConnectorCheckParams,
        returns=ConnectorCheckReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "connector.sign_out": CallRow(
        name="connector.sign_out",
        kind="act",
        capability="connectors",
        params=ConnectorSignOutParams,
        returns=ConnectorSignOutReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "connector.remove": CallRow(
        name="connector.remove",
        kind="act",
        capability="connectors",
        params=ConnectorRemoveParams,
        returns=ConnectorRemoveReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "site.list": CallRow(
        name="site.list",
        kind="read",
        capability="sites",
        params=SiteListParams,
        returns=SiteListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "site.sign_out": CallRow(
        name="site.sign_out",
        kind="act",
        capability="sites",
        params=SiteSignOutParams,
        returns=SiteSignOutReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "site.took_sign_in": CallRow(
        name="site.took_sign_in",
        kind="act",
        capability="sites",
        params=SiteTookSignInParams,
        returns=SiteTookSignInReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "deleted.list": CallRow(
        name="deleted.list",
        kind="read",
        capability="deleted",
        params=DeletedListParams,
        returns=DeletedListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "deleted.bring_back": CallRow(
        name="deleted.bring_back",
        kind="act",
        capability="deleted",
        params=DeletedBringBackParams,
        returns=DeletedBringBackReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "deleted.empty": CallRow(
        name="deleted.empty",
        kind="act",
        capability="deleted",
        params=DeletedEmptyParams,
        returns=DeletedEmptyReturns,
        confirm="strong",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "record.events": CallRow(
        name="record.events",
        kind="read",
        capability="developer",
        params=RecordEventsParams,
        returns=RecordEventsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.sent": CallRow(
        name="record.sent",
        kind="read",
        capability="developer",
        params=RecordSentParams,
        returns=RecordSentReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.decisions": CallRow(
        name="record.decisions",
        kind="read",
        capability="developer",
        params=RecordDecisionsParams,
        returns=RecordDecisionsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.trace": CallRow(
        name="record.trace",
        kind="read",
        capability="developer",
        params=RecordTraceParams,
        returns=RecordTraceReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "session.trace": CallRow(
        name="session.trace",
        kind="read",
        capability="developer",
        params=SessionTraceParams,
        returns=SessionTraceReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.day": CallRow(
        name="record.day",
        kind="read",
        capability="developer",
        params=RecordDayParams,
        returns=RecordDayReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "machinery.get": CallRow(
        name="machinery.get",
        kind="read",
        capability="developer",
        params=MachineryGetParams,
        returns=MachineryGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.compare": CallRow(
        name="record.compare",
        kind="read",
        capability="reruns",
        params=RecordCompareParams,
        returns=RecordCompareReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "record.first_failure": CallRow(
        name="record.first_failure",
        kind="read",
        capability="reruns",
        params=RecordFirstFailureParams,
        returns=RecordFirstFailureReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "rerun.ask_again": CallRow(
        name="rerun.ask_again",
        kind="act",
        capability="reruns",
        params=RerunAskAgainParams,
        returns=RerunAskAgainReturns,
        confirm="service",
        safe_mode="refused",
        reasons=(
            "confirmation_needed",
            "cap_reached",
            "local_model_down",
            "goes_out",
        ),
    ),
    "rerun.from_step": CallRow(
        name="rerun.from_step",
        kind="act",
        capability="reruns",
        params=RerunFromStepParams,
        returns=RerunFromStepReturns,
        confirm="service",
        safe_mode="refused",
        reasons=(
            "confirmation_needed",
            "cap_reached",
            "local_model_down",
        ),
    ),
    "selftest.kill": CallRow(
        name="selftest.kill",
        kind="act",
        capability="self_tests",
        params=SelftestKillParams,
        returns=SelftestKillReturns,
        confirm="press",
        safe_mode="refused",
        reasons=("no_trial_copy",),
    ),
    "selftest.points": CallRow(
        name="selftest.points",
        kind="read",
        capability="self_tests",
        params=SelftestPointsParams,
        returns=SelftestPointsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "selftest.part": CallRow(
        name="selftest.part",
        kind="act",
        capability="self_tests",
        params=SelftestPartParams,
        returns=SelftestPartReturns,
        confirm="press",
        safe_mode="refused",
        reasons=("no_trial_copy",),
    ),
    "disk_folder.list": CallRow(
        name="disk_folder.list",
        kind="read",
        capability="disk_folders",
        params=DiskFolderListParams,
        returns=DiskFolderListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "disk_folder.close": CallRow(
        name="disk_folder.close",
        kind="act",
        capability="disk_folders",
        params=DiskFolderCloseParams,
        returns=DiskFolderCloseReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "document.type": CallRow(
        name="document.type",
        kind="act",
        capability="artifacts",
        params=DocumentTypeParams,
        returns=DocumentTypeReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "bad_change",
            "changed_since_shown",
        ),
    ),
    "folder.list": CallRow(
        name="folder.list",
        kind="read",
        capability="folders",
        params=FolderListParams,
        returns=FolderListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "folder.create": CallRow(
        name="folder.create",
        kind="act",
        capability="folders",
        params=FolderCreateParams,
        returns=FolderCreateReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "folder.rename": CallRow(
        name="folder.rename",
        kind="act",
        capability="folders",
        params=FolderRenameParams,
        returns=FolderRenameReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "folder.remove": CallRow(
        name="folder.remove",
        kind="act",
        capability="folders",
        params=FolderRemoveParams,
        returns=FolderRemoveReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "candidate.list": CallRow(
        name="candidate.list",
        kind="read",
        capability="improvement",
        params=CandidateListParams,
        returns=CandidateListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "candidate.get": CallRow(
        name="candidate.get",
        kind="read",
        capability="improvement",
        params=CandidateGetParams,
        returns=CandidateGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "candidate.try": CallRow(
        name="candidate.try",
        kind="act",
        capability="improvement",
        params=CandidateTryParams,
        returns=CandidateTryReturns,
        confirm="service",
        safe_mode="refused",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "loop_limit",
            "another_in_rollout",
        ),
    ),
    "candidate.promote": CallRow(
        name="candidate.promote",
        kind="act",
        capability="improvement",
        params=CandidatePromoteParams,
        returns=CandidatePromoteReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "stage_not_done",
        ),
    ),
    "candidate.withdraw": CallRow(
        name="candidate.withdraw",
        kind="act",
        capability="improvement",
        params=CandidateWithdrawParams,
        returns=CandidateWithdrawReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "improvement.get": CallRow(
        name="improvement.get",
        kind="read",
        capability="improvement",
        params=ImprovementGetParams,
        returns=ImprovementGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "improvement.go_back": CallRow(
        name="improvement.go_back",
        kind="act",
        capability="improvement",
        params=ImprovementGoBackParams,
        returns=ImprovementGoBackReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "improvement.set": CallRow(
        name="improvement.set",
        kind="act",
        capability="improvement",
        params=ImprovementSetParams,
        returns=ImprovementSetReturns,
        confirm="service",
        safe_mode="works",
        reasons=("confirmation_needed",),
    ),
    "config.list": CallRow(
        name="config.list",
        kind="read",
        capability="configs",
        params=ConfigListParams,
        returns=ConfigListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "config.diff": CallRow(
        name="config.diff",
        kind="read",
        capability="configs",
        params=ConfigDiffParams,
        returns=ConfigDiffReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "config.use_draft": CallRow(
        name="config.use_draft",
        kind="act",
        capability="configs",
        params=ConfigUseDraftParams,
        returns=ConfigUseDraftReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_draft",
        ),
    ),
    "experiment.list": CallRow(
        name="experiment.list",
        kind="read",
        capability="experiments",
        params=ExperimentListParams,
        returns=ExperimentListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "experiment.get": CallRow(
        name="experiment.get",
        kind="read",
        capability="experiments",
        params=ExperimentGetParams,
        returns=ExperimentGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "activity.board": CallRow(
        name="activity.board",
        kind="read",
        capability="jobs",
        params=ActivityBoardParams,
        returns=ActivityBoardReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.list": CallRow(
        name="job.list",
        kind="read",
        capability="jobs",
        params=JobListParams,
        returns=JobListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.get": CallRow(
        name="job.get",
        kind="read",
        capability="jobs",
        params=JobGetParams,
        returns=JobGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.newest": CallRow(
        name="job.newest",
        kind="read",
        capability="jobs",
        params=JobNewestParams,
        returns=JobNewestReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.runs": CallRow(
        name="job.runs",
        kind="read",
        capability="jobs",
        params=JobRunsParams,
        returns=JobRunsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.day": CallRow(
        name="job.day",
        kind="read",
        capability="jobs",
        params=JobDayParams,
        returns=JobDayReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.use": CallRow(
        name="job.use",
        kind="read",
        capability="jobs",
        params=JobUseParams,
        returns=JobUseReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "job.run_now": CallRow(
        name="job.run_now",
        kind="act",
        capability="jobs",
        params=JobRunNowParams,
        returns=JobRunNowReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "cap_reached",
            "local_model_down",
            "job_running",
        ),
    ),
    "job.skip": CallRow(
        name="job.skip",
        kind="act",
        capability="jobs",
        params=JobSkipParams,
        returns=JobSkipReturns,
        confirm="press",
        safe_mode="works",
        reasons=("job_running",),
    ),
    "job.use_account": CallRow(
        name="job.use_account",
        kind="act",
        capability="connectors",
        params=JobUseAccountParams,
        returns=JobUseAccountReturns,
        confirm="strong",
        safe_mode="refused",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "job.go_without": CallRow(
        name="job.go_without",
        kind="act",
        capability="jobs",
        params=JobGoWithoutParams,
        returns=JobGoWithoutReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "job.pause": CallRow(
        name="job.pause",
        kind="act",
        capability="jobs",
        params=JobPauseParams,
        returns=JobPauseReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "bad_job",
            "changed_since_shown",
        ),
    ),
    "job.end": CallRow(
        name="job.end",
        kind="act",
        capability="jobs",
        params=JobEndParams,
        returns=JobEndReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "job.keep_on": CallRow(
        name="job.keep_on",
        kind="act",
        capability="jobs",
        params=JobKeepOnParams,
        returns=JobKeepOnReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "job.use_model": CallRow(
        name="job.use_model",
        kind="act",
        capability="jobs",
        params=JobUseModelParams,
        returns=JobUseModelReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "no_key",
            "bad_job",
            "goes_out",
            "changed_since_shown",
        ),
    ),
    "job.put_back": CallRow(
        name="job.put_back",
        kind="act",
        capability="jobs",
        params=JobPutBackParams,
        returns=JobPutBackReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "no_such",
            "goes_out",
            "no_key",
            "bad_job",
        ),
    ),
    "job.arrange": CallRow(
        name="job.arrange",
        kind="act",
        capability="jobs",
        params=JobArrangeParams,
        returns=JobArrangeReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "bad_job",
            "changed_since_shown",
            "no_such",
        ),
    ),
    "job.untell": CallRow(
        name="job.untell",
        kind="act",
        capability="jobs",
        params=JobUntellParams,
        returns=JobUntellReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "bad_job",
            "changed_since_shown",
            "no_such",
        ),
    ),
    "job.resume": CallRow(
        name="job.resume",
        kind="act",
        capability="jobs",
        params=JobResumeParams,
        returns=JobResumeReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "job.watch_again": CallRow(
        name="job.watch_again",
        kind="act",
        capability="jobs",
        params=JobWatchAgainParams,
        returns=JobWatchAgainReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "bad_job",
            "changed_since_shown",
        ),
    ),
    "job.remove": CallRow(
        name="job.remove",
        kind="act",
        capability="job_edit",
        params=JobRemoveParams,
        returns=JobRemoveReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "job_running",
            "run_open",
            "bad_job",
        ),
    ),
    "job.draft": CallRow(
        name="job.draft",
        kind="act",
        capability="job_edit",
        params=JobDraftParams,
        returns=JobDraftReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "bad_job",
            "goes_out",
            "cap_reached",
            "local_model_down",
        ),
    ),
    "job.save": CallRow(
        name="job.save",
        kind="act",
        capability="job_edit",
        params=JobSaveParams,
        returns=JobSaveReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "check_not_ready",
        ),
    ),
    "job.discard_draft": CallRow(
        name="job.discard_draft",
        kind="act",
        capability="job_edit",
        params=JobDiscardDraftParams,
        returns=JobDiscardDraftReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "check.get": CallRow(
        name="check.get",
        kind="read",
        capability="checks",
        params=CheckGetParams,
        returns=CheckGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "check.try": CallRow(
        name="check.try",
        kind="act",
        capability="checks",
        params=CheckTryParams,
        returns=CheckTryReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(),
    ),
    "audit.sample": CallRow(
        name="audit.sample",
        kind="read",
        capability="audit",
        params=AuditSampleParams,
        returns=AuditSampleReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "audit.label": CallRow(
        name="audit.label",
        kind="act",
        capability="audit",
        params=AuditLabelParams,
        returns=AuditLabelReturns,
        confirm="press",
        safe_mode="works",
        reasons=("already_labelled",),
    ),
    "job.rehearse": CallRow(
        name="job.rehearse",
        kind="act",
        capability="rehearsal",
        params=JobRehearseParams,
        returns=JobRehearseReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "cap_reached",
            "local_model_down",
        ),
    ),
    "secret.list": CallRow(
        name="secret.list",
        kind="read",
        capability="secrets",
        params=SecretListParams,
        returns=SecretListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "secret.took": CallRow(
        name="secret.took",
        kind="act",
        capability="secrets",
        params=SecretTookParams,
        returns=SecretTookReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "secret.scan": CallRow(
        name="secret.scan",
        kind="act",
        capability="secrets",
        params=SecretScanParams,
        returns=SecretScanReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "key.list": CallRow(
        name="key.list",
        kind="read",
        capability="signed_confirmation",
        params=KeyListParams,
        returns=KeyListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "key.offer": CallRow(
        name="key.offer",
        kind="act",
        capability="signed_confirmation",
        params=KeyOfferParams,
        returns=KeyOfferReturns,
        confirm="none",
        safe_mode="works",
        reasons=("bad_request",),
    ),
    "key.enroll": CallRow(
        name="key.enroll",
        kind="act",
        capability="signed_confirmation",
        params=KeyEnrollParams,
        returns=KeyEnrollReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "not_anchored",
            "proof_refused",
            "challenge_gone",
        ),
    ),
    "key.took": CallRow(
        name="key.took",
        kind="act",
        capability="signed_confirmation",
        params=KeyTookParams,
        returns=KeyTookReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "link.hello": CallRow(
        name="link.hello",
        kind="hello",
        capability="link",
        params=LinkHelloParams,
        returns=LinkHelloReturns,
        confirm=None,
        safe_mode=None,
        reasons=("version_not_spoken",),
    ),
    "status.get": CallRow(
        name="status.get",
        kind="read",
        capability="link",
        params=StatusGetParams,
        returns=StatusGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "watch.open": CallRow(
        name="watch.open",
        kind="watch",
        capability="watch",
        params=WatchOpenParams,
        returns=WatchOpenReturns,
        confirm=None,
        safe_mode=None,
        reasons=("already_watching",),
    ),
    "watch.close": CallRow(
        name="watch.close",
        kind="watch",
        capability="watch",
        params=WatchCloseParams,
        returns=WatchCloseReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "operation.list": CallRow(
        name="operation.list",
        kind="read",
        capability="operations",
        params=OperationListParams,
        returns=OperationListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "operation.get": CallRow(
        name="operation.get",
        kind="read",
        capability="operations",
        params=OperationGetParams,
        returns=OperationGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "operation.cancel": CallRow(
        name="operation.cancel",
        kind="act",
        capability="operations",
        params=OperationCancelParams,
        returns=OperationCancelReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "link.find": CallRow(
        name="link.find",
        kind="read",
        capability="links",
        params=LinkFindParams,
        returns=LinkFindReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "link.list": CallRow(
        name="link.list",
        kind="read",
        capability="links",
        params=LinkListParams,
        returns=LinkListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.links": CallRow(
        name="artifact.links",
        kind="read",
        capability="links",
        params=ArtifactLinksParams,
        returns=ArtifactLinksReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "memory.list": CallRow(
        name="memory.list",
        kind="read",
        capability="memory",
        params=MemoryListParams,
        returns=MemoryListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "memory.get": CallRow(
        name="memory.get",
        kind="read",
        capability="memory",
        params=MemoryGetParams,
        returns=MemoryGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "memory.add": CallRow(
        name="memory.add",
        kind="act",
        capability="memory",
        params=MemoryAddParams,
        returns=MemoryAddReturns,
        confirm="press",
        safe_mode="works",
        reasons=(
            "bad_fact",
            "changed_since_shown",
        ),
    ),
    "memory.decide": CallRow(
        name="memory.decide",
        kind="act",
        capability="memory",
        params=MemoryDecideParams,
        returns=MemoryDecideReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "memory.confirm": CallRow(
        name="memory.confirm",
        kind="act",
        capability="memory",
        params=MemoryConfirmParams,
        returns=MemoryConfirmReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "memory.use_in_every_chat": CallRow(
        name="memory.use_in_every_chat",
        kind="act",
        capability="memory",
        params=MemoryUseInEveryChatParams,
        returns=MemoryUseInEveryChatReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "memory.forget": CallRow(
        name="memory.forget",
        kind="act",
        capability="memory",
        params=MemoryForgetParams,
        returns=MemoryForgetReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "memory.bring_back": CallRow(
        name="memory.bring_back",
        kind="act",
        capability="memory",
        params=MemoryBringBackParams,
        returns=MemoryBringBackReturns,
        confirm="press",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "memory.test": CallRow(
        name="memory.test",
        kind="act",
        capability="memory_test",
        params=MemoryTestParams,
        returns=MemoryTestReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "cap_reached",
            "local_model_down",
        ),
    ),
    "memory.test_last": CallRow(
        name="memory.test_last",
        kind="read",
        capability="memory_test",
        params=MemoryTestLastParams,
        returns=MemoryTestLastReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.list": CallRow(
        name="model.list",
        kind="read",
        capability="models",
        params=ModelListParams,
        returns=ModelListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.choose": CallRow(
        name="model.choose",
        kind="act",
        capability="models",
        params=ModelChooseParams,
        returns=ModelChooseReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "no_key",
            "no_local_model",
        ),
    ),
    "model.assign": CallRow(
        name="model.assign",
        kind="act",
        capability="models",
        params=ModelAssignParams,
        returns=ModelAssignReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "no_key",
        ),
    ),
    "model.on_apps": CallRow(
        name="model.on_apps",
        kind="read",
        capability="models",
        params=ModelOnAppsParams,
        returns=ModelOnAppsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.assign_from_app": CallRow(
        name="model.assign_from_app",
        kind="act",
        capability="models",
        params=ModelAssignFromAppParams,
        returns=ModelAssignFromAppReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "model.providers": CallRow(
        name="model.providers",
        kind="read",
        capability="models",
        params=ModelProvidersParams,
        returns=ModelProvidersReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.other_providers": CallRow(
        name="model.other_providers",
        kind="read",
        capability="models",
        params=ModelOtherProvidersParams,
        returns=ModelOtherProvidersReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.assign_from_provider": CallRow(
        name="model.assign_from_provider",
        kind="act",
        capability="models",
        params=ModelAssignFromProviderParams,
        returns=ModelAssignFromProviderReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "no_key",
            "failed_try",
        ),
    ),
    "model.suggest": CallRow(
        name="model.suggest",
        kind="read",
        capability="models",
        params=ModelSuggestParams,
        returns=ModelSuggestReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.search": CallRow(
        name="model.search",
        kind="read",
        capability="models",
        params=ModelSearchParams,
        returns=ModelSearchReturns,
        confirm=None,
        safe_mode=None,
        reasons=("hugging_face_down",),
    ),
    "model.downloads": CallRow(
        name="model.downloads",
        kind="read",
        capability="models",
        params=ModelDownloadsParams,
        returns=ModelDownloadsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.download": CallRow(
        name="model.download",
        kind="act",
        capability="models",
        params=ModelDownloadParams,
        returns=ModelDownloadReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "model.cancel_download": CallRow(
        name="model.cancel_download",
        kind="act",
        capability="models",
        params=ModelCancelDownloadParams,
        returns=ModelCancelDownloadReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "model.delete_file": CallRow(
        name="model.delete_file",
        kind="act",
        capability="models",
        params=ModelDeleteFileParams,
        returns=ModelDeleteFileReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "model.rename": CallRow(
        name="model.rename",
        kind="act",
        capability="models",
        params=ModelRenameParams,
        returns=ModelRenameReturns,
        confirm="none",
        safe_mode="works",
        reasons=("changed_since_shown",),
    ),
    "model.compare": CallRow(
        name="model.compare",
        kind="act",
        capability="models",
        params=ModelCompareParams,
        returns=ModelCompareReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(),
    ),
    "model.compared": CallRow(
        name="model.compared",
        kind="read",
        capability="models",
        params=ModelComparedParams,
        returns=ModelComparedReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.tests": CallRow(
        name="model.tests",
        kind="read",
        capability="models",
        params=ModelTestsParams,
        returns=ModelTestsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "model.test": CallRow(
        name="model.test",
        kind="act",
        capability="models",
        params=ModelTestParams,
        returns=ModelTestReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(),
    ),
    "model.stop_test": CallRow(
        name="model.stop_test",
        kind="act",
        capability="models",
        params=ModelStopTestParams,
        returns=ModelStopTestReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "page_layout.wanted": CallRow(
        name="page_layout.wanted",
        kind="read",
        capability="page_layouts",
        params=PageLayoutWantedParams,
        returns=PageLayoutWantedReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "page_layout.answer": CallRow(
        name="page_layout.answer",
        kind="act",
        capability="page_layouts",
        params=PageLayoutAnswerParams,
        returns=PageLayoutAnswerReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "page.rows": CallRow(
        name="page.rows",
        kind="read",
        capability="artifacts",
        params=PageRowsParams,
        returns=PageRowsReturns,
        confirm=None,
        safe_mode=None,
        reasons=("not_worked_out",),
    ),
    "page.save": CallRow(
        name="page.save",
        kind="act",
        capability="artifacts",
        params=PageSaveParams,
        returns=PageSaveReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "bad_change",
            "changed_since_shown",
        ),
    ),
    "page.broke": CallRow(
        name="page.broke",
        kind="act",
        capability="artifacts",
        params=PageBrokeParams,
        returns=PageBrokeReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "page.behind": CallRow(
        name="page.behind",
        kind="read",
        capability="artifacts",
        params=PageBehindParams,
        returns=PageBehindReturns,
        confirm=None,
        safe_mode=None,
        reasons=("not_worked_out",),
    ),
    "work.pause": CallRow(
        name="work.pause",
        kind="act",
        capability="pause_work",
        params=WorkPauseParams,
        returns=WorkPauseReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "work.resume": CallRow(
        name="work.resume",
        kind="act",
        capability="pause_work",
        params=WorkResumeParams,
        returns=WorkResumeReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "phone.get": CallRow(
        name="phone.get",
        kind="read",
        capability="phone",
        params=PhoneGetParams,
        returns=PhoneGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "phone.pair": CallRow(
        name="phone.pair",
        kind="act",
        capability="phone",
        params=PhonePairParams,
        returns=PhonePairReturns,
        confirm="strong",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "no_token",
        ),
    ),
    "phone.unpair": CallRow(
        name="phone.unpair",
        kind="act",
        capability="phone",
        params=PhoneUnpairParams,
        returns=PhoneUnpairReturns,
        confirm="press",
        safe_mode="works",
        reasons=(),
    ),
    "privacy.left": CallRow(
        name="privacy.left",
        kind="read",
        capability="privacy",
        params=PrivacyLeftParams,
        returns=PrivacyLeftReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "privacy.keep_here": CallRow(
        name="privacy.keep_here",
        kind="read",
        capability="privacy",
        params=PrivacyKeepHereParams,
        returns=PrivacyKeepHereReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "privacy.set_keep_here": CallRow(
        name="privacy.set_keep_here",
        kind="act",
        capability="privacy",
        params=PrivacySetKeepHereParams,
        returns=PrivacySetKeepHereReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "protection.list": CallRow(
        name="protection.list",
        kind="read",
        capability="protections",
        params=ProtectionListParams,
        returns=ProtectionListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "protection.drill": CallRow(
        name="protection.drill",
        kind="act",
        capability="protections",
        params=ProtectionDrillParams,
        returns=ProtectionDrillReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(),
    ),
    "question.answer": CallRow(
        name="question.answer",
        kind="act",
        capability="sessions",
        params=QuestionAnswerParams,
        returns=QuestionAnswerReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "not_open",
            "proof_needed",
            "proof_refused",
            "changed_since_shown",
            "bad_setting",
            "changes_do_not_fit",
        ),
    ),
    "question.with_changes": CallRow(
        name="question.with_changes",
        kind="read",
        capability="sessions",
        params=QuestionWithChangesParams,
        returns=QuestionWithChangesReturns,
        confirm=None,
        safe_mode=None,
        reasons=(
            "not_open",
            "changed_since_shown",
            "changes_do_not_fit",
        ),
    ),
    "question.history": CallRow(
        name="question.history",
        kind="read",
        capability="sessions",
        params=QuestionHistoryParams,
        returns=QuestionHistoryReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "run.get": CallRow(
        name="run.get",
        kind="read",
        capability="sessions",
        params=RunGetParams,
        returns=RunGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "run.step": CallRow(
        name="run.step",
        kind="read",
        capability="run_record",
        params=RunStepParams,
        returns=RunStepReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "run.changes": CallRow(
        name="run.changes",
        kind="read",
        capability="run_record",
        params=RunChangesParams,
        returns=RunChangesReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "run.change": CallRow(
        name="run.change",
        kind="read",
        capability="run_record",
        params=RunChangeParams,
        returns=RunChangeReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "run.mark_seen": CallRow(
        name="run.mark_seen",
        kind="act",
        capability="sessions",
        params=RunMarkSeenParams,
        returns=RunMarkSeenReturns,
        confirm="none",
        safe_mode="works",
        reasons=(),
    ),
    "run.again": CallRow(
        name="run.again",
        kind="act",
        capability="sessions",
        params=RunAgainParams,
        returns=RunAgainReturns,
        confirm="press",
        safe_mode="refused",
        reasons=(
            "cap_reached",
            "local_model_down",
        ),
    ),
    "undo.plan": CallRow(
        name="undo.plan",
        kind="read",
        capability="undo",
        params=UndoPlanParams,
        returns=UndoPlanReturns,
        confirm=None,
        safe_mode=None,
        reasons=("run_open",),
    ),
    "undo.apply": CallRow(
        name="undo.apply",
        kind="act",
        capability="undo",
        params=UndoApplyParams,
        returns=UndoApplyReturns,
        confirm="service",
        safe_mode="refused",
        reasons=(
            "changed_since_shown",
            "run_open",
        ),
    ),
    "record.blob": CallRow(
        name="record.blob",
        kind="read",
        capability="run_record",
        params=RecordBlobParams,
        returns=RecordBlobReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "sent.list": CallRow(
        name="sent.list",
        kind="read",
        capability="run_record",
        params=SentListParams,
        returns=SentListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "sent.get": CallRow(
        name="sent.get",
        kind="read",
        capability="run_record",
        params=SentGetParams,
        returns=SentGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "search.find": CallRow(
        name="search.find",
        kind="read",
        capability="manage_sessions",
        params=SearchFindParams,
        returns=SearchFindReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.send": CallRow(
        name="artifact.send",
        kind="act",
        capability="artifacts",
        params=ArtifactSendParams,
        returns=ArtifactSendReturns,
        confirm="none",
        safe_mode="refused",
        reasons=(
            "no_account",
            "all_kept_here",
            "not_worked_out",
            "bad_change",
            "run_open",
        ),
    ),
    "artifact.sends": CallRow(
        name="artifact.sends",
        kind="read",
        capability="artifacts",
        params=ArtifactSendsParams,
        returns=ArtifactSendsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.came_back": CallRow(
        name="artifact.came_back",
        kind="read",
        capability="files",
        params=ArtifactCameBackParams,
        returns=ArtifactCameBackReturns,
        confirm=None,
        safe_mode=None,
        reasons=(
            "not_brought_back",
            "no_account",
        ),
    ),
    "artifact.sent_file": CallRow(
        name="artifact.sent_file",
        kind="read",
        capability="artifacts",
        params=ArtifactSentFileParams,
        returns=ArtifactSentFileReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "artifact.settle": CallRow(
        name="artifact.settle",
        kind="act",
        capability="files",
        params=ArtifactSettleParams,
        returns=ArtifactSettleReturns,
        confirm="none",
        safe_mode="works",
        reasons=(
            "changed_since_shown",
            "bad_change",
            "not_brought_back",
        ),
    ),
    "settings.get": CallRow(
        name="settings.get",
        kind="read",
        capability="settings",
        params=SettingsGetParams,
        returns=SettingsGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "settings.set": CallRow(
        name="settings.set",
        kind="act",
        capability="settings",
        params=SettingsSetParams,
        returns=SettingsSetReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_setting",
        ),
    ),
    "rule.list": CallRow(
        name="rule.list",
        kind="read",
        capability="rules",
        params=RuleListParams,
        returns=RuleListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "permission.set": CallRow(
        name="permission.set",
        kind="act",
        capability="rules",
        params=PermissionSetParams,
        returns=PermissionSetReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_setting",
        ),
    ),
    "rule.remove": CallRow(
        name="rule.remove",
        kind="act",
        capability="rules",
        params=RuleRemoveParams,
        returns=RuleRemoveReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
        ),
    ),
    "instructions.get": CallRow(
        name="instructions.get",
        kind="read",
        capability="rules",
        params=InstructionsGetParams,
        returns=InstructionsGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "instructions.save": CallRow(
        name="instructions.save",
        kind="act",
        capability="rules",
        params=InstructionsSaveParams,
        returns=InstructionsSaveReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_setting",
        ),
    ),
    "sheet.values": CallRow(
        name="sheet.values",
        kind="read",
        capability="artifacts",
        params=SheetValuesParams,
        returns=SheetValuesReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "sheet.behind": CallRow(
        name="sheet.behind",
        kind="read",
        capability="artifacts",
        params=SheetBehindParams,
        returns=SheetBehindReturns,
        confirm=None,
        safe_mode=None,
        reasons=("not_worked_out",),
    ),
    "sheet.choices": CallRow(
        name="sheet.choices",
        kind="read",
        capability="artifacts",
        params=SheetChoicesParams,
        returns=SheetChoicesReturns,
        confirm=None,
        safe_mode=None,
        reasons=("not_worked_out",),
    ),
    "artifact.file": CallRow(
        name="artifact.file",
        kind="read",
        capability="artifacts",
        params=ArtifactFileParams,
        returns=ArtifactFileReturns,
        confirm=None,
        safe_mode=None,
        reasons=("not_worked_out",),
    ),
    "skill.list": CallRow(
        name="skill.list",
        kind="read",
        capability="skills",
        params=SkillListParams,
        returns=SkillListReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "skill.get": CallRow(
        name="skill.get",
        kind="read",
        capability="skills",
        params=SkillGetParams,
        returns=SkillGetReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "skill.save": CallRow(
        name="skill.save",
        kind="act",
        capability="skills",
        params=SkillSaveParams,
        returns=SkillSaveReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_skill",
        ),
    ),
    "skill.go_back": CallRow(
        name="skill.go_back",
        kind="act",
        capability="skills",
        params=SkillGoBackParams,
        returns=SkillGoBackReturns,
        confirm="service",
        safe_mode="works",
        reasons=("confirmation_needed",),
    ),
    "skill.switch": CallRow(
        name="skill.switch",
        kind="act",
        capability="skills",
        params=SkillSwitchParams,
        returns=SkillSwitchReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_skill",
        ),
    ),
    "skill.let_out": CallRow(
        name="skill.let_out",
        kind="act",
        capability="skills",
        params=SkillLetOutParams,
        returns=SkillLetOutReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_skill",
        ),
    ),
    "skill.remove": CallRow(
        name="skill.remove",
        kind="act",
        capability="skills",
        params=SkillRemoveParams,
        returns=SkillRemoveReturns,
        confirm="service",
        safe_mode="works",
        reasons=("confirmation_needed",),
    ),
    "skill.look_link": CallRow(
        name="skill.look_link",
        kind="read",
        capability="skill_adding",
        params=SkillLookLinkParams,
        returns=SkillLookLinkReturns,
        confirm=None,
        safe_mode=None,
        reasons=("no_skill_there",),
    ),
    "skill.look_file": CallRow(
        name="skill.look_file",
        kind="read",
        capability="skill_adding",
        params=SkillLookFileParams,
        returns=SkillLookFileReturns,
        confirm=None,
        safe_mode=None,
        reasons=("no_skill_there",),
    ),
    "skill.add": CallRow(
        name="skill.add",
        kind="act",
        capability="skill_adding",
        params=SkillAddParams,
        returns=SkillAddReturns,
        confirm="service",
        safe_mode="works",
        reasons=(
            "confirmation_needed",
            "changed_since_shown",
            "bad_skill",
            "no_such",
        ),
    ),
    "usage.limits": CallRow(
        name="usage.limits",
        kind="read",
        capability="usage",
        params=UsageLimitsParams,
        returns=UsageLimitsReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "usage.view": CallRow(
        name="usage.view",
        kind="read",
        capability="usage",
        params=UsageViewParams,
        returns=UsageViewReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "usage.set_limits": CallRow(
        name="usage.set_limits",
        kind="act",
        capability="usage",
        params=UsageSetLimitsParams,
        returns=UsageSetLimitsReturns,
        confirm="none",
        safe_mode="works",
        reasons=("bad_setting",),
    ),
    "usage.chat": CallRow(
        name="usage.chat",
        kind="read",
        capability="usage",
        params=UsageChatParams,
        returns=UsageChatReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
    "usage.answer": CallRow(
        name="usage.answer",
        kind="read",
        capability="usage",
        params=UsageAnswerParams,
        returns=UsageAnswerReturns,
        confirm=None,
        safe_mode=None,
        reasons=(),
    ),
}

# Every stream message's params, by name.
MESSAGES = {
    "watch.changes": WatchChangesParams,
    "watch.caught_up": WatchCaughtUpParams,
    "watch.signal": WatchSignalParams,
}

# Every capability, by name.
CAPABILITIES = {
    "artifacts": CapabilityRow(
        "artifacts",
        (
            "artifact.get",
            "artifact.change",
            "artifact.look",
            "artifact.look_up",
            "artifact.update_now",
            "artifact.comments",
            "session.comments",
            "artifact.comment",
            "artifact.comment_reply",
            "artifact.comment_keep",
            "artifact.comment_undo",
            "artifact.comment_delete",
            "artifact.all",
            "artifact.list",
            "artifact.of_chat",
            "artifact.versions",
            "artifact.go_back",
            "artifact.rename",
            "artifact.delete",
            "document.type",
            "page.rows",
            "page.save",
            "page.broke",
            "page.behind",
            "artifact.send",
            "artifact.sends",
            "artifact.sent_file",
            "sheet.values",
            "sheet.behind",
            "sheet.choices",
            "artifact.file",
        ),
        ("sessions",),
    ),
    "notices": CapabilityRow("notices", ("notice.list",), ("watch",)),
    "sessions": CapabilityRow(
        "sessions",
        (
            "session.list",
            "session.get",
            "session.timeline",
            "session.start",
            "session.send",
            "session.decline_offer",
            "session.stop",
            "session.waiting",
            "question.answer",
            "question.with_changes",
            "question.history",
            "run.get",
            "run.mark_seen",
            "run.again",
        ),
        ("watch",),
    ),
    "images": CapabilityRow(
        "images",
        ("image.add",),
        (
            "sessions",
            "run_record",
        ),
    ),
    "files": CapabilityRow(
        "files",
        (
            "file.add",
            "artifact.came_back",
            "artifact.settle",
        ),
        (
            "sessions",
            "run_record",
        ),
    ),
    "reply_place": CapabilityRow("reply_place", ("session.move",), ("sessions",)),
    "manage_sessions": CapabilityRow(
        "manage_sessions",
        (
            "session.rename",
            "session.file",
            "session.export",
            "session.delete",
            "search.find",
        ),
        ("sessions",),
    ),
    "modes": CapabilityRow("modes", ("session.set_mode",), ("sessions",)),
    "chat_model": CapabilityRow(
        "chat_model",
        (
            "session.set_model",
            "session.set_answering",
        ),
        (
            "sessions",
            "models",
        ),
    ),
    "safe_mode_messages": CapabilityRow(
        "safe_mode_messages",
        (
            "session.take_back",
            "service.resume",
        ),
        ("sessions",),
    ),
    "coding": CapabilityRow(
        "coding",
        (
            "code.start",
            "code.review",
            "code.carry_on",
            "copy.list",
            "copy.changes",
            "copy.discard",
            "repo.list",
        ),
        ("sessions",),
    ),
    "connectors": CapabilityRow(
        "connectors",
        (
            "connector.list",
            "connector.get",
            "connector.add",
            "connector.approve",
            "connector.set_answers",
            "connector.change",
            "connector.check",
            "connector.sign_out",
            "connector.remove",
            "job.use_account",
        ),
        ("sessions",),
    ),
    "sites": CapabilityRow(
        "sites",
        (
            "site.list",
            "site.sign_out",
            "site.took_sign_in",
        ),
        ("sessions",),
    ),
    "deleted": CapabilityRow(
        "deleted",
        (
            "deleted.list",
            "deleted.bring_back",
            "deleted.empty",
        ),
        ("sessions",),
    ),
    "developer": CapabilityRow(
        "developer",
        (
            "record.events",
            "record.sent",
            "record.decisions",
            "record.trace",
            "session.trace",
            "record.day",
            "machinery.get",
        ),
        ("run_record",),
    ),
    "reruns": CapabilityRow(
        "reruns",
        (
            "record.compare",
            "record.first_failure",
            "rerun.ask_again",
            "rerun.from_step",
        ),
        (
            "developer",
            "operations",
            "rehearsal",
        ),
    ),
    "self_tests": CapabilityRow(
        "self_tests",
        (
            "selftest.kill",
            "selftest.points",
            "selftest.part",
        ),
        (
            "developer",
            "operations",
        ),
    ),
    "disk_folders": CapabilityRow(
        "disk_folders",
        (
            "disk_folder.list",
            "disk_folder.close",
        ),
        ("sessions",),
    ),
    "folders": CapabilityRow(
        "folders",
        (
            "folder.list",
            "folder.create",
            "folder.rename",
            "folder.remove",
        ),
        ("sessions",),
    ),
    "improvement": CapabilityRow(
        "improvement",
        (
            "candidate.list",
            "candidate.get",
            "candidate.try",
            "candidate.promote",
            "candidate.withdraw",
            "improvement.get",
            "improvement.go_back",
            "improvement.set",
        ),
        (
            "sessions",
            "notices",
        ),
    ),
    "configs": CapabilityRow(
        "configs",
        (
            "config.list",
            "config.diff",
            "config.use_draft",
        ),
        ("sessions",),
    ),
    "experiments": CapabilityRow(
        "experiments",
        (
            "experiment.list",
            "experiment.get",
        ),
        ("sessions",),
    ),
    "jobs": CapabilityRow(
        "jobs",
        (
            "activity.board",
            "job.list",
            "job.get",
            "job.newest",
            "job.runs",
            "job.day",
            "job.use",
            "job.run_now",
            "job.skip",
            "job.go_without",
            "job.pause",
            "job.end",
            "job.keep_on",
            "job.use_model",
            "job.put_back",
            "job.arrange",
            "job.untell",
            "job.resume",
            "job.watch_again",
        ),
        ("sessions",),
    ),
    "job_edit": CapabilityRow(
        "job_edit",
        (
            "job.remove",
            "job.draft",
            "job.save",
            "job.discard_draft",
        ),
        (
            "jobs",
            "operations",
        ),
    ),
    "checks": CapabilityRow(
        "checks",
        (
            "check.get",
            "check.try",
        ),
        (
            "jobs",
            "operations",
        ),
    ),
    "audit": CapabilityRow(
        "audit",
        (
            "audit.sample",
            "audit.label",
        ),
        ("sessions",),
    ),
    "rehearsal": CapabilityRow(
        "rehearsal",
        ("job.rehearse",),
        (
            "jobs",
            "operations",
        ),
    ),
    "signed_confirmation": CapabilityRow(
        "signed_confirmation",
        (
            "key.list",
            "key.offer",
            "key.enroll",
            "key.took",
        ),
        (
            "sessions",
            "protections",
        ),
    ),
    "secrets": CapabilityRow(
        "secrets",
        (
            "secret.list",
            "secret.took",
            "secret.scan",
        ),
        ("link",),
    ),
    "link": CapabilityRow(
        "link",
        (
            "link.hello",
            "status.get",
        ),
        (),
    ),
    "watch": CapabilityRow(
        "watch",
        (
            "delivery.shown",
            "attention.list",
            "attention.put_off",
            "attention.bring_back",
            "watch.open",
            "watch.close",
        ),
        ("link",),
    ),
    "operations": CapabilityRow(
        "operations",
        (
            "operation.list",
            "operation.get",
            "operation.cancel",
        ),
        ("watch",),
    ),
    "links": CapabilityRow(
        "links",
        (
            "link.find",
            "link.list",
            "artifact.links",
        ),
        (
            "sessions",
            "manage_sessions",
            "memory",
            "artifacts",
        ),
    ),
    "memory": CapabilityRow(
        "memory",
        (
            "memory.list",
            "memory.get",
            "memory.add",
            "memory.decide",
            "memory.confirm",
            "memory.use_in_every_chat",
            "memory.forget",
            "memory.bring_back",
        ),
        ("sessions",),
    ),
    "memory_test": CapabilityRow(
        "memory_test",
        (
            "memory.test",
            "memory.test_last",
        ),
        (
            "memory",
            "operations",
        ),
    ),
    "models": CapabilityRow(
        "models",
        (
            "model.list",
            "model.choose",
            "model.assign",
            "model.on_apps",
            "model.assign_from_app",
            "model.providers",
            "model.other_providers",
            "model.assign_from_provider",
            "model.suggest",
            "model.search",
            "model.downloads",
            "model.download",
            "model.cancel_download",
            "model.delete_file",
            "model.rename",
            "model.compare",
            "model.compared",
            "model.tests",
            "model.test",
            "model.stop_test",
        ),
        ("settings",),
    ),
    "page_layouts": CapabilityRow(
        "page_layouts",
        (
            "page_layout.wanted",
            "page_layout.answer",
        ),
        (
            "artifacts",
            "watch",
        ),
    ),
    "pause_work": CapabilityRow(
        "pause_work",
        (
            "work.pause",
            "work.resume",
        ),
        ("link",),
    ),
    "phone": CapabilityRow(
        "phone",
        (
            "phone.get",
            "phone.pair",
            "phone.unpair",
        ),
        (
            "settings",
            "notices",
        ),
    ),
    "privacy": CapabilityRow(
        "privacy",
        (
            "privacy.left",
            "privacy.keep_here",
            "privacy.set_keep_here",
        ),
        ("sessions",),
    ),
    "protections": CapabilityRow(
        "protections",
        (
            "protection.list",
            "protection.drill",
        ),
        (
            "sessions",
            "operations",
        ),
    ),
    "run_record": CapabilityRow(
        "run_record",
        (
            "run.step",
            "run.changes",
            "run.change",
            "record.blob",
            "sent.list",
            "sent.get",
        ),
        ("sessions",),
    ),
    "undo": CapabilityRow(
        "undo",
        (
            "undo.plan",
            "undo.apply",
        ),
        ("sessions",),
    ),
    "settings": CapabilityRow(
        "settings",
        (
            "settings.get",
            "settings.set",
        ),
        ("sessions",),
    ),
    "rules": CapabilityRow(
        "rules",
        (
            "rule.list",
            "permission.set",
            "rule.remove",
            "instructions.get",
            "instructions.save",
        ),
        ("settings",),
    ),
    "skills": CapabilityRow(
        "skills",
        (
            "skill.list",
            "skill.get",
            "skill.save",
            "skill.go_back",
            "skill.switch",
            "skill.let_out",
            "skill.remove",
        ),
        ("sessions",),
    ),
    "skill_adding": CapabilityRow(
        "skill_adding",
        (
            "skill.look_link",
            "skill.look_file",
            "skill.add",
        ),
        ("skills",),
    ),
    "usage": CapabilityRow(
        "usage",
        (
            "usage.limits",
            "usage.view",
            "usage.set_limits",
            "usage.chat",
            "usage.answer",
        ),
        ("settings",),
    ),
}

# Every reason a call is refused, by name.
REASONS = {
    "bad_change": ReasonRow("bad_change", "invalid_input", False),
    "look_up_failed": ReasonRow("look_up_failed", "unavailable", False),
    "bad_image": ReasonRow("bad_image", "invalid_input", False),
    "bad_file": ReasonRow("bad_file", "invalid_input", False),
    "not_settled": ReasonRow("not_settled", "conflict", False),
    "session_gone": ReasonRow("session_gone", "invalid_input", False),
    "already_running": ReasonRow("already_running", "conflict", False),
    "phone_not_paired": ReasonRow("phone_not_paired", "invalid_input", False),
    "not_in_safe_mode": ReasonRow("not_in_safe_mode", "conflict", False),
    "no_such_repo": ReasonRow("no_such_repo", "invalid_input", False),
    "no_github_name": ReasonRow("no_github_name", "invalid_input", False),
    "copy_problem": ReasonRow("copy_problem", "fatal", False),
    "copy_held": ReasonRow("copy_held", "conflict", False),
    "name_differs": ReasonRow("name_differs", "invalid_input", False),
    "no_trial_copy": ReasonRow("no_trial_copy", "unavailable", False),
    "loop_limit": ReasonRow("loop_limit", "denied", False),
    "another_in_rollout": ReasonRow("another_in_rollout", "conflict", False),
    "stage_not_done": ReasonRow("stage_not_done", "conflict", False),
    "bad_draft": ReasonRow("bad_draft", "invalid_input", False),
    "job_running": ReasonRow("job_running", "conflict", False),
    "bad_job": ReasonRow("bad_job", "invalid_input", False),
    "check_not_ready": ReasonRow("check_not_ready", "conflict", False),
    "already_labelled": ReasonRow("already_labelled", "conflict", False),
    "not_anchored": ReasonRow("not_anchored", "denied", False),
    "version_not_spoken": ReasonRow("version_not_spoken", "invalid_input", False),
    "already_watching": ReasonRow("already_watching", "conflict", False),
    "bad_fact": ReasonRow("bad_fact", "invalid_input", False),
    "no_local_model": ReasonRow("no_local_model", "invalid_input", False),
    "hugging_face_down": ReasonRow("hugging_face_down", "unavailable", False),
    "failed_try": ReasonRow("failed_try", "invalid_input", False),
    "no_token": ReasonRow("no_token", "invalid_input", False),
    "not_open": ReasonRow("not_open", "conflict", False),
    "proof_needed": ReasonRow("proof_needed", "needs_user", False),
    "changes_do_not_fit": ReasonRow("changes_do_not_fit", "invalid_input", False),
    "no_account": ReasonRow("no_account", "needs_user", False),
    "all_kept_here": ReasonRow("all_kept_here", "needs_user", False),
    "not_brought_back": ReasonRow("not_brought_back", "unavailable", False),
    "confirmation_needed": ReasonRow("confirmation_needed", "needs_user", True),
    "proof_refused": ReasonRow("proof_refused", "denied", True),
    "challenge_gone": ReasonRow("challenge_gone", "conflict", True),
    "changed_since_shown": ReasonRow("changed_since_shown", "conflict", False),
    "name_taken": ReasonRow("name_taken", "conflict", False),
    "safe_mode": ReasonRow("safe_mode", "unavailable", True),
    "read_only_reader": ReasonRow("read_only_reader", "unavailable", True),
    "not_ready": ReasonRow("not_ready", "unavailable", True),
    "work_going_on": ReasonRow("work_going_on", "unavailable", True),
    "service_fault": ReasonRow("service_fault", "fatal", True),
    "no_such": ReasonRow("no_such", "invalid_input", True),
    "not_offered": ReasonRow("not_offered", "invalid_input", True),
    "bad_request": ReasonRow("bad_request", "invalid_input", True),
    "too_large": ReasonRow("too_large", "too_large", True),
    "goes_out": ReasonRow("goes_out", "denied", False),
    "fixed_rule": ReasonRow("fixed_rule", "denied", True),
    "same_request_differs": ReasonRow("same_request_differs", "conflict", True),
    "local_model_down": ReasonRow("local_model_down", "unavailable", False),
    "cap_reached": ReasonRow("cap_reached", "denied", False),
    "run_open": ReasonRow("run_open", "conflict", False),
    "bad_setting": ReasonRow("bad_setting", "invalid_input", False),
    "no_key": ReasonRow("no_key", "invalid_input", False),
    "not_worked_out": ReasonRow("not_worked_out", "unavailable", False),
    "bad_skill": ReasonRow("bad_skill", "invalid_input", False),
    "no_skill_there": ReasonRow("no_skill_there", "invalid_input", False),
}
