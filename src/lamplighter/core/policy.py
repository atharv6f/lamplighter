"""Decides whether one action runs, waits for your yes, or is refused, and its rules."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from lamplighter.core.private_detail import PrivateDetail
from lamplighter.core.shell_words import command_matches, shell_words
from lamplighter.core.sub_run_kinds import KINDS, READ_PAGES, RESEARCH
from lamplighter.ports import Action, ActionClass, FrozenPath, JsonObject, JsonValue
from lamplighter.ports.owner_records import PermissionMode

type Verdict = Literal["allow", "ask", "deny"]
# A decision may also skip the action: a shadow run's change is recorded
# and not done. No rule of a table gives it.
type DecisionValue = Verdict | Literal["skipped"]

# The ids the policy itself gives. No rule of a table may take one.
PROTECTED_PATH = "protected_path"
FROZEN_PATH = "frozen_path"
TAINTED_OUTWARD = "tainted_outward"
# A session that loaded a skill someone else wrote. Such a skill is the one text
# from outside whose instructions are meant to be followed, so what it may lead to
# is held to more than a page's words are.
OTHERS_SKILL = "others_skill"
STANDING_FLAGS = "standing_flags"
TAINTED_STANDING = "tainted_standing"
STANDING_CHANGE = "standing_change"
# A search or a page read that would send a private detail you never typed. It
# is refused the first time, so the model can leave the detail out, and put to
# you when the model sends it again. A card's number or a key is never sent.
PRIVATE_DETAIL = "private_detail"
SECRET_DETAIL = "secret_detail"
# A repair's change off this Mac that an earlier attempt of the job already made,
# such as a mail draft. It is refused the first time, so the model can leave what
# is there as it is, and put to you when the model sends it again.
REPEATED_CHANGE = "repeated_change"
# A change a page reader makes may act as you on the site, so it always asks.
READER_CHANGE = "reader_change"
# A change someone other than you sees is never made on a rule alone.
OTHERS_SEE = "others_see"
SHADOW_RUN = "shadow_run"
# A read that would leave this Mac, such as a fetch of a page, in a rehearsal
# that makes none.
SHADOW_READ = "shadow_read"
# The two rules the standing step asks with. A standing tool that others
# can see, in a tainted session, is asked by tainted_outward first.
STANDING_RULES = (TAINTED_STANDING, STANDING_CHANGE)
# A call of a check's look that would ask you, which has nobody to ask.
LOOK_NEVER_ASKS = "look_never_asks"
# A page that a check's look would open, whose address no page of the check gave.
LOOK_ELSEWHERE = "look_elsewhere"
# A change of a check that can only make it tell you more, which asks for no yes.
TELLS_MORE = "tells_more"
# A change that would go ahead with an undo, and for which there is none.
NO_UNDO = "no_undo"
NO_RULE = "no_rule"
POLICY_ERROR = "policy_error"
APPROVAL_MISMATCH = "approval_mismatch"
TOO_LONG_TO_SHOW = "too_long_to_show"
# A change that a job's run put aside for your yes, called again by its follow-up.
PUT_ASIDE = "put_aside"
# A call the app handed over, which always asks: no rule of yours, and nothing
# you let run by itself, was said about a press.
HANDED_CALL = "handed_call"
# A send that a line of the job covers, as you agreed with one touch at set-up, one
# whose text was held when it was read first, and one after a run that went badly.
JOB_LINE = "job_line"
HELD_SEND = "held_send"
RUN_FELL_SHORT = "run_fell_short"
# What your yes to a job at its set-up covers in each of its runs, and a read that
# it does not cover, which the run goes on without: nobody is there to ask.
JOB_SET_UP = "job_set_up"
LEFT_OUT = "left_out"
# A call whose server asked you to confirm it always asks, with the
# server's question, whatever the table says. Only a refusal stands.
SERVER_ASKS = "server_asks"
# The session's mode: read only refuses every change, and ask asks before
# each change the table allows.
MODE_READ_ONLY = "mode_read_only"
MODE_ASK = "mode_ask"
# A change on one of Lamplighter's own pages. It takes the yes that its page takes,
# whatever the table says of other changes, unless a rule names its tool.
OWN_PAGE = "own_page"
# Such a change in a session that has read text you did not type, where your newest
# message, read again by itself, does not ask for it.
NOT_ASKED_FOR = "not_asked_for"
# Said when a change is refused in a read-only session, also one you said
# yes to before the mode changed.
READ_ONLY_REASON = "this session's mode is read only, so it changes nothing"
_ASK_REASON = "this session's mode asks before each change"
# A change off this Mac that names a day that looks wrong, refused once.
WRONG_DAY = "wrong_day"
# A message to an address that is in nothing you said and nothing that was read.
UNKNOWN_ADDRESS = "unknown_address"
# A reminder whose day does not fit the words that say when, refused once.
WRONG_MOMENT = "wrong_moment"
# The tools that write what a job is told.
_JOB_WORDS = frozenset({"propose_job", "change_job", "set_up_check", "change_check"})
# The tools that write a skill, whose versions name the chat they were asked for in.
_SKILL_TOOLS = frozenset({"propose_skill", "change_skill"})
# The standing tools whose change you can see at once and take back in the chat. So
# they go ahead as a change of a file does, and not only on your yes.
_UNDONE_IN_THE_CHAT = _SKILL_TOOLS | {"change_job"}
# What you said of a tool on its account's page, that a change in an account asks
# as others see it or nothing puts it back, and that every change asks in an
# account an organization runs.
ACCOUNT_ANSWER = "account_answer"
ALWAYS_ASKS = "always_asks"
COMPANY_ACCOUNT = "company_account"
# A change in such an account that has a private detail of another one.
CARRIED_OVER = "carried_over"
RESERVED_IDS = (
    ACCOUNT_ANSWER,
    ALWAYS_ASKS,
    COMPANY_ACCOUNT,
    CARRIED_OVER,
    PROTECTED_PATH,
    FROZEN_PATH,
    TAINTED_OUTWARD,
    OTHERS_SKILL,
    STANDING_FLAGS,
    TAINTED_STANDING,
    STANDING_CHANGE,
    NO_UNDO,
    PRIVATE_DETAIL,
    SECRET_DETAIL,
    REPEATED_CHANGE,
    READER_CHANGE,
    OTHERS_SEE,
    WRONG_DAY,
    UNKNOWN_ADDRESS,
    WRONG_MOMENT,
    SHADOW_RUN,
    SHADOW_READ,
    LOOK_NEVER_ASKS,
    LOOK_ELSEWHERE,
    TELLS_MORE,
    NO_RULE,
    POLICY_ERROR,
    APPROVAL_MISMATCH,
    TOO_LONG_TO_SHOW,
    PUT_ASIDE,
    HANDED_CALL,
    JOB_LINE,
    HELD_SEND,
    RUN_FELL_SHORT,
    JOB_SET_UP,
    LEFT_OUT,
    SERVER_ASKS,
    MODE_READ_ONLY,
    MODE_ASK,
    OWN_PAGE,
    NOT_ASKED_FOR,
)
_STRICTNESS: dict[Verdict, int] = {"allow": 0, "ask": 1, "deny": 2}
# The calls that read the web: a fetch of one address, a search, and the
# start of a page reader or a researcher. You chose to let them run without
# asking under the mode `auto`, even after outside text. The cost: a page's
# planted words could steer a fetch to an address that carries what the
# session holds. A search carries less risk, since its query goes to the
# search service and never to an address the page picks. The modes `ask` and
# `read_only` still ask.
WEB_READS = (
    "web_fetch",
    "web_search",
    KINDS[READ_PAGES].tool,
    KINDS[RESEARCH].tool,
)
# The sub-runs that are started to read the web. Every page one reads taints
# it, and it holds nothing of yours but the brief you or the policy let out, so
# asking before each next page would guard nothing.
_WEB_READERS = (READ_PAGES, RESEARCH)
# The file tools never need to change git's own files, and a line planted
# there, such as a hook, runs on the next git command.
_GIT_FOLDER = ".git"
_FILE_TOOLS = ("write_file", "edit_file")
_NOT_IN_A_NAME = re.compile(r"[^\w.\-]+")
# The words go back to the model, which may have meant no harm: a test that
# looks wrong is worth saying so, not working around.
_FROZEN_REASON = (
    "This path is protected in this coding session: you may read it, not"
    " change it. If it looks wrong, say so in your reply."
)
_REPEATED_REASON = "an earlier try of this job already did this"
_LINE_REASON = "you agreed that this job may send there by itself"
# What your touch on a job's line was about: that others see the change, and that
# an organization may run the account. Its rules don't ask for that a second time.
_AGREED_AT_THE_LINE = (ALWAYS_ASKS, COMPANY_ACCOUNT)
# What your yes to a job covers, for a change that only you see and that an undo can
# take back: the job names the tool, so its account's rules don't ask once more.
_AGREED_AT_SET_UP = (ACCOUNT_ANSWER, COMPANY_ACCOUNT)
_SET_UP_REASON = "you agreed to it when you set up this job"
_PAGE_REASON = (
    "new mail started this job, and this page's address is in nothing it was told"
    " or has read. A web search can still find the page"
)
_STEERED_REASON = (
    "new mail started this job, so no text you write leaves this Mac but a web"
    " search. A page the job was told of can be opened with web_fetch"
)
_SHELL = "shell"
_GIT = "git"
# What git only looks with. A command that goes ahead can't write in a `.git`
# folder, so any other use of git asks first, and then it can.
_GIT_LOOKS = frozenset(
    {"status", "log", "diff", "show", "blame", "grep", "ls-files", "rev-parse"}
)
_NO_UNDO_REASON = "nothing here could take it back afterwards"
_SEARCH = "web_search"
_FETCH = "web_fetch"
_MARKS_REASON = "a job or a skill must carry this session's own marks"

# Whether an earlier attempt of the job already changed the call's target, and if
# it did, whether the model was told so before it wrote the call.
type Repeat = Literal["no", "untold", "told"]


@dataclass(frozen=True, slots=True)
class Rule:
    """One line of the rule table.

    It matches an action when each of `tool`, `action_class` and `command`
    that is set matches. `command` is the words of a shell line, and a last
    word `*` matches any words after the others.
    """

    id: str
    decision: Verdict
    tool: str | None = None
    action_class: ActionClass | None = None
    command: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class PolicySettings:
    """The settings file's policy: how long a question stays open, and the table."""

    approval_minutes: int
    rules: tuple[Rule, ...]


