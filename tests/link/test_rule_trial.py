"""The questions put to you, a rule tried against them, and rules offered for a yes."""

import dataclasses
from typing import Literal

from lamplighter.core.event_types import APPROVAL_ANSWERED
from lamplighter.core.link.past_questions import PastQuestion, past_questions
from lamplighter.core.link.rule_suggestions import suggested_rules
from lamplighter.core.link.rule_trial import rule_trial
from lamplighter.core.policy import Rule
from lamplighter.ports import ActionClass, Event, ToolCallPart
from lamplighter.ports.json_value import JsonObject
from tests.link.made_events import Log

SHIPPED = (
    Rule("reads", "allow", action_class="read"),
    Rule("file_changes", "allow", action_class="reversible_write"),
)


def call(name: str, **args: str) -> ToolCallPart:
    return ToolCallPart(id="call-1", name=name, arguments=dict(args))


def answered(log: Log, approval_id: str, answer: str, by: str = "you") -> Event:
    payload: JsonObject = {
        "approval_id": approval_id,
        "answer": answer,
        "answered_by": by,
    }
    return log.in_run(APPROVAL_ANSWERED, payload)


def asked(
    number: int,
    tool: str = "send_mail",
    answer: Literal["yes", "no"] | None = "yes",
    action_class: ActionClass = "compensable",
    rule_id: str = "no_rule",
    code_reason: str | None = None,
    command: str | None = None,
) -> PastQuestion:
    args: JsonObject = {} if command is None else {"command": command}
    return PastQuestion(
        id=f"q{number}",
        at=f"2026-12-01T09:00:{number:02d}.000Z",
        tool=tool,
        action_class=action_class,
        args=args,
        rule_id=rule_id,
        code_reason=code_reason,
        answer=answer,
    )


# Reading the questions from a session's events.


def test_each_question_is_read_with_its_call_and_your_answer() -> None:
    log = Log()
    events = [
        log.started(),
        log.run(),
        log.replied(call("shell", command="git status")),
        log.question(3, action_class="compensable", rule_id="no_rule"),
        answered(log, "q1", "yes"),
    ]
    (question,) = past_questions(events)
    assert (question.id, question.tool, question.args) == (
        "q1",
        "shell",
        {"command": "git status"},
    )
    assert (question.rule_id, question.answer) == ("no_rule", "yes")


def test_a_question_the_bench_answered_was_never_yours() -> None:
    log = Log()
    events = [
        log.started(),
        log.run(),
        log.replied(call("send_mail")),
        log.question(3),
        answered(log, "q1", "yes", by="bench"),
    ]
    assert past_questions(events) == ()


def test_a_question_whose_call_is_not_in_its_reply_is_left_out() -> None:
    log = Log()
    events = [
        log.started(),
        log.run(),
        log.replied(call("send_mail")),
        log.question(3, call_id="another-call"),
    ]
    assert past_questions(events) == ()


def test_a_question_with_no_answer_has_none() -> None:
    log = Log()
    events = [log.started(), log.run(), log.replied(call("send_mail")), log.question(3)]
    (question,) = past_questions(events)
    assert question.answer is None


# Trying a rule.


def test_a_rule_that_allows_removes_your_yeses_and_names_your_noes() -> None:
    questions = [asked(1), asked(2, answer="no"), asked(3, tool="read_page")]
    trial = rule_trial(questions, SHIPPED, Rule("mail", "allow", tool="send_mail"))
    assert (trial.looked_at, trial.would_remove, trial.against_a_no) == (3, 1, 1)
    assert (trial.still_ask, trial.examples) == (0, ("q1", "q2"))


def test_a_fixed_rule_or_the_stronger_confirmation_still_asks() -> None:
    questions = [
        asked(1, rule_id="tainted_outward"),
        asked(2, code_reason="cannot_undo"),
        asked(3, action_class="irreversible"),
    ]
    trial = rule_trial(questions, SHIPPED, Rule("mail", "allow", tool="send_mail"))
    assert (trial.would_remove, trial.still_ask) == (0, 3)


