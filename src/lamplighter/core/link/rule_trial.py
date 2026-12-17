"""What a rule would have done to the questions put to you, had it been in force.

A rule is tried in the table it would join: the strictest rule that
matches decides, so a rule that allows removes a question only where no
stricter rule of the table matched it. A question a fixed rule asked, or
one that needed the stronger confirmation, is asked whatever the table
says, so a rule that would allow it still asks it.
"""

from collections.abc import Sequence

from lamplighter.core.button_answers import CANNOT_UNDO
from lamplighter.core.link.past_questions import PastQuestion
from lamplighter.core.policy import NO_RULE, RESERVED_IDS, Rule, table_decision
from lamplighter.ports.owner_records import RuleTrial

# How many questions of each kind a trial names, to read.
EXAMPLES_EACH = 3


def rule_trial(
    questions: Sequence[PastQuestion], table: Sequence[Rule], rule: Rule
) -> RuleTrial:
    """Try `rule` in `table` against the questions, newest first.

    A rule that asks or denies allows nothing, so it removes no question.
    """
    joined = [*table, rule]
    removed: list[str] = []
    still: list[str] = []
    against: list[str] = []
    for question in questions:
        found = table_decision(
            question.tool, question.action_class, question.args, joined
        )
        if found.decision != "allow":
            continue
        if not asked_by_the_table(question):
            still.append(question.id)
        elif question.answer == "yes":
            removed.append(question.id)
        elif question.answer == "no":
            against.append(question.id)
    examples = (
        *removed[:EXAMPLES_EACH],
        *still[:EXAMPLES_EACH],
        *against[:EXAMPLES_EACH],
    )
    return RuleTrial(
        looked_at=len(questions),
        would_remove=len(removed),
        still_ask=len(still),
        against_a_no=len(against),
        examples=examples,
    )


def asked_by_the_table(question: PastQuestion) -> bool:
    """Say whether the rule table alone put the question, so a rule could remove it.

    A fixed rule asks whatever the table says, and so does a question
    only the question's code could answer: a change that cannot be undone,
    one after outside text, and one that outlasts the session.
    """
    # A question saved before questions kept their code's reason is judged
    # by its class alone.
    if question.code_reason is not None or question.action_class in CANNOT_UNDO:
        return False
    return question.rule_id == NO_RULE or question.rule_id not in RESERVED_IDS
