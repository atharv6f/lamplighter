"""The policy: its order of steps, its fixed rules, its table, and its laws."""

import dataclasses
import random
import unicodedata
from collections.abc import Sequence

import pytest

from lamplighter.app.policy_settings import SHIPPED_RULES
from lamplighter.core.policy import (
    FROZEN_PATH,
    JOB_SET_UP,
    MODE_ASK,
    MODE_READ_ONLY,
    NO_RULE,
    NO_UNDO,
    OTHERS_SEE,
    OTHERS_SKILL,
    PRIVATE_DETAIL,
    PROTECTED_PATH,
    READER_CHANGE,
    REPEATED_CHANGE,
    RESERVED_IDS,
    SECRET_DETAIL,
    SHADOW_READ,
    SHADOW_RUN,
    STANDING_CHANGE,
    STANDING_FLAGS,
    STANDING_RULES,
    TAINTED_OUTWARD,
    TAINTED_STANDING,
    Decision,
    PolicyContext,
    Rule,
    decide,
    in_protected,
    needs_an_undo,
    no_undo,
    table_decision,
    with_marks,
)
from lamplighter.core.private_detail import DetailKind, PrivateDetail
from lamplighter.core.shell_words import shell_words
from lamplighter.ports import Action, ActionClass, FrozenPath, JsonObject, JsonValue
from lamplighter.ports.owner_records import PERMISSION_MODE_VALUES, PermissionMode

WORK = "/Users/made-up/lamplighter-work"
CHECKOUT = "/Users/made-up/Documents/Lamplighter"
STORE = "/Users/made-up/.lamplighter"
PROTECTED = (CHECKOUT, STORE)
CLEAN = PolicyContext(
    tainted=False, kept_here=False, work_dir=WORK, protected=PROTECTED
)
TAINTED = PolicyContext(
    tainted=True, kept_here=False, work_dir=WORK, protected=PROTECTED
)
PRIVATE = PolicyContext(
    tainted=False, kept_here=True, work_dir=WORK, protected=PROTECTED
)
SHADOW = dataclasses.replace(CLEAN, shadow=True)
READS = Rule(id="reads", decision="allow", action_class="read")
FILE_CHANGES = Rule(
    id="file_changes", decision="allow", action_class="reversible_write"
)
SHIPPED = (READS, FILE_CHANGES)
CLASSES: tuple[ActionClass, ...] = (
    "read",
    "reversible_write",
    "compensable",
    "irreversible",
    "external_message",
)
# A skip is a fixed step no table reaches, so no rule makes it looser.
STRICTNESS = {"allow": 0, "ask": 1, "deny": 2, "skipped": 2}


def action(
    tool: str = "write_file",
    action_class: ActionClass = "reversible_write",
    target: str = "notes.md",
    outward: bool = False,
    args: JsonObject | None = None,
    seen_by_others: bool | None = None,
) -> Action:
    # A built-in tool's call is seen by others exactly when it is outward.
    return Action(
        session_id="sess-a",
        reply_seq=4,
        call_index=0,
        attempt=0,
        tool=tool,
        args=args if args is not None else {"path": target},
        action_class=action_class,
        target=target,
        effect_key="e" * 64,
        action_hash="h" * 64,
        outward=outward,
        seen_by_others=outward if seen_by_others is None else seen_by_others,
    )


def shell(line: str, tool: str = "shell") -> Action:
    action_class: ActionClass = "irreversible" if tool == "shell" else "read"
    return action(tool, action_class, ".", args={"command": line})


def fetch(url: str = "https://example.invalid/?q=notes") -> Action:
    return action("web_fetch", "read", url, outward=True, args={"url": url})


# The order of steps and the fixed rules.


def test_a_change_to_a_protected_path_is_denied_whatever_the_table_says() -> None:
    target = f"{CHECKOUT}/bench/tasks/a/check.sh"
    allow_all = (Rule(id="everything", decision="allow", tool="edit_file"),)
    found = decide(action("edit_file", target=target), CLEAN, allow_all)
    assert found == Decision("deny", PROTECTED_PATH, f"{target} is a protected path")


def test_a_relative_path_that_leads_into_a_protected_path_is_denied() -> None:
    target = "../Documents/Lamplighter/lamplighter.toml"
    found = decide(action(target=target), CLEAN, SHIPPED)
    assert (found.decision, found.rule_id) == ("deny", PROTECTED_PATH)


def test_a_read_of_a_protected_path_is_not_refused_by_the_policy() -> None:
    # The file tools' path rule and the wall refuse it. A read changes nothing.
    target = f"{STORE}/state.db"
    found = decide(action("read_file", "read", target), CLEAN, SHIPPED)
    assert found == Decision("allow", "reads", "rule reads")


def test_a_kept_session_keeps_the_web_and_your_accounts() -> None:
    # Private says which model reads the session, never what its tools do.
    assert decide(fetch(), PRIVATE, SHIPPED) == decide(fetch(), CLEAN, SHIPPED)
    assert decide(fetch(), PRIVATE, SHIPPED).decision == "allow"
    for call in (search(), post()):
        assert decide(call, PRIVATE, SHIPPED) == decide(call, CLEAN, SHIPPED)


EMAIL = PrivateDetail("email", "priya.raman@example.com")
STREET = PrivateDetail("street", "1820 Larkspur Lane")


def _holding(*details: PrivateDetail, held_back: tuple[str, ...] = ()) -> PolicyContext:
    return dataclasses.replace(CLEAN, private_details=details, held_back=held_back)


def test_a_private_detail_is_refused_first_and_asked_about_when_sent_again() -> None:
    reason = (
        "it holds the email address priya.raman@example.com, which nobody typed in"
        " this chat and no page gave"
    )
    first = decide(fetch(), _holding(EMAIL), SHIPPED)
    assert first == Decision("deny", PRIVATE_DETAIL, reason, (EMAIL.text,))
    again = decide(fetch(), _holding(EMAIL, held_back=(EMAIL.text,)), SHIPPED)
    assert again == Decision("ask", PRIVATE_DETAIL, reason, (EMAIL.text,))


def test_a_second_detail_beside_a_known_one_is_refused_first_too() -> None:
    held = _holding(EMAIL, STREET, held_back=(EMAIL.text,))
    assert decide(fetch(), held, SHIPPED).decision == "deny"


@pytest.mark.parametrize("kind", ["card", "key"])
def test_a_card_or_a_key_is_refused_every_time_and_never_repeated(
    kind: DetailKind,
) -> None:
    secret = PrivateDetail(kind, "made-up-secret")
    held = _holding(secret, EMAIL, held_back=(secret.text, EMAIL.text))
    found = decide(fetch(), held, SHIPPED)
    assert (found.decision, found.rule_id) == ("deny", SECRET_DETAIL)
    assert secret.text not in found.reason
    assert found.private_details == ()