@dataclass(frozen=True, slots=True)
class PolicyContext:
    """What the policy knows of the session and the machine, beside the action.

    `tainted` says the session has read text you did not type,
    `others_skill` that it loaded a skill someone else wrote, and
    `kept_here` that only a model on this Mac may read it. `protected` are
    the absolute paths no change may touch, and `work_dir` the folder a
    relative target is joined to. `standing` says the call's tool sets up
    something that outlasts the session, such as a job or a skill.
    `frozen` are the paths of a coding session's copy that the file tools
    may read and not change, and is empty outside one. `sub_run_kind` is
    the kind of the sub-run whose child makes the call, or None outside
    one. `shadow` says the run is a rehearsal, in which nothing is changed.
    `reads_off_mac` says it is one you asked for, which may read the web and
    your accounts as the real run would. A candidate's rehearsal may not: it
    runs beside each real run, so it would send every read twice. `mode` is the
    session's permission mode in force. `private_details` are the details the call would
    send to the web that you did not type and no page gave, and `held_back` those an
    earlier call of the run was refused for. `repeat` says whether a repair makes the
    change a second time. `job_line` says that a line of the job covers the call, so
    you have agreed to it already. `started_by_mail` says that new email started
    the run. `in_job` says the run is one of a job's, or asks about what such a run
    put aside. There `others_skill` leaves out the skill the job itself names, since
    you agreed to that one. `page_given` says the address a call fetches stood in what
    the run was told or read before its model wrote it. `carried_over` says that a
    change takes something from another account into an organization's. `own_pages`
    says the call is about one of Lamplighter's own pages. `steered` says that words
    you didn't point the session to may have led it to this call: a page, an email or
    somebody else's skill, when you gave no link to it.
    """

    tainted: bool
    kept_here: bool
    work_dir: str
    protected: tuple[str, ...]
    standing: bool = False
    frozen: tuple[FrozenPath, ...] = ()
    sub_run_kind: str | None = None
    shadow: bool = False
    reads_off_mac: bool = False
    mode: PermissionMode = "auto"
    private_details: tuple[PrivateDetail, ...] = ()
    held_back: tuple[str, ...] = ()
    repeat: Repeat = "no"
    others_skill: bool = False
    job_line: bool = False
    started_by_mail: bool = False
    own_pages: bool = False
    in_job: bool = False
    page_given: bool = False
    carried_over: bool = False
    steered: bool = False


