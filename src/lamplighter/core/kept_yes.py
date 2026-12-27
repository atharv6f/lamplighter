"""The rule "Always allow" would make of a command you are asked about. Pure.

It is offered only for a line that reads for sure as one plain command, and
only for a program on a short list: one that reads, converts or makes files,
and has no way to run another program or take a file away. A list of the
dangerous ones would never be whole. The wall round each command stands either
way. The rule only takes away the question.
"""

from collections.abc import Sequence

from lamplighter.core.action import Action
from lamplighter.core.policy import (
    NO_RULE,
    RESERVED_IDS,
    Decision,
    Rule,
    table_decision,
)
from lamplighter.core.shell_words import shell_words

_SHELL = "shell"
# Before a program joins this list, read its manual for a flag that runs another
# program or a plug-in: `rg` has one, and so have `sort`, `tar` and `ffmpeg`.
# One that copies bytes it is given, as `cp` and `tee` do, stays out too.
_MAY_BE_KEPT = frozenset(
    [
        "afconvert",
        "afinfo",
        "cal",
        "cat",
        "cksum",
        "cmp",
        "column",
        "comm",
        "cut",
        "cwebp",
        "date",
        "df",
        "diff",
        "du",
        "dwebp",
        "echo",
        "expr",
        "ffprobe",
        "file",
        "fold",
        "grep",
        "head",
        "jq",
        "ls",
        "md5",
        "mdls",
        "mkdir",
        "nl",
        "od",
        "paste",
        "pdfimages",
        "pdfinfo",
        "pdfseparate",
        "pdftoppm",
        "pdftotext",
        "pdfunite",
        "plutil",
        "printf",
        "seq",
        "shasum",
        "sips",
        "stat",
        "strings",
        "tail",
        "textutil",
        "tr",
        "wc",
    ]
)


def command_to_allow(
    action: Action, asked: Decision, rules: Sequence[Rule]
) -> tuple[str, ...] | None:
    """Give the `command` of the rule that would let such a call run, or None.

    `asked` is why this call asks. A fixed rule or the chat's mode asks
    whatever the table says, so nothing is offered then, nor where a rule of
    yours that asks or refuses would still stand above the new one.
    """
    if action.tool != _SHELL:
        return None
    if asked.rule_id != NO_RULE and asked.rule_id in RESERVED_IDS:
        return None
    line = action.args.get("command")
    words = shell_words(line) if isinstance(line, str) else None
    if words is None or words[0] not in _MAY_BE_KEPT:
        return None
    command = (words[0], "*")
    rule = Rule("offered", "allow", _SHELL, command=command)
    table = [*rules, rule]
    with_it = table_decision(_SHELL, action.action_class, action.args, table)
    return command if with_it.decision == "allow" else None


def rule_for(command: Sequence[str], taken: Sequence[Rule]) -> Rule | None:
    """Give the rule that allows the command, with an id of its own.

    None when the table holds one like it already.
    """
    wanted = tuple(command)
    if any((r.decision, r.tool, r.command) == ("allow", _SHELL, wanted) for r in taken):
        return None
    base = f"always_{wanted[0]}"
    ids = {rule.id for rule in taken}
    count, rule_id = 1, base
    while rule_id in ids:
        count += 1
        rule_id = f"{base}_{count}"
    return Rule(rule_id, "allow", _SHELL, command=wanted)


def may_be_kept(command: Sequence[str]) -> bool:
    """Say whether a command offered earlier would still be offered today.

    A question can wait for days, and an update may take a program off the list.
    """
    return len(command) == 2 and command[0] in _MAY_BE_KEPT and command[1] == "*"