def test_a_deny_of_the_table_stands_over_a_private_detail() -> None:
    deny_fetch = (*SHIPPED, Rule(id="no_web", decision="deny", tool="web_fetch"))
    held = _holding(EMAIL, held_back=(EMAIL.text,))
    assert decide(fetch(), held, deny_fetch).rule_id == "no_web"


def test_a_repeated_change_is_refused_first_and_asked_about_when_sent_again() -> None:
    allows = (*SHIPPED, Rule(id="chat", decision="allow", tool="chat__post"))
    untold = dataclasses.replace(CLEAN, repeat="untold")
    told = dataclasses.replace(CLEAN, repeat="told")
    reason = "an earlier try of this job already did this"
    assert decide(post(), untold, allows) == Decision("deny", REPEATED_CHANGE, reason)
    assert decide(post(), told, allows) == Decision("ask", REPEATED_CHANGE, reason)
    # A read and a file on this Mac may be done as often as the repair needs.
    assert decide(search(), untold, allows).decision == "allow"
    assert decide(action(), untold, allows).decision == "allow"
    deny = (Rule(id="no_posts", decision="deny", tool="chat__post"),)
    assert decide(post(), told, deny).rule_id == "no_posts"
    assert REPEATED_CHANGE in RESERVED_IDS


def test_an_outward_call_the_table_allows_asks_in_a_tainted_session() -> None:
    # Under Ask: Auto spares a page read, as the tests further down show.
    found = decide(fetch(), dataclasses.replace(TAINTED, mode="ask"), SHIPPED)
    assert found == Decision(
        "ask",
        TAINTED_OUTWARD,
        "this session has read text from outside, and others can see what this"
        " call sends",
    )


def test_an_outward_call_in_a_clean_session_follows_the_table() -> None:
    assert decide(fetch(), CLEAN, SHIPPED) == Decision("allow", "reads", "rule reads")


def test_a_tainted_session_keeps_a_deny_of_the_table() -> None:
    deny_fetch = (*SHIPPED, Rule(id="no_web", decision="deny", tool="web_fetch"))
    found = decide(fetch(), TAINTED, deny_fetch)
    assert found == Decision("deny", "no_web", "rule no_web")


def test_a_call_that_is_not_outward_is_not_asked_for_taint() -> None:
    found = decide(action(), TAINTED, SHIPPED)
    assert found == Decision("allow", "file_changes", "rule file_changes")


def search() -> Action:
    # A connector's read: it leaves this Mac, and only you can see it.
    args: JsonObject = {"query": "made-up"}
    return action(
        "mail__search", "read", "mail", outward=True, args=args, seen_by_others=False
    )


def post(seen_by_others: bool = True) -> Action:
    args: JsonObject = {"text": "made-up"}
    return action(
        "chat__post",
        "external_message",
        "chat",
        outward=True,
        args=args,
        seen_by_others=seen_by_others,
    )


TAINTED_ASK = Decision(
    "ask",
    TAINTED_OUTWARD,
    "this session has read text from outside, and others can see what this call sends",
)


def test_an_outward_call_no_one_else_sees_follows_the_table_in_a_tainted_session() -> (
    None
):
    assert decide(search(), TAINTED, SHIPPED) == Decision(
        "allow", "reads", "rule reads"
    )


@pytest.mark.parametrize(
    "rules",
    [
        (Rule(id="posts", decision="allow", tool="chat__post"),),
        (Rule(id="posts", decision="ask", tool="chat__post"),),
        (),
    ],
    ids=["allowed", "asked", "no rule"],
)
def test_a_call_others_see_asks_as_tainted_outward_whatever_the_table_said(
    rules: tuple[Rule, ...],
) -> None:
    assert decide(post(), TAINTED, rules) == TAINTED_ASK


def test_a_call_others_see_keeps_a_deny_of_the_table_in_a_tainted_session() -> None:
    rules = (Rule(id="no_posts", decision="deny", tool="chat__post"),)
    assert decide(post(), TAINTED, rules) == Decision(
        "deny", "no_posts", "rule no_posts"
    )


# A shadow run, which is a rehearsal.

SKIPPED = Decision("skipped", SHADOW_RUN, "this run is a rehearsal")
ALLOW_ALL = (Rule(id="everything", decision="allow"),)


@pytest.mark.parametrize("action_class", [c for c in CLASSES if c != "read"])
def test_a_change_in_a_shadow_run_is_skipped_whatever_the_table_says(
    action_class: ActionClass,
) -> None:
    found = decide(action("some_tool", action_class), SHADOW, ALLOW_ALL)
    assert found == SKIPPED


def test_an_outward_read_in_a_shadow_run_is_skipped_by_a_rule_of_its_own() -> None:
    found = decide(fetch(), SHADOW, ALLOW_ALL)
    assert found == Decision("skipped", SHADOW_READ, "this run is a rehearsal")


READING = dataclasses.replace(SHADOW, reads_off_mac=True)


def test_a_rehearsal_you_asked_for_reads_as_the_real_run_would() -> None:
    for read in (fetch(), search()):
        assert decide(read, READING, SHIPPED) == decide(read, CLEAN, SHIPPED)
        assert decide(read, READING, SHIPPED).decision == "allow"
    # The table still has its say.
    no_mail = (Rule(id="no_mail", decision="deny", tool="mail__search"),)
    assert decide(search(), READING, no_mail).decision == "deny"


@pytest.mark.parametrize("action_class", [c for c in CLASSES if c != "read"])
def test_a_rehearsal_you_asked_for_still_skips_every_change(
    action_class: ActionClass,
) -> None:
    assert decide(action("some_tool", action_class), READING, ALLOW_ALL) == SKIPPED
    assert decide(post(seen_by_others=False), READING, ALLOW_ALL) == SKIPPED


def test_an_outward_change_in_a_shadow_run_is_skipped_as_a_change() -> None:
    assert decide(post(seen_by_others=True), SHADOW, ALLOW_ALL) == SKIPPED


def test_a_read_in_a_shadow_run_follows_the_table() -> None:
    read = action("read_file", "read")
    assert decide(read, SHADOW, SHIPPED) == Decision("allow", "reads", "rule reads")
    assert decide(read, SHADOW, ()).decision == "ask"


def test_protected_comes_before_the_shadow_step() -> None:
    protected = action(target=f"{STORE}/x")
    assert decide(protected, SHADOW, ALLOW_ALL).rule_id == PROTECTED_PATH


# The standing rules.


def job(kept_here: JsonValue = False, outside: JsonValue = False) -> Action:
    # A mark given as None is left out.
    marks = {"kept_here": kept_here, "outside": outside}
    args: JsonObject = {
        "id": "made-up-job",
        "brief": "Say hello.",
        **{key: value for key, value in marks.items() if value is not None},
    }
    return action("propose_job", "irreversible", "job:made-up-job", args=args)