@dataclass(frozen=True, slots=True)
class Decision:
    """The policy's answer, the id of the rule that gave it, and why in words.

    `private_details` are the details a decision by `PRIVATE_DETAIL` is
    about, saved with it so a later call can be told from the first.
    `others_words` are what a model wrote about it after it read other people's
    words, so they reach only the run's model, and marked as such.
    """

    decision: DecisionValue
    rule_id: str
    reason: str
    private_details: tuple[str, ...] = ()
    others_words: tuple[str, ...] = ()


_OTHERS_SKILL_ASK = Decision(
    "ask",
    OTHERS_SKILL,
    "this session uses a skill someone else wrote, and this call leaves this Mac",
)


_ALWAYS_ASKED = Decision(
    "ask",
    STANDING_CHANGE,
    "a job, skill or open folder outlasts this session, so it asks",
)


def decide(action: Action, context: PolicyContext, rules: Sequence[Rule]) -> Decision:
    """Give the decision on one action. It reads nothing but its arguments.

    The fixed rules come first: a change to a protected path is refused, and so is a
    file tool's change to a frozen one. A kept session keeps every tool: kept says
    which model may read it, and the marks of what it sets up, and nothing else. In a
    rehearsal a change is skipped, and so is a read off this Mac unless `reads_off_mac`
    lets it read. A standing action whose marks are not the session's is refused. Then
    the table gives its answer, and the session's mode is applied to it: under
    `read_only` a change is refused, and under `ask` a change the table allows asks. A
    read of the web that would send a private detail is refused once, then asks, in
    every mode. So is a change off this Mac that a repair makes a second time. In a
    tainted session, an action others can see that the table allows or asks about asks
    as `tainted_outward`, so its question says why, but for the reads spared below,
    which keep the table's answer. A standing one the table allows or asks about asks,
    and so does a change that others can see. No table can make any of them looser. A
    change of a skill or a job is the one standing change that keeps the table's
    answer, when you can take it back in the chat and nothing but you led to it. A
    skill of a kept session asks, since every chat can use it, on any model.

    An allow given to a call that `needs_an_undo` names holds only when there is an
    undo for it. The caller finds out, and asks as `NO_UNDO` when there is none.

    In a session that loaded a skill someone else wrote, every call that leaves this
    Mac asks as `others_skill` when nothing above asks already: a read of the web or
    of one of your accounts too, under every mode.

    In a page reader or a researcher, a read is spared `tainted_outward`:
    every page it reads taints it, and its reads are the pages it was
    started to read. Each of a page reader's changes the table allows asks
    as `reader_change` instead, since a press or a typing on a site may act
    as you there. Under the mode `auto`, a read of the web, one of
    `WEB_READS`, is spared `tainted_outward` too, but not in a run that new
    email started: whoever wrote to you chose that it runs, and what it reads.

    A send that a line of the job covers is not asked about for what you agreed to
    there: that others see it, that outside text was read, and that an organization
    runs the account. Every refusal stands, and so does any other reason to ask.

    In a job's run a read never asks: it runs, or the run goes on without it. A change
    that your yes at the job's set-up covers runs too. Any other goes the way above,
    and where that asks, the caller puts the call aside until the run's reply is out.
    """
    if action.action_class != "read" and _protected_target(action, context):
        return Decision("deny", PROTECTED_PATH, f"{action.target} is a protected path")
    if action.tool in _FILE_TOOLS and _frozen_target(action.target, context):
        return Decision("deny", FROZEN_PATH, _FROZEN_REASON)
    if context.shadow and _is_skipped(action, context):
        return _rehearsal_skip(action)
    if context.standing and not _marks_match(action, context):
        return Decision("deny", STANDING_FLAGS, _MARKS_REASON)
    table = _table_of(action, context, rules)
    found = _moded(table, action, context.mode)
    if found.decision == "deny":
        return found
    held = (
        _in_a_job(action, context, rules, found)
        or _refused_once(action, context)
        or _by_the_line(action, context, rules)
    )
    if held is not None:
        return held
    reader = context.sub_run_kind == READ_PAGES
    freely = context.mode == "auto" and not context.started_by_mail
    web_read = freely and action.tool in WEB_READS
    web_reader = context.sub_run_kind in _WEB_READERS
    spared = action.action_class == "read" and (web_reader or web_read)
    leaving = _leaving_ask(action, context, spared)
    if leaving is not None:
        return leaving
    if context.standing:
        return _standing_ask(action.tool, context) or found
    if action.action_class == "read":
        return found
    return _change_after_the_table(action, reader, table, found)


