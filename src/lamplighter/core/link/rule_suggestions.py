"""Rules offered for a yes you keep giving.

A call you said yes to again and again, and never no, is offered as a
rule that allows it: a tool by its name, or a shell line by its exact
words. Only a question the rule table alone put is counted, so no rule
is ever offered for a fixed rule's question, for a change that cannot be
undone, or for a call after outside text. An offer changes nothing: you
add it with `rule.put`, which asks you to confirm.
"""

import re
from collections.abc import Sequence

from lamplighter.core.link.past_questions import PastQuestion
from lamplighter.core.link.rule_trial import asked_by_the_table, lets_through
from lamplighter.core.policy import Rule
from lamplighter.core.shell_words import shell_words

# How many yeses, with no no, make a call worth a rule.
YESES_FOR_A_RULE = 3
_SHELL_TOOLS = ("shell", "read_only_shell")
# A rule's id is 1 to 64 of a-z, 0-9 and _, with a letter first.
_NOT_IN_AN_ID = re.compile(r"[^a-z0-9_]+")
_MOST_ID_CHARS = 64

# What one offer allows: a tool, and for a shell line its words.
type _Call = tuple[str, tuple[str, ...] | None]


def suggested_rules(
    questions: Sequence[PastQuestion], table: Sequence[Rule]
) -> tuple[Rule, ...]:
    """Give a rule for each call you said yes to often enough, and never no.

    `questions` are newest first, and so are the offers. A call the table
    allows already, or that a stricter rule of it asks, is not offered,
    nor one asked after the session read outside text.
    """
    yeses: dict[_Call, int] = {}
    refused: set[_Call] = set()
    newest: dict[_Call, PastQuestion] = {}
    for question in questions:
        call = _call(question)
        if call is None or not asked_by_the_table(question):
            continue
        if question.after_outside_text:
            # Outside text may have chosen the call, so your yes to it is
            # no reason to allow it without asking.
            continue
        newest.setdefault(call, question)
        if question.answer == "no":
            refused.add(call)
        elif question.answer == "yes":
            yeses[call] = yeses.get(call, 0) + 1
    taken = {rule.id for rule in table}
    offers: list[Rule] = []
    for call, question in newest.items():
        if call in refused or yeses.get(call, 0) < YESES_FOR_A_RULE:
            continue
        rule_id = _free_id(call, taken)
        offer = Rule(rule_id, "allow", tool=call[0], command=call[1])
        # An offer must change the answer: not where the table allows the
        # call already, nor where a stricter rule of it still asks.
        if not lets_through(question, table, offer):
            continue
        taken.add(rule_id)
        offers.append(offer)
    return tuple(offers)


def _call(question: PastQuestion) -> _Call | None:
    # A shell line is offered by its exact words, never as the whole tool;
    # a line that cannot be read for sure is not offered at all.
    if question.tool not in _SHELL_TOOLS:
        return (question.tool, None)
    line = question.args.get("command")
    words = shell_words(line) if isinstance(line, str) else None
    return None if words is None else (question.tool, words)


def _free_id(call: _Call, taken: set[str]) -> str:
    tool, words = call
    named = words[0] if words else tool
    base = "allow_" + _NOT_IN_AN_ID.sub("_", named.lower()).strip("_")
    base = base[: _MOST_ID_CHARS - 4].rstrip("_")
    rule_id, count = base, 1
    while rule_id in taken:
        count += 1
        rule_id = f"{base}_{count}"
    return rule_id