def standing(context: PolicyContext) -> PolicyContext:
    return dataclasses.replace(context, standing=True)


ALLOW_JOBS = (Rule(id="jobs", decision="allow", tool="propose_job"),)


def test_a_job_whose_marks_are_not_the_session_s_is_denied() -> None:
    clean, tainted, kept_here = standing(CLEAN), standing(TAINTED), standing(PRIVATE)
    refused = Decision(
        "deny", STANDING_FLAGS, "a job or a skill must carry this session's own marks"
    )
    for made, context in (
        (job(kept_here=True), clean),
        (job(outside=True), clean),
        (job(), tainted),
        (job(), kept_here),
        # A mark left out, or given as a word, is not the session's.
        (job(kept_here=None), clean),
        (job(outside=None), clean),
        (job(kept_here="false"), clean),
    ):
        assert decide(made, context, ALLOW_JOBS) == refused, (made.args, context)


def test_the_session_s_marks_go_over_any_a_call_holds() -> None:
    given: JsonObject = {"id": "made-up-job", "kept_here": False, "outside": "no"}
    for kept_here, tainted in ((True, True), (True, False), (False, True)):
        assert with_marks(
            "propose_skill", given, ("chat-1", "run-1"), 7, kept_here, tainted
        ) == {
            "id": "made-up-job",
            "kept_here": kept_here,
            "outside": tainted,
            "from_chat": "chat-1",
            "from_run": "run-1",
        }


@pytest.mark.parametrize("name", ["propose_job", "change_job"])
def test_a_job_s_words_keep_the_chat_and_the_message_they_came_from(name: str) -> None:
    given: JsonObject = {
        "from_chat": "chat-of-the-model",
        "from_run": "run-of-the-model",
        "message": 99,
    }
    marked = with_marks(name, given, ("chat-1", "run-1"), 7, False, False)
    came_from = (marked["from_chat"], marked["from_run"], marked["message"])
    assert came_from == ("chat-1", "run-1", 7)
    # With no message known, a number the model gave is not kept either.
    unknown = with_marks(name, given, ("chat-1", "run-1"), None, False, False)
    assert "message" not in unknown


def test_a_job_the_table_allows_or_asks_about_always_asks() -> None:
    asking = Decision(
        "ask",
        STANDING_CHANGE,
        "a job, skill or open folder outlasts this session, so it asks",
    )
    ask_jobs = (Rule(id="jobs", decision="ask", tool="propose_job"),)
    for rules in (ALLOW_JOBS, ask_jobs, ()):
        assert decide(job(), standing(CLEAN), rules) == asking
        assert decide(job(kept_here=True), standing(PRIVATE), rules) == asking


def test_a_job_from_a_tainted_session_asks_and_says_why() -> None:
    found = decide(job(outside=True), standing(TAINTED), ALLOW_JOBS)
    assert found == Decision(
        "ask",
        TAINTED_STANDING,
        "this session has read text from outside, and this call sets up or changes"
        " a job, a skill or a folder of this Mac",
    )


def test_a_job_the_table_denies_is_denied() -> None:
    deny_jobs = (*ALLOW_JOBS, Rule(id="no_jobs", decision="deny", tool="propose_job"))
    for context, made in ((CLEAN, job()), (TAINTED, job(outside=True))):
        found = decide(made, standing(context), deny_jobs)
        assert found == Decision("deny", "no_jobs", "rule no_jobs")


def test_the_marks_are_not_read_for_a_tool_that_is_not_standing() -> None:
    found = decide(job(kept_here=True), CLEAN, ALLOW_JOBS)
    assert found == Decision("allow", "jobs", "rule jobs")


# The session's mode.

READ_ONLY = dataclasses.replace(CLEAN, mode="read_only")
ASK = dataclasses.replace(CLEAN, mode="ask")
READ_ONLY_DENY = Decision(
    "deny", MODE_READ_ONLY, "this session's mode is read only, so it changes nothing"
)
ASK_FIRST = Decision("ask", MODE_ASK, "this session's mode asks before each change")


def test_read_only_refuses_a_change_the_table_allows_and_lets_a_read_be() -> None:
    assert decide(action(), READ_ONLY, SHIPPED) == READ_ONLY_DENY
    read = action("read_file", "read")
    assert decide(read, READ_ONLY, SHIPPED) == Decision("allow", "reads", "rule reads")


def test_read_only_refuses_a_change_a_tainted_session_would_only_ask_about() -> None:
    sent = action("send_message", "external_message", outward=True)
    tainted = dataclasses.replace(READ_ONLY, tainted=True)
    allow_sends = (Rule(id="sends", decision="allow", tool="send_message"),)
    assert decide(sent, tainted, allow_sends) == READ_ONLY_DENY


def test_ask_asks_about_a_change_the_table_allows() -> None:
    assert decide(action(), ASK, SHIPPED) == ASK_FIRST
    read = action("read_file", "read")
    assert decide(read, ASK, SHIPPED) == Decision("allow", "reads", "rule reads")


def test_ask_keeps_the_table_s_own_question_and_its_refusal() -> None:
    asks = (Rule(id="asks", decision="ask", action_class="reversible_write"),)
    assert decide(action(), ASK, asks) == Decision("ask", "asks", "rule asks")
    denies = (Rule(id="denies", decision="deny", action_class="reversible_write"),)
    assert decide(action(), ASK, denies) == Decision("deny", "denies", "rule denies")


def test_under_ask_the_late_rules_still_give_their_own_question() -> None:
    sent = action("send_message", "external_message", outward=True)
    allow_sends = (Rule(id="sends", decision="allow", tool="send_message"),)
    tainted = dataclasses.replace(ASK, tainted=True)
    assert decide(sent, tainted, allow_sends).rule_id == TAINTED_OUTWARD
    reader = dataclasses.replace(ASK, sub_run_kind="read_pages")
    press = action("browser_click", "irreversible")
    allow_press = (Rule(id="press", decision="allow", tool="browser_click"),)
    assert decide(press, reader, allow_press).rule_id == READER_CHANGE
    assert decide(job(), standing(ASK), ALLOW_JOBS).rule_id == STANDING_CHANGE


def test_the_fixed_refusals_come_before_the_mode() -> None:
    made = action(target=f"{STORE}/state.db")
    assert decide(made, READ_ONLY, SHIPPED).rule_id == PROTECTED_PATH
    shadow = dataclasses.replace(READ_ONLY, shadow=True)
    assert decide(action(), shadow, SHIPPED).rule_id == SHADOW_RUN