def _table_of(
    action: Action, context: PolicyContext, rules: Sequence[Rule]
) -> Decision:
    if not context.own_pages:
        return table_decision(action.tool, action.action_class, action.args, rules)
    # A rule for all changes of a kind, such as for drafts, is about your accounts
    # and files. Only one that names this tool is about Lamplighter's own pages.
    mine = [rule for rule in rules if rule.tool == action.tool]
    if not mine:
        return Decision("allow", OWN_PAGE, "its own page decides what yes it takes")
    return table_decision(action.tool, action.action_class, action.args, mine)


def _change_after_the_table(
    action: Action, reader: bool, table: Decision, found: Decision
) -> Decision:
    # The table's own answer is read for a reader, so its change asks with
    # its own words under the mode `ask` too.
    if reader and table.decision == "allow":
        return Decision(
            "ask", READER_CHANGE, "a reader asks before each step that can act as you"
        )
    if action.seen_by_others and found.decision == "allow":
        return Decision("ask", OTHERS_SEE, "others can see it, so it always asks")
    return found


def _in_a_job(
    action: Action, context: PolicyContext, rules: Sequence[Rule], found: Decision
) -> Decision | None:
    # What a job's run may do on your yes at set-up, or None where that yes says
    # nothing. A command's own wall keeps it to the folder, with no network.
    if not context.in_job:
        return None
    if action.action_class == "read":
        return _read_in_a_job(action, context, found)
    if context.standing or action.seen_by_others or context.mode != "auto":
        return None
    if context.others_skill or context.carried_over or context.repeat != "no":
        return None
    if found.decision == "allow":
        return found
    others = [rule for rule in rules if rule.id not in _AGREED_AT_SET_UP]
    table = table_decision(action.tool, action.action_class, action.args, others)
    a_command = action.tool == _SHELL and table.rule_id == NO_RULE
    if table.decision == "allow" or a_command:
        return Decision("allow", JOB_SET_UP, _SET_UP_REASON)
    return None


