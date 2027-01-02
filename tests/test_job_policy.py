"""What your yes to a job at its set-up covers in each of its runs."""

import dataclasses

import pytest

from lamplighter.core.policy import (
    ACCOUNT_ANSWER,
    ALWAYS_ASKS,
    COMPANY_ACCOUNT,
    JOB_SET_UP,
    LEFT_OUT,
    MODE_ASK,
    MODE_READ_ONLY,
    OTHERS_SEE,
    OTHERS_SKILL,
    PROTECTED_PATH,
    REPEATED_CHANGE,
    SECRET_DETAIL,
    STANDING_CHANGE,
    TAINTED_OUTWARD,
    PolicyContext,
    Rule,
    Verdict,
    decide,
)
from lamplighter.core.private_detail import PrivateDetail
from lamplighter.ports import Action
from tests.test_policy import CLEAN, PROTECTED, SHIPPED, TAINTED, action

IN_JOB = dataclasses.replace(CLEAN, in_job=True)
READ_JOB = dataclasses.replace(TAINTED, in_job=True)
MAIL_JOB = dataclasses.replace(READ_JOB, started_by_mail=True)
UNDOABLE = Rule(id="changes_with_an_undo", decision="allow", action_class="compensable")
RULES = (*SHIPPED, UNDOABLE)
COMMAND = action("shell", "irreversible", ".", args={"command": "sort a.txt > b.txt"})
DRAFT = action(
    "gmail__create_draft", "compensable", "gmail", outward=True, seen_by_others=False
)
PAGE = action("web_fetch", "read", "u", outward=True, seen_by_others=True)
MAIL = action("gmail__get_message", "read", "gmail", outward=True, seen_by_others=False)


def found(
    call: Action, context: PolicyContext = IN_JOB, *more: Rule
) -> tuple[str, str]:
    decision = decide(call, context, (*RULES, *more))
    return decision.decision, decision.rule_id


@pytest.mark.parametrize("context", [IN_JOB, READ_JOB])
def test_a_command_runs_in_a_job_and_asks_in_a_chat(context: PolicyContext) -> None:
    assert found(COMMAND, context) == ("allow", JOB_SET_UP)
    chat = dataclasses.replace(context, in_job=False)
    assert found(COMMAND, chat) == ("ask", "no_rule")


@pytest.mark.parametrize("decision", ["ask", "deny"])
def test_your_own_rule_for_a_command_holds_in_a_job(decision: Verdict) -> None:
    yours = Rule(id="yours", decision=decision, tool="shell", command=("sort", "*"))
    line = action("shell", "irreversible", ".", args={"command": "sort a.txt"})
    assert found(line, IN_JOB, yours) == (decision, "yours")


@pytest.mark.parametrize("rule_id", [ACCOUNT_ANSWER, COMPANY_ACCOUNT])
def test_a_draft_runs_in_a_job_whatever_its_account_asks_in_a_chat(
    rule_id: str,
) -> None:
    asks = Rule(id=rule_id, decision="ask", tool=DRAFT.tool)
    assert found(DRAFT, READ_JOB, asks) == ("allow", JOB_SET_UP)
    assert found(DRAFT, CLEAN, asks) == ("ask", rule_id)


def test_an_account_that_never_allows_a_tool_refuses_it_in_a_job_too() -> None:
    never = Rule(id=ACCOUNT_ANSWER, decision="deny", tool=DRAFT.tool)
    assert found(DRAFT, IN_JOB, never) == ("deny", ACCOUNT_ANSWER)


def test_a_change_with_another_account_s_detail_still_asks() -> None:
    company = Rule(id=COMPANY_ACCOUNT, decision="ask", tool=DRAFT.tool)
    carries = dataclasses.replace(READ_JOB, carried_over=True)
    assert found(DRAFT, carries, company) == ("ask", COMPANY_ACCOUNT)