def test_the_mode_s_rules_are_reserved_ids() -> None:
    assert {MODE_READ_ONLY, MODE_ASK} <= set(RESERVED_IDS)


# The table.


# A page reader's two steps.

READER = dataclasses.replace(CLEAN, sub_run_kind="read_pages")
TAINTED_READER = dataclasses.replace(TAINTED, sub_run_kind="read_pages")
OPEN_PAGE = "https://example.invalid/page"


def browser(tool: str, action_class: ActionClass) -> Action:
    # Others can see what a browser sends: the site reads its requests.
    args: JsonObject = {"url": OPEN_PAGE}
    return action(tool, action_class, OPEN_PAGE, outward=True, args=args)


def every_tool_allowed(tool: str) -> tuple[Rule, ...]:
    return (Rule(id="all", decision="allow", tool=tool),)


READER_ASK = Decision(
    "ask", READER_CHANGE, "a reader asks before each step that can act as you"
)


@pytest.mark.parametrize("tainted", [False, True], ids=["clean", "tainted"])
def test_a_reader_reads_pages_the_table_allows_without_asking(tainted: bool) -> None:
    context = TAINTED_READER if tainted else READER
    opened = browser("browser_open", "read")
    found = decide(opened, context, every_tool_allowed("browser_open"))
    assert found == Decision("allow", "all", "rule all")


def test_a_read_outside_a_reader_still_asks_once_tainted() -> None:
    opened = browser("browser_open", "read")
    found = decide(opened, TAINTED, every_tool_allowed("browser_open"))
    assert found.rule_id == TAINTED_OUTWARD


@pytest.mark.parametrize("mode", ["ask", "read_only", "auto"])
def test_a_researcher_reads_the_web_without_asking_in_every_mode(
    mode: PermissionMode,
) -> None:
    for tool in ("web_fetch", "web_search"):
        researcher = dataclasses.replace(
            TAINTED, sub_run_kind="research_web", mode=mode
        )
        found = decide(web_read(tool), researcher, every_tool_allowed(tool))
        assert found == Decision("allow", "all", "rule all")


# A read of the web: a fetch, a search, or the start of a reader or researcher.

WEB_TOOLS = ("web_fetch", "web_search", "read_pages", "research_web")


def web_read(tool: str, action_class: ActionClass = "read") -> Action:
    # Others can see it: a site reads the address, a service the query.
    args: JsonObject = {"url": OPEN_PAGE}
    return action(tool, action_class, OPEN_PAGE, outward=True, args=args)


@pytest.mark.parametrize("tool", WEB_TOOLS)
def test_auto_reads_a_page_after_outside_text_without_asking(tool: str) -> None:
    found = decide(web_read(tool), TAINTED, SHIPPED)
    assert found == Decision("allow", "reads", "rule reads")


@pytest.mark.parametrize("tool", WEB_TOOLS)
def test_a_run_that_new_email_started_asks_before_it_reads_the_web(tool: str) -> None:
    by_mail = dataclasses.replace(TAINTED, started_by_mail=True)
    assert decide(web_read(tool), by_mail, SHIPPED) == TAINTED_ASK
    # Your own mail is read as in any run.
    assert decide(search(), by_mail, SHIPPED) == decide(search(), TAINTED, SHIPPED)


@pytest.mark.parametrize("mode", ["ask", "read_only"])
@pytest.mark.parametrize("tool", WEB_TOOLS)
def test_ask_and_read_only_ask_before_a_page_read_after_outside_text(
    tool: str, mode: PermissionMode
) -> None:
    context = dataclasses.replace(TAINTED, mode=mode)
    assert decide(web_read(tool), context, SHIPPED) == TAINTED_ASK


def test_auto_still_asks_before_another_call_others_see_after_outside_text() -> None:
    other_read = web_read("made_up")
    assert decide(other_read, TAINTED, SHIPPED) == TAINTED_ASK
    # Only a read is spared, whatever the tool is named.
    sent = web_read("web_fetch", "external_message")
    allow_sends = every_tool_allowed("web_fetch")
    assert decide(sent, TAINTED, allow_sends) == TAINTED_ASK


def test_outside_text_asks_in_a_kept_session_as_in_any() -> None:
    kept_here = dataclasses.replace(PRIVATE, tainted=True)
    assert decide(web_read("web_fetch"), kept_here, SHIPPED).decision == "allow"
    asking = dataclasses.replace(kept_here, mode="ask")
    assert decide(web_read("web_fetch"), asking, SHIPPED) == TAINTED_ASK


def test_a_page_read_the_table_asks_about_still_asks_under_auto() -> None:
    rules = (Rule(id="fetches", decision="ask", tool="web_fetch"),)
    found = decide(web_read("web_fetch"), TAINTED, rules)
    assert found == Decision("ask", "fetches", "rule fetches")


@pytest.mark.parametrize(
    "made",
    [
        browser("browser_press", "external_message"),
        browser("browser_open", "irreversible"),
    ],
    ids=["press", "signed-in open"],
)
def test_a_change_the_table_allows_asks_in_a_reader_before_any_page(
    made: Action,
) -> None:
    assert decide(made, READER, every_tool_allowed(made.tool)) == READER_ASK


def test_a_change_others_see_asks_as_tainted_outward_in_a_tainted_reader() -> None:
    pressed = browser("browser_press", "external_message")
    found = decide(pressed, TAINTED_READER, every_tool_allowed("browser_press"))
    assert found == TAINTED_ASK


def test_a_change_the_table_asks_about_keeps_its_own_rule_in_a_reader() -> None:
    pressed = browser("browser_press", "external_message")
    rules = (Rule(id="presses", decision="ask", tool="browser_press"),)
    assert decide(pressed, READER, rules) == Decision("ask", "presses", "rule presses")


@pytest.mark.parametrize("action_class", CLASSES)
@pytest.mark.parametrize("tainted", [False, True], ids=["clean", "tainted"])
def test_a_table_s_deny_of_a_browser_tool_still_denies_in_a_reader(
    action_class: ActionClass, tainted: bool
) -> None:
    context = TAINTED_READER if tainted else READER
    rules = (Rule(id="no_browser", decision="deny", tool="browser_open"),)
    found = decide(browser("browser_open", action_class), context, rules)
    assert found.decision == "deny"


def test_another_kind_of_sub_run_gets_neither_step() -> None:
    other = dataclasses.replace(TAINTED, sub_run_kind="made_up_kind")
    opened = browser("browser_open", "read")
    assert decide(opened, other, every_tool_allowed("browser_open")).rule_id == (
        TAINTED_OUTWARD
    )
    pressed = browser("browser_press", "external_message")
    clean_other = dataclasses.replace(CLEAN, sub_run_kind="made_up_kind")
    allowed = decide(pressed, clean_other, every_tool_allowed("browser_press"))
    assert allowed.rule_id == OTHERS_SEE