def _read_in_a_job(action: Action, context: PolicyContext, found: Decision) -> Decision:
    if context.private_details:
        held = _private_detail(context.private_details, ())
        never = held.rule_id == SECRET_DETAIL
        return held if never else replace(held, rule_id=LEFT_OUT)
    if context.others_skill and action.outward:
        return Decision("deny", LEFT_OUT, _OTHERS_SKILL_ASK.reason)
    # Whoever wrote the mail chose that this run starts, so its words must not lead
    # a read to an address that the model made up from what it has read.
    steered = context.started_by_mail and action.seen_by_others
    if steered and action.tool != _SEARCH and not context.page_given:
        # A helper is given a text and no address, so its reason names none.
        reason = _PAGE_REASON if action.tool == _FETCH else _STEERED_REASON
        return Decision("deny", LEFT_OUT, reason)
    if found.decision == "allow":
        return found
    return Decision("allow", JOB_SET_UP, _SET_UP_REASON)


def _by_the_line(
    action: Action, context: PolicyContext, rules: Sequence[Rule]
) -> Decision | None:
    if not context.job_line:
        return None
    # Each other reason is looked at by itself: the one that `decide` gives first
    # for such a call, that others see it, would hide the rest.
    others = [rule for rule in rules if rule.id not in _AGREED_AT_THE_LINE]
    table = table_decision(action.tool, action.action_class, action.args, others)
    if table.decision == "ask" and table.rule_id != NO_RULE:
        return table
    if context.mode != "auto":
        return Decision("ask", MODE_ASK, _ASK_REASON)
    if context.others_skill:
        return _OTHERS_SKILL_ASK
    return Decision("allow", JOB_LINE, _LINE_REASON)