def test_what_others_see_or_nothing_puts_back_still_asks() -> None:
    sent = action("s__send", "external_message", outward=True, seen_by_others=True)
    seen = action("s__add", "compensable", outward=True, seen_by_others=True)
    gone = action("s__delete", "irreversible", outward=True, seen_by_others=False)
    assert found(sent, READ_JOB) == ("ask", TAINTED_OUTWARD)
    assert found(seen) == ("ask", OTHERS_SEE)
    assert found(gone) == ("ask", "no_rule")
    always = Rule(id=ALWAYS_ASKS, decision="ask", tool=gone.tool)
    assert found(gone, IN_JOB, always) == ("ask", ALWAYS_ASKS)


def test_what_outlasts_the_run_still_asks_and_a_protected_path_is_refused() -> None:
    marks = {"kept_here": False, "outside": False}
    change = action("change_job", "reversible_write", args=marks)
    standing = dataclasses.replace(IN_JOB, standing=True)
    assert found(change, standing) == ("ask", STANDING_CHANGE)
    path = action("write_file", "reversible_write", f"{PROTECTED[0]}/a")
    assert found(path) == ("deny", PROTECTED_PATH)


def test_a_repair_s_second_change_is_still_refused_first() -> None:
    again = dataclasses.replace(IN_JOB, repeat="untold")
    assert found(DRAFT, again) == ("deny", REPEATED_CHANGE)


def test_a_session_whose_mode_is_tighter_keeps_it() -> None:
    asks = dataclasses.replace(IN_JOB, mode="ask")
    assert found(DRAFT, asks) == ("ask", MODE_ASK)
    assert found(DRAFT, dataclasses.replace(IN_JOB, mode="read_only")) == (
        "deny",
        MODE_READ_ONLY,
    )
    assert found(MAIL, asks) == ("allow", "reads")


@pytest.mark.parametrize("context", [IN_JOB, READ_JOB, MAIL_JOB])
def test_a_read_that_a_rule_asks_about_runs_in_a_job(context: PolicyContext) -> None:
    first = Rule(id=ACCOUNT_ANSWER, decision="ask", tool=MAIL.tool)
    assert found(MAIL, context, first) == ("allow", JOB_SET_UP)


def test_someone_else_s_skill_stops_reads_that_leave_and_covers_no_change() -> None:
    skill = dataclasses.replace(IN_JOB, others_skill=True)
    assert found(PAGE, skill) == ("deny", LEFT_OUT)
    assert found(DRAFT, skill) == ("ask", OTHERS_SKILL)
    assert found(COMMAND, skill) == ("ask", "no_rule")
    assert found(action("read_file", "read"), skill) == ("allow", "reads")


def test_a_private_detail_is_left_out_and_never_asked_about() -> None:
    detail = PrivateDetail("email", "mira@example.com")
    held = dataclasses.replace(
        IN_JOB, private_details=(detail,), held_back=(detail.text,)
    )
    decision = decide(PAGE, held, RULES)
    assert (decision.decision, decision.rule_id) == ("deny", LEFT_OUT)
    assert decision.private_details == (detail.text,)
    key = PrivateDetail("key", "made-up")
    held = dataclasses.replace(IN_JOB, private_details=(key,))
    assert found(PAGE, held) == ("deny", SECRET_DETAIL)


def test_mail_that_starts_a_job_leads_it_to_no_made_up_address() -> None:
    assert found(PAGE, READ_JOB) == ("allow", "reads")
    assert found(PAGE, MAIL_JOB) == ("deny", LEFT_OUT)
    given = dataclasses.replace(MAIL_JOB, page_given=True)
    assert found(PAGE, given) == ("allow", "reads")
    search = action("web_search", "read", "q", outward=True, seen_by_others=True)
    assert found(search, MAIL_JOB) == ("allow", "reads")


@pytest.mark.parametrize("helper", ["read_pages", "research_web"])
def test_a_helper_refused_in_a_job_that_mail_started_blames_no_address(
    helper: str,
) -> None:
    call = action(helper, "read", "t", outward=True, seen_by_others=True)
    assert found(call, READ_JOB) == ("allow", "reads")
    refused = decide(call, MAIL_JOB, RULES)
    assert (refused.decision, refused.rule_id) == ("deny", LEFT_OUT)
    assert "address" not in refused.reason and "web_fetch" in refused.reason