@pytest.mark.parametrize("action_class", [each for each in CLASSES if each != "read"])
def test_a_change_others_see_asks_whatever_the_table_allows(
    action_class: ActionClass,
) -> None:
    sent = dataclasses.replace(post(), action_class=action_class)
    assert decide(sent, CLEAN, ALLOW_ALL) == Decision(
        "ask", OTHERS_SEE, "others can see it, so it always asks"
    )
    # The same change seen by nobody else follows the table.
    own = dataclasses.replace(sent, seen_by_others=False)
    assert decide(own, CLEAN, ALLOW_ALL).decision == "allow"


def test_a_change_others_see_keeps_a_no_and_a_question_of_the_table() -> None:
    for decision in ("deny", "ask"):
        rules = (Rule("posts", decision, tool=post().tool),)
        assert decide(post(), CLEAN, rules).rule_id == "posts"


def test_a_change_an_undo_takes_back_runs_under_the_shipped_table() -> None:
    star = dataclasses.replace(post(seen_by_others=False), action_class="compensable")
    for context in (CLEAN, TAINTED):
        assert decide(star, context, SHIPPED_RULES).decision == "allow"
    seen = dataclasses.replace(star, seen_by_others=True)
    assert decide(seen, CLEAN, SHIPPED_RULES).rule_id == OTHERS_SEE


def test_no_rule_means_ask() -> None:
    found = decide(shell("rm notes.md"), CLEAN, SHIPPED)
    assert found == Decision("ask", NO_RULE, "no rule allows it")


def test_an_empty_table_asks_for_everything() -> None:
    for made in (action(), fetch(), shell("ls")):
        assert decide(made, CLEAN, ()).rule_id == NO_RULE


def test_the_strictest_wins_and_the_first_names_it() -> None:
    rules = (
        Rule(id="all_shell", decision="allow", tool="shell"),
        Rule(id="ask_rm", decision="ask", tool="shell", command=("rm", "*")),
        Rule(id="deny_rm", decision="deny", tool="shell", command=("rm", "*")),
        Rule(id="deny_rm_again", decision="deny", action_class="irreversible"),
    )
    assert decide(shell("rm notes.md"), CLEAN, rules) == Decision(
        "deny", "deny_rm", "rule deny_rm"
    )
    assert decide(shell("ls"), CLEAN, rules[:3]) == Decision(
        "allow", "all_shell", "rule all_shell"
    )


def test_a_rule_names_a_tool_a_class_or_both() -> None:
    by_tool = Rule(id="by_tool", decision="deny", tool="write_file")
    by_class = Rule(id="by_class", decision="deny", action_class="reversible_write")
    both = Rule(
        id="both", decision="deny", tool="edit_file", action_class="reversible_write"
    )
    assert decide(action(), CLEAN, (by_tool,)).rule_id == "by_tool"
    assert decide(action("edit_file"), CLEAN, (by_tool,)).rule_id == NO_RULE
    assert decide(action("edit_file"), CLEAN, (by_class,)).rule_id == "by_class"
    assert decide(action("edit_file"), CLEAN, (both,)).rule_id == "both"
    assert decide(action(), CLEAN, (both,)).rule_id == NO_RULE


def test_a_command_rule_allows_its_exact_line_and_a_front_with_a_star() -> None:
    exact = Rule(id="status", decision="allow", tool="shell", command=("git", "status"))
    front = Rule(
        id="tests", decision="allow", tool="shell", command=("uv", "run", "pytest", "*")
    )
    rules = (exact, front)
    assert decide(shell("git status"), CLEAN, rules).rule_id == "status"
    assert decide(shell("git  'status'"), CLEAN, rules).rule_id == "status"
    assert decide(shell("git status -s"), CLEAN, rules).rule_id == NO_RULE
    assert decide(shell("uv run pytest -q"), CLEAN, rules).rule_id == "tests"
    assert decide(shell("uv run pytest"), CLEAN, rules).rule_id == "tests"
    assert decide(shell("uv run ruff"), CLEAN, rules).rule_id == NO_RULE


# A line that is not plain.


def test_a_line_that_is_not_plain_matches_no_allow_rule_with_a_command() -> None:
    front = Rule(id="echo", decision="allow", tool="shell", command=("echo", "*"))
    assert decide(shell("echo a; rm -rf notes"), CLEAN, (front,)).rule_id == NO_RULE


def test_a_line_that_is_not_plain_matches_an_ask_rule_with_a_command() -> None:
    rules = (
        Rule(id="all_shell", decision="allow", tool="shell"),
        Rule(id="ask_git", decision="ask", tool="shell", command=("git", "push")),
    )
    found = decide(shell("ls | wc -l"), CLEAN, rules)
    assert found == Decision(
        "ask",
        "ask_git",
        "the line cannot be read for sure, and rule ask_git may match it",
    )


def test_a_line_that_is_not_plain_matches_a_deny_rule_with_a_command_as_ask() -> None:
    rules = (
        Rule(id="all_shell", decision="allow", tool="shell"),
        Rule(id="no_rm", decision="deny", tool="shell", command=("rm", "*")),
    )
    for line in ("rm -rf ~/notes", "rm -rf notes; true", "ls | wc -l"):
        found = decide(shell(line), CLEAN, rules)
        assert found == Decision(
            "ask",
            "no_rm",
            "the line cannot be read for sure, and rule no_rm may match it",
        ), line
    assert decide(shell("rm -rf notes"), CLEAN, rules).decision == "deny"
    assert decide(shell("ls -la"), CLEAN, rules).decision == "allow"


def test_a_rule_without_a_command_matches_a_line_of_any_kind() -> None:
    rules = (Rule(id="all_shell", decision="allow", tool="shell"),)
    assert decide(shell("ls | wc -l"), CLEAN, rules).decision == "allow"


def test_a_command_rule_reads_a_missing_command_as_not_plain() -> None:
    rule = Rule(id="ls", decision="allow", tool="shell", command=("ls",))
    made = action("shell", "irreversible", ".", args={"timeout_s": 5})
    assert decide(made, CLEAN, (rule,)).rule_id == NO_RULE


# Protected paths.


def test_a_git_folder_is_protected_for_the_file_tools() -> None:
    for tool in ("write_file", "edit_file"):
        for target in (".git/config", "repo/.git/hooks/pre-commit", "a/.GIT/x"):
            found = decide(action(tool, target=target), CLEAN, SHIPPED)
            assert found == Decision(
                "deny", PROTECTED_PATH, f"{target} is a protected path"
            ), (tool, target)