def _leaving_ask(
    action: Action, context: PolicyContext, spared: bool
) -> Decision | None:
    # A call that leaves this Mac from a session that read words of others.
    if action.seen_by_others and context.tainted and not spared:
        return Decision(
            "ask",
            TAINTED_OUTWARD,
            "this session has read text from outside, and others can see what"
            " this call sends",
        )
    if context.others_skill and action.outward:
        return _OTHERS_SKILL_ASK
    return None


def _refused_once(action: Action, context: PolicyContext) -> Decision | None:
    # The two calls the model is told of first, since it can often go on
    # without them. Sent again, they are put to you.
    if context.private_details:
        return _private_detail(context.private_details, context.held_back)
    off_this_mac = action.outward and action.action_class != "read"
    if context.repeat == "no" or not off_this_mac:
        return None
    decision = "ask" if context.repeat == "told" else "deny"
    return Decision(decision, REPEATED_CHANGE, _REPEATED_REASON)


def _private_detail(
    details: tuple[PrivateDetail, ...], held_back: tuple[str, ...]
) -> Decision:
    named = " and ".join(detail.in_words() for detail in details)
    reason = f"it holds {named}, which nobody typed in this chat and no page gave"
    if not all(detail.may_be_sent for detail in details):
        return Decision("deny", SECRET_DETAIL, reason)
    again = all(any(detail.is_in(text) for text in held_back) for detail in details)
    return Decision(
        "ask" if again else "deny",
        PRIVATE_DETAIL,
        reason,
        tuple(detail.text for detail in details),
    )


def _is_skipped(action: Action, context: PolicyContext) -> bool:
    if action.action_class != "read":
        return True
    return action.outward and not context.reads_off_mac


def _rehearsal_skip(action: Action) -> Decision:
    # A read off this Mac has a rule of its own, so the log tells it from a
    # change.
    rule = SHADOW_READ if action.action_class == "read" else SHADOW_RUN
    return Decision("skipped", rule, "this run is a rehearsal")


def _moded(table: Decision, action: Action, mode: PermissionMode) -> Decision:
    # A read is never changed: every mode may read.
    if action.action_class == "read" or mode == "auto":
        return table
    if mode == "read_only":
        return Decision("deny", MODE_READ_ONLY, READ_ONLY_REASON)
    if table.decision == "allow":
        return Decision("ask", MODE_ASK, _ASK_REASON)
    return table


def with_marks(
    name: str,
    arguments: JsonObject,
    run: tuple[str, str],
    message: int | None,
    kept_here: bool,
    tainted: bool,
) -> JsonObject:
    """Give a standing call's arguments with its session's own marks put in.

    A job run later keeps the marks of the session that made it, so a
    kept session's job stays kept and a tainted one's starts tainted.
    A skill keeps the outside mark in its own file. `run` is the session's
    id and the run's. A job keeps the session, and `message`, the seq of your
    message the call answers, so its page can show where you told it. The chat
    a job was set up in never changes. The list of a job's changes keeps the run.
    A skill's versions keep the session and the run, so all that one ask changed
    is one version, which names its chat.
    """
    marked = {**arguments, "kept_here": kept_here, "outside": tainted}
    if name in _SKILL_TOOLS:
        marked["from_chat"], marked["from_run"] = run
    if name not in _JOB_WORDS:
        return marked
    # A number the model gave is never kept, also when there is none to put in.
    marked.pop("message", None)
    marked["from_chat"], marked["from_run"] = run
    return marked if message is None else {**marked, "message": message}