def test_a_stricter_rule_of_the_table_still_wins() -> None:
    table = (*SHIPPED, Rule("mail_asks", "ask", tool="send_mail"))
    trial = rule_trial([asked(1)], table, Rule("mail", "allow", tool="send_mail"))
    assert trial.would_remove == 0


def test_a_rule_that_asks_or_denies_removes_nothing() -> None:
    trial = rule_trial([asked(1)], SHIPPED, Rule("mail", "deny", tool="send_mail"))
    assert (trial.looked_at, trial.would_remove, trial.examples) == (1, 0, ())


# Offering rules.


def test_a_call_you_said_yes_to_three_times_is_offered() -> None:
    questions = [asked(n) for n in (3, 2, 1)]
    (offer,) = suggested_rules(questions, SHIPPED)
    assert offer == Rule("allow_send_mail", "allow", tool="send_mail")


def test_one_no_and_too_few_yeses_offer_nothing() -> None:
    assert suggested_rules([asked(1), asked(2)], SHIPPED) == ()
    noes = [asked(1), asked(2), asked(3), asked(4, answer="no")]
    assert suggested_rules(noes, SHIPPED) == ()


def test_a_shell_line_is_offered_by_its_exact_words() -> None:
    questions = [
        asked(n, tool="shell", command="git push origin main") for n in (1, 2, 3)
    ]
    (offer,) = suggested_rules(questions, SHIPPED)
    assert offer.command == ("git", "push", "origin", "main")
    assert (offer.id, offer.tool) == ("allow_git", "shell")


def test_no_offer_for_a_fixed_rule_a_change_that_cannot_be_undone_or_outside_text() -> (
    None
):
    for made in (
        [asked(n, rule_id="tainted_outward") for n in (1, 2, 3)],
        [asked(n, code_reason="outside_text") for n in (1, 2, 3)],
        [asked(n, action_class="irreversible") for n in (1, 2, 3)],
    ):
        assert suggested_rules(made, SHIPPED) == (), made


def test_an_offer_takes_an_id_no_rule_has() -> None:
    table = (*SHIPPED, Rule("allow_send_mail", "ask", tool="other"))
    (offer,) = suggested_rules([asked(n) for n in (1, 2, 3)], table)
    assert offer.id == "allow_send_mail_2"


def test_a_call_the_table_allows_already_is_not_offered() -> None:
    questions = [asked(n, action_class="read") for n in (1, 2, 3)]
    assert suggested_rules(questions, SHIPPED) == ()


def test_a_question_after_outside_text_is_marked_so() -> None:
    log = Log()
    events = [
        log.started(),
        log.message("Made-up forwarded text.", outside=True),
        log.run(),
        log.replied(call("send_mail")),
        log.question(4),
    ]
    (question,) = past_questions(events)
    assert question.after_outside_text is True


def test_a_question_the_table_now_allows_is_not_the_rule_s_to_count() -> None:
    table = (*SHIPPED, Rule("mail", "allow", tool="send_mail"))
    trial = rule_trial([asked(1)], table, Rule("all_shell", "deny", tool="shell"))
    assert (trial.would_remove, trial.still_ask, trial.examples) == (0, 0, ())
    trial = rule_trial([asked(1)], table, Rule("more_mail", "allow", tool="send_mail"))
    assert trial.would_remove == 0


def test_no_offer_where_a_stricter_rule_of_the_table_still_asks() -> None:
    table = (*SHIPPED, Rule("ask_mail", "ask", tool="send_mail"))
    assert suggested_rules([asked(n) for n in (1, 2, 3)], table) == ()


def test_no_offer_for_a_call_asked_after_outside_text() -> None:
    questions = [
        dataclasses.replace(asked(n), after_outside_text=True) for n in (1, 2, 3)
    ]
    assert suggested_rules(questions, SHIPPED) == ()