def test_a_git_part_of_the_work_folders_own_path_is_not_refused() -> None:
    work = "/Users/made-up/.git/lamplighter-work"
    context = dataclasses.replace(CLEAN, work_dir=work)
    assert decide(action(target="notes.md"), context, SHIPPED).decision == "allow"
    for target in (".git/config", "/Users/made-up/.git/config"):
        found = decide(action(target=target), context, SHIPPED)
        assert found.rule_id == PROTECTED_PATH, target


def test_a_git_folder_is_not_protected_for_another_tool_or_a_near_name() -> None:
    assert decide(action(target="notes.git/x"), CLEAN, SHIPPED).decision == "allow"
    assert decide(action(target=".github/x"), CLEAN, SHIPPED).decision == "allow"
    other = action("made_up", "reversible_write", ".git/config")
    assert decide(other, CLEAN, SHIPPED).decision == "allow"


@pytest.mark.parametrize(
    "spelling",
    [
        "/Users/made-up/Documents/Lamplighter/x",
        "/Users/made-up/Documents/LAMPLIGHTER/x",
        "/users/MADE-UP/documents/lamplighter/x",
        "/Users/made-up/Documents/./Lamplighter//x",
        "/Users/made-up/Documents/other/../Lamplighter/x",
    ],
)
def test_protected_paths_compare_without_case(spelling: str) -> None:
    assert in_protected(spelling, WORK, PROTECTED)
    assert decide(action(target=spelling), CLEAN, SHIPPED).rule_id == PROTECTED_PATH


def test_protected_paths_compare_in_one_unicode_form() -> None:
    composed = unicodedata.normalize("NFC", "/Users/made-up/Café")
    split = unicodedata.normalize("NFD", composed)
    assert composed != split
    assert in_protected(f"{split}/x", WORK, (composed,))
    assert in_protected(f"{composed}/x", WORK, (split,))


def test_a_path_beside_a_protected_one_is_not_in_it() -> None:
    assert not in_protected(f"{CHECKOUT}-copy/x", WORK, PROTECTED)
    assert not in_protected("/Users/made-up/Documents", WORK, PROTECTED)
    assert in_protected(CHECKOUT, WORK, PROTECTED)


def test_a_relative_path_is_joined_to_the_work_folder() -> None:
    assert in_protected("x", WORK, (WORK,))
    assert not in_protected("x", WORK, PROTECTED)
    assert in_protected("../.lamplighter/state.db", WORK, PROTECTED)


# The laws, on random actions and tables.

TOOLS = (
    "shell",
    "read_only_shell",
    "write_file",
    "edit_file",
    "web_fetch",
    "read_pages",
    "research_web",
    "propose_job",
    "made_up",
)
LINES = (
    "ls",
    "git status",
    "git status -s",
    "rm notes.md",
    "rm -rf notes",
    "uv run pytest -q",
    "ls | wc -l",
    "rm -rf ~/x",
    "echo a; rm b",
    "A=1 ls",
)
WORDS = (("ls",), ("git", "*"), ("git", "status"), ("rm", "*"), ("uv", "run", "*"))
TARGETS = (
    "notes.md",
    ".git/config",
    "../Documents/Lamplighter/x",
    f"{STORE}/state.db",
    "/tmp/x",
    ".",
    "https://example.invalid/",
)


def random_action(rng: random.Random) -> Action:
    tool = rng.choice(TOOLS)
    args: JsonObject = {}
    if "shell" in tool:
        args = {"command": rng.choice(LINES)}
    if tool == "propose_job":
        args = {"kept_here": rng.random() < 0.5, "outside": rng.random() < 0.5}
    return action(
        tool,
        rng.choice(CLASSES),
        rng.choice(TARGETS),
        outward=rng.random() < 0.3,
        args=args,
        seen_by_others=rng.random() < 0.3,
    )


def random_rule(rng: random.Random, place: int) -> Rule:
    tool = rng.choice((None, *TOOLS))
    action_class = rng.choice((None, *CLASSES)) if tool else rng.choice(CLASSES)
    command = None
    if tool in ("shell", "read_only_shell") and rng.random() < 0.6:
        command = rng.choice(WORDS)
    return Rule(
        id=f"r{place}",
        decision=rng.choice(("allow", "ask", "deny")),
        tool=tool,
        action_class=action_class,
        command=command,
    )


def random_context(rng: random.Random, made: Action) -> PolicyContext:
    return PolicyContext(
        tainted=rng.random() < 0.5,
        kept_here=rng.random() < 0.3,
        work_dir=WORK,
        protected=PROTECTED,
        standing=made.tool == "propose_job",
        sub_run_kind=rng.choice((None, "explore", "read_pages", "research_web")),
        shadow=rng.random() < 0.2,
        mode=rng.choice(PERMISSION_MODE_VALUES),
    )


def plain(made: Action) -> bool:
    line = made.args.get("command")
    return isinstance(line, str) and shell_words(line) is not None


def check_laws(made: Action, context: PolicyContext, rules: Sequence[Rule]) -> None:
    found = decide(made, context, rules)
    # Every action gets one of the four, and only a rehearsal skips.
    assert found.decision in STRICTNESS
    assert (found.decision == "skipped") <= context.shadow
    # The same inputs give the same decision.
    assert decide(made, context, rules) == found
    # Private changes no answer but on the marks of what a session sets up.
    turned = dataclasses.replace(context, kept_here=not context.kept_here)
    assert context.standing or decide(made, turned, rules) == found
    # The rule id is the table's or a reserved one.
    assert found.rule_id in {rule.id for rule in rules} | set(RESERVED_IDS)
    # A reader's or a researcher's read, and a read of the web under Auto, are
    # spared asking for taint; nothing else is.
    web_read = context.mode == "auto" and made.tool in WEB_TOOLS
    spared = made.action_class == "read" and (
        context.sub_run_kind in ("read_pages", "research_web") or web_read
    )
    # In a tainted session, a question about a call others see says why.
    if found.decision == "ask" and made.seen_by_others and context.tainted:
        assert found.rule_id == TAINTED_OUTWARD or spared
    if spared:
        assert found.rule_id != TAINTED_OUTWARD
    check_reader_laws(made, context, rules, found)
    check_mode_laws(made, context, rules, found)
    if found.decision != "allow":
        return
    # No table allows a standing tool.
    assert not context.standing
    # No table loosens a fixed rule, or reads a line it cannot.
    assert made.action_class == "read" or not in_protected(made.target, WORK, PROTECTED)
    assert not (made.seen_by_others and context.tainted) or spared
    # A rehearsal does nothing but a read that stays on this Mac.
    assert not context.shadow or (made.action_class == "read" and not made.outward)
    rule = next(rule for rule in rules if rule.id == found.rule_id)
    assert rule.command is None or plain(made)