def _marks_match(action: Action, context: PolicyContext) -> bool:
    # The model is never asked for the marks: `with_marks` puts them in. This
    # still refuses a call without them, so a path that forgets to put them in
    # cannot set up a job that has lost them.
    return (
        action.args.get("kept_here") is context.kept_here
        and action.args.get("outside") is context.tainted
    )


def needs_an_undo(tool: str, rule_id: str, rules: Sequence[Rule]) -> bool:
    """Say whether a call the policy allowed may go ahead only with an undo.

    It is so for a command that no rule for just that command allows, and for a
    standing change. `rule_id` is the rule that allowed it. What you said yes to on
    its own card needs none: you saw it first.
    """
    if tool in _UNDONE_IN_THE_CHAT:
        return True
    if tool != _SHELL:
        return False
    whole = any(rule.id == rule_id and rule.command is None for rule in rules)
    return whole or rule_id == JOB_SET_UP


def no_undo(tool: str) -> Decision:
    """Give the question for a call that would go ahead, if it could be undone."""
    if tool in _UNDONE_IN_THE_CHAT:
        return _ALWAYS_ASKED
    return Decision("ask", NO_UNDO, _NO_UNDO_REASON)


def _standing_ask(tool: str, context: PolicyContext) -> Decision | None:
    # None for a change that keeps the table's answer. A job's run has nobody there
    # to see what it changed, so it never has one. Nor has a skill of a run kept on
    # this Mac: a model elsewhere could read it in the next chat. A job can: one whose
    # new words would go to such a model has no undo, so it asks.
    lets_words_out = context.kept_here and tool in _SKILL_TOOLS
    if tool in _UNDONE_IN_THE_CHAT and not (
        context.steered or context.in_job or lets_words_out
    ):
        return None
    if context.tainted:
        return Decision(
            "ask",
            TAINTED_STANDING,
            "this session has read text from outside, and this call sets up or changes"
            " a job, a skill or a folder of this Mac",
        )
    if context.kept_here and tool not in _JOB_WORDS:
        # The words come from a run kept on this Mac, and the yes lets them out.
        return Decision(
            "ask", STANDING_CHANGE, "every chat can use this skill, on any model"
        )
    return _ALWAYS_ASKED


def in_protected(path: str, work_dir: str, protected: Sequence[str]) -> bool:
    """Say whether a path, made absolute from the work folder, lies in a protected one.

    Both sides are compared part by part, case-folded and in Unicode form
    NFD, as the Mac's disk compares names.
    """
    parts = _parts(path, work_dir)
    return any(parts[: len(front)] == front for front in map(_absolute, protected))


def _protected_target(action: Action, context: PolicyContext) -> bool:
    if in_protected(action.target, context.work_dir, context.protected):
        return True
    if action.tool not in _FILE_TOOLS:
        return False
    # Only the parts below the work folder count, so a work folder whose own
    # path holds a `.git` part is not refused as a whole.
    parts = _parts(action.target, context.work_dir)
    work = _absolute(context.work_dir)
    below = parts[len(work) :] if parts[: len(work)] == work else parts
    return _GIT_FOLDER in below