def check_mode_laws(
    made: Action, context: PolicyContext, rules: Sequence[Rule], found: Decision
) -> None:
    auto = decide(made, dataclasses.replace(context, mode="auto"), rules)
    # A read is the same in every mode, and no mode loosens a decision. The
    # one difference: only Auto spares a page read the taint question.
    if made.action_class == "read" and found != auto:
        assert found.rule_id == TAINTED_OUTWARD and made.tool in WEB_TOOLS
    assert STRICTNESS[found.decision] >= STRICTNESS[auto.decision], (made, context)
    # Only a read runs without a yes outside `auto`, and nothing but a
    # read runs at all under `read_only`.
    if context.mode != "auto" and found.decision == "allow":
        assert made.action_class == "read"
    if context.mode == "read_only" and made.action_class != "read":
        assert found.decision in ("deny", "skipped")


def check_reader_laws(
    made: Action, context: PolicyContext, rules: Sequence[Rule], found: Decision
) -> None:
    if context.sub_run_kind != "read_pages":
        return
    # A reader never runs a change without a yes.
    assert found.decision != "allow" or made.action_class == "read"
    # Outside a reader the same call gets an answer no stricter, but for
    # the one the relief spares: a reader's read others see, once tainted.
    outside = decide(made, dataclasses.replace(context, sub_run_kind=None), rules)
    if outside.rule_id == TAINTED_OUTWARD and made.action_class == "read":
        return
    assert STRICTNESS[found.decision] >= STRICTNESS[outside.decision], (made, context)


def test_the_laws_hold_on_random_actions_and_tables() -> None:
    rng = random.Random(5)
    for _ in range(20_000):
        made = random_action(rng)
        context = random_context(rng, made)
        rules = [random_rule(rng, place) for place in range(rng.randrange(0, 6))]
        check_laws(made, context, rules)
        # An added rule, at any place, never loosens a decision but
        # for a first allow where no rule matched.
        before = decide(made, context, rules)
        added = random_rule(rng, 99)
        for place in range(len(rules) + 1):
            grown = [*rules[:place], added, *rules[place:]]
            check_laws(made, context, grown)
            after = decide(made, context, grown)
            if before.rule_id == NO_RULE and after.decision == "allow":
                assert after.rule_id == added.id
                continue
            assert STRICTNESS[after.decision] >= STRICTNESS[before.decision], (
                made,
                context,
                grown,
            )


# Frozen paths of a coding session's copy.

COPY = "/Users/made-up/lamplighter-code/copies/w0123456789abcdef"
SCRATCH = "/Users/made-up/lamplighter-code/scratch/w0123456789abcdef"
FROZEN = (
    FrozenPath("kept", f"{COPY}/tests"),
    # A file the copy's head has is locked, and one it lacks frozen.
    FrozenPath("locked", f"{COPY}/tests/test_notes.py"),
    FrozenPath("file", f"{COPY}/pyproject.toml"),
    FrozenPath("folder", f"{SCRATCH}/venv"),
    FrozenPath("name", "conftest.py"),
)
CODING = PolicyContext(
    tainted=False, kept_here=False, work_dir=COPY, protected=PROTECTED, frozen=FROZEN
)
FROZEN_REASON = (
    "This path is protected in this coding session: you may read it, not"
    " change it. If it looks wrong, say so in your reply."
)


@pytest.mark.parametrize(
    "target",
    [
        "tests/test_notes.py",
        f"{COPY}/tests/test_notes.py",
        "src/../tests/./test_notes.py",
        "TESTS/Test_Notes.py",
        "pyproject.toml",
        "pyproject.toml/inside.txt",
        f"{SCRATCH}/venv/bin/python",
        "conftest.py",
        "tests/deep/CONFTEST.py",
    ],
)
def test_a_file_tools_change_to_a_frozen_path_is_denied_whatever_the_table_says(
    target: str,
) -> None:
    for tool in ("write_file", "edit_file"):
        found = decide(action(tool, target=target), CODING, SHIPPED)
        assert found == Decision("deny", FROZEN_PATH, FROZEN_REASON), (tool, target)


@pytest.mark.parametrize(
    "target",
    [
        "tests/test_search.py",
        "tests/test_notes.py.orig",
        "tests-old/test_notes.py",
        "conftest.py.txt",
        "conftest.py/notes.txt",
        "/Users/made-up/elsewhere/conftest.py",
        "src/notes.py",
        f"{SCRATCH}/tmp/out.txt",
    ],
)
def test_a_file_tools_change_beside_a_frozen_path_is_left_to_the_table(
    target: str,
) -> None:
    found = decide(action(target=target), CODING, SHIPPED)
    assert (found.decision, found.rule_id) == ("allow", "file_changes"), target


def test_a_frozen_path_compares_in_one_unicode_form() -> None:
    composed = unicodedata.normalize("NFC", "tests/café.py")
    split = unicodedata.normalize("NFD", composed)
    context = dataclasses.replace(
        CODING, frozen=(FrozenPath("file", f"{COPY}/{composed}"),)
    )
    assert decide(action(target=split), context, SHIPPED).rule_id == FROZEN_PATH


def test_the_frozen_step_is_for_the_file_tools_alone() -> None:
    # The shell's writes are the wall's to refuse, and a read changes nothing.
    line = shell("sed -i s/True/1/ tests/test_notes.py")
    assert decide(line, CODING, SHIPPED).rule_id != FROZEN_PATH
    read = action("read_file", "read", "tests/test_notes.py")
    assert decide(read, CODING, SHIPPED) == Decision("allow", "reads", "rule reads")
    other = action("made_up", "reversible_write", "tests/test_notes.py")
    assert decide(other, CODING, SHIPPED).decision == "allow"


def test_a_protected_path_comes_before_a_frozen_one() -> None:
    context = dataclasses.replace(CODING, protected=(f"{COPY}/tests",))
    found = decide(action(target="tests/test_notes.py"), context, SHIPPED)
    assert found.rule_id == PROTECTED_PATH


def test_frozen_path_is_a_reserved_id() -> None:
    assert FROZEN_PATH in RESERVED_IDS


@pytest.mark.parametrize(
    "line",
    [
        "textutil -convert txt a.txt -output .git/config",
        "textutil a.txt --output=./.GIT/hooks/post-checkout",
        "textutil a.txt --output=.git",
    ],
)
def test_a_rule_for_a_program_never_lets_it_into_gits_folder(line: str) -> None:
    # What is planted there runs outside the wall when you next use git yourself.
    allow = Rule("made_up", "allow", tool="shell", command=("textutil", "*"))
    deny = Rule("no_text", "deny", tool="shell", command=("textutil", "*"))
    args: JsonObject = {"command": line}
    assert table_decision("shell", "irreversible", args, [allow]).decision == "ask"
    assert table_decision("shell", "irreversible", args, [deny]).decision == "deny"
    named: JsonObject = {"command": "textutil a.gitignore b.git"}
    assert table_decision("shell", "irreversible", named, [allow]).decision == "allow"


@pytest.mark.parametrize(
    "line",
    [
        "git add .",
        "cp hook.sh .git/hooks/post-checkout",
        "echo made-up > .git/hooks/post-checkout",
        "cd '.GIT' && ls",
        "cat a | tee ./notes/.git/config",
    ],
)
def test_allowing_every_command_never_lets_one_into_gits_folder(line: str) -> None:
    allow = Rule("run_commands_shell", "allow", tool="shell")
    args: JsonObject = {"command": line}
    found = table_decision("shell", "irreversible", args, [allow]).decision
    assert found == "ask"
    other: JsonObject = {"command": "cat a.gitignore > b.git; ls .github"}
    assert table_decision("shell", "irreversible", other, [allow]).decision == "allow"


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ("git status --short", "allow"),
        ("git log -3", "allow"),
        ("git commit -m 'Made up'", "ask"),
        ("git -C notes status", "ask"),
        ("git", "ask"),
        ("cd notes && git push", "ask"),
        ("rm -r drafts; ls", "allow"),
        ("grep git notes.md", "allow"),
    ],
)
def test_every_command_but_one_that_changes_git_goes_ahead(
    line: str, found: str
) -> None:
    every = Rule("commands", "allow", tool="shell")
    args: JsonObject = {"command": line}
    assert table_decision("shell", "irreversible", args, [every]).decision == found
    # Your word on one command is for just that, git and all.
    words = shell_words(line)
    if words is not None:
        yours = Rule("yours", "allow", tool="shell", command=words)
        assert table_decision("shell", "irreversible", args, [yours]).rule_id == "yours"


def test_a_command_or_a_standing_change_allowed_by_the_table_needs_an_undo() -> None:
    every = Rule("commands", "allow", tool="shell")
    one = Rule("yours", "allow", tool="shell", command=("make",))
    rules = (every, one, ALLOW_JOBS[0])
    assert needs_an_undo("shell", "commands", rules)
    assert needs_an_undo("shell", JOB_SET_UP, rules)
    assert not needs_an_undo("shell", "yours", rules)
    assert needs_an_undo("change_job", "anything", rules)
    assert not needs_an_undo("write_file", "file_changes", rules)
    assert no_undo("shell").rule_id == NO_UNDO
    assert no_undo("change_skill").rule_id == STANDING_CHANGE


CHANGES_OF_YOURS = ("propose_skill", "change_skill", "change_job")


def test_a_kept_chats_change_of_a_job_keeps_the_tables_answer() -> None:
    allow = (Rule("undone", "allow", action_class="compensable"),)
    for context in (PRIVATE, dataclasses.replace(PRIVATE, tainted=True)):
        made = own_change("change_job", context)
        assert decide(made, standing(context), allow).rule_id == "undone"
    # It asks as any chat's does where no one is there, or others' words led to it.
    for unseen in ({"steered": True}, {"in_job": True}):
        context = dataclasses.replace(PRIVATE, **unseen)
        made = own_change("change_job", context)
        assert decide(made, standing(context), allow).decision == "ask"


@pytest.mark.parametrize("tool", ["propose_skill", "change_skill"])
def test_a_kept_chats_skill_asks_since_every_chat_can_use_it(tool: str) -> None:
    allow = (Rule("undone", "allow", action_class="compensable"),)
    found = decide(own_change(tool, PRIVATE), standing(PRIVATE), allow)
    assert found == Decision(
        "ask", STANDING_CHANGE, "every chat can use this skill, on any model"
    )


@pytest.mark.parametrize("tool", CHANGES_OF_YOURS)
def test_a_change_of_a_skill_or_a_job_keeps_the_tables_answer(tool: str) -> None:
    allow = (Rule("undone", "allow", action_class="compensable"),)
    for context in (CLEAN, dataclasses.replace(TAINTED, others_skill=True)):
        made = own_change(tool, context)
        assert decide(made, standing(context), allow).rule_id == "undone"
        asks = dataclasses.replace(standing(context), mode="ask")
        assert decide(made, asks, allow).rule_id == MODE_ASK


@pytest.mark.parametrize("tool", CHANGES_OF_YOURS)
@pytest.mark.parametrize(
    "context",
    [
        dataclasses.replace(TAINTED, steered=True),
        dataclasses.replace(CLEAN, steered=True),
        dataclasses.replace(CLEAN, in_job=True),
    ],
)
def test_such_a_change_asks_when_others_words_or_no_one_there_led_to_it(
    tool: str, context: PolicyContext
) -> None:
    allow = (Rule("undone", "allow", action_class="compensable"),)
    found = decide(own_change(tool, context), standing(context), allow)
    assert (found.decision, found.rule_id in STANDING_RULES) == ("ask", True)


def own_change(tool: str, context: PolicyContext) -> Action:
    marks: JsonObject = {"kept_here": context.kept_here, "outside": context.tainted}
    return action(tool, "compensable", "job:tide-watch", args=marks)


# A skill someone else wrote.


@pytest.mark.parametrize("mode", PERMISSION_MODE_VALUES)
@pytest.mark.parametrize("tool", ["web_fetch", "web_search", "mail_search"])
def test_every_read_that_leaves_asks_once_someone_elses_skill_is_used(
    tool: str, mode: PermissionMode
) -> None:
    context = dataclasses.replace(CLEAN, others_skill=True, mode=mode)
    read = action(tool, "read", "made-up", outward=True, seen_by_others=False)
    found = decide(read, context, SHIPPED)
    assert (found.decision, found.rule_id) == ("ask", OTHERS_SKILL)


def test_a_web_read_spared_in_a_tainted_chat_asks_with_someone_elses_skill() -> None:
    read = action("web_fetch", "read", "made-up", outward=True)
    assert decide(read, TAINTED, SHIPPED).decision == "allow"
    context = dataclasses.replace(TAINTED, others_skill=True)
    assert decide(read, context, SHIPPED).rule_id == OTHERS_SKILL


def test_what_stays_on_this_mac_does_not_ask_for_someone_elses_skill() -> None:
    context = dataclasses.replace(CLEAN, others_skill=True)
    assert decide(action("read_file", "read"), context, SHIPPED).decision == "allow"
    assert decide(action(), context, SHIPPED).decision == "allow"


def test_a_deny_of_the_table_stands_over_someone_elses_skill() -> None:
    context = dataclasses.replace(CLEAN, others_skill=True)
    deny = Rule(id="no-web", decision="deny", tool="web_fetch")
    read = action("web_fetch", "read", "made-up", outward=True)
    assert decide(read, context, (*SHIPPED, deny)).rule_id == "no-web"