def _frozen_target(target: str, context: PolicyContext) -> bool:
    # The shell is not checked here: the copy's wall refuses its writes, and
    # the wall sees the path a link leads to, which this text cannot. A
    # kept folder is not either, since no file tool renames or removes one.
    parts = _parts(target, context.work_dir)
    work = _absolute(context.work_dir)
    # A frozen name holds in the work folder alone; a target outside it is
    # the file tool's own to refuse, with its own reason.
    in_work = parts[: len(work)] == work
    for rule in context.frozen:
        if rule.how == "name" and in_work and parts[-1:] == _absolute(rule.path):
            return True
        # A locked file may not be written, and a frozen file the head
        # lacks may not be made, as a folder either.
        if rule.how in ("file", "locked", "folder"):
            front = _absolute(rule.path)
            if parts[: len(front)] == front:
                return True
    return False


def table_decision(
    tool: str, action_class: ActionClass, args: JsonObject, rules: Sequence[Rule]
) -> Decision:
    """Give the table's own answer on a call, with no fixed rule and no mode.

    The strictest rule that matches decides, and among those the first in
    the table. A call no rule matches asks.
    """
    line = args.get("command")
    words = shell_words(line) if isinstance(line, str) else None
    matched: list[tuple[Verdict, Rule]] = []
    for rule in rules:
        verdict = _match(rule, tool, action_class, words)
        if verdict == "allow" and tool == _SHELL:
            # A rule for one command is your word that it may use git.
            looks = _uses_git if rule.command is None else _names_git
            if looks(line, words):
                continue
        if verdict is not None:
            matched.append((verdict, rule))
    if not matched:
        return Decision("ask", NO_RULE, "no rule allows it")
    strictest = max(_STRICTNESS[found] for found, _ in matched)
    # Among the rules with the strictest decision, the first in the table.
    chosen, rule = next(pair for pair in matched if _STRICTNESS[pair[0]] == strictest)
    if rule.command is not None and words is None:
        return Decision(chosen, rule.id, not_plain_reason(rule.id))
    return Decision(chosen, rule.id, f"rule {rule.id}")


def not_plain_reason(rule_id: str) -> str:
    """Give the reason of a decision a rule with `command` gave a line not plain."""
    return f"the line cannot be read for sure, and rule {rule_id} may match it"


def _match(
    rule: Rule, tool: str, action_class: ActionClass, words: tuple[str, ...] | None
) -> Verdict | None:
    # The verdict a rule gives this call, or None when it does not match.
    if rule.tool is not None and rule.tool != tool:
        return None
    if rule.action_class is not None and rule.action_class != action_class:
        return None
    if rule.command is None:
        return rule.decision
    if words is not None:
        return rule.decision if command_matches(rule.command, words) else None
    # A line that cannot be read may be the one the rule names. An allow is
    # never given on a guess, and a deny on a guess is put to you instead.
    return None if rule.decision == "allow" else "ask"


def _uses_git(line: JsonValue, words: Sequence[str] | None) -> bool:
    # Whether a command may want to write in a `.git` folder. The wall is what keeps
    # one that goes ahead from it. This only puts such a command to you first, since
    # it would fail there.
    if _names_git(line, words):
        return True
    if words is None:
        return isinstance(line, str) and _GIT in _NOT_IN_A_NAME.split(line)
    return words[:1] == (_GIT,) and words[1:2] not in {(look,) for look in _GIT_LOOKS}


def _names_git(line: JsonValue, words: Sequence[str] | None) -> bool:
    # A hook or a setting put in git's own folder runs outside the wall, the
    # next time you use git there yourself. So no rule lets a command write
    # there unasked, a rule for one program or for every command. A flag can hold
    # its path after `=`. A line that cannot be read for sure is searched as it is
    # written, which a name put together by the shell gets past.
    texts = words[1:] if words is not None else [line] if isinstance(line, str) else []
    parts = (part for text in texts for part in _NOT_IN_A_NAME.split(text))
    return any(part.casefold() == _GIT_FOLDER for part in parts)


def _parts(path: str, work_dir: str) -> tuple[str, ...]:
    return _absolute(path if path.startswith("/") else f"{work_dir}/{path}")


def _absolute(path: str) -> tuple[str, ...]:
    # `.`, empty and `..` parts are resolved in the text alone.
    parts: list[str] = []
    # Caseless matching as Unicode defines it: split, fold, split again.
    folded = unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())
    for part in folded.split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return tuple(parts)
