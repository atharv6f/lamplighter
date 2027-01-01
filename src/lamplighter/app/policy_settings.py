"""Reads the `[policy]` section by hand, and checks its rules against the tools."""

import re
from collections.abc import Mapping, Sequence
from typing import cast

from lamplighter.core import (
    RESERVED_IDS,
    PolicySettings,
    Rule,
    Verdict,
    is_connector_name,
)
from lamplighter.core.shell_words import RESERVED_WORDS
from lamplighter.core.sub_run_kinds import KINDS
from lamplighter.ports import ActionClass, ToolEntry

_SECTION_KEYS = frozenset({"approval_minutes", "rules"})
_RULE_KEYS = frozenset({"id", "decision", "tool", "action_class", "command"})
_ID = re.compile(r"[a-z][a-z0-9_]{0,63}")
# A week.
_MOST_MINUTES = 10_080
_SHELL_TOOLS = ("shell", "read_only_shell")
_MOST_WORDS = 64
_WORD = re.compile(r"[A-Za-z0-9\-_./:,+@%=]{1,1000}")
_ANY_REST = "*"
# Each runs another command or a line of shell, so a rule for it would
# allow every command behind it.
_RUNNERS = frozenset(
    {
        "builtin",
        "command",
        "eval",
        "exec",
        "source",
        ".",
        "trap",
        "enable",
        "bind",
        "complete",
        "mapfile",
        "env",
        "sh",
        "bash",
        "zsh",
        "dash",
        "ksh",
        "xargs",
        "timeout",
        "nice",
        "nohup",
        "sudo",
        "doas",
    }
)
_CLASSES: tuple[ActionClass, ...] = (
    "read",
    "reversible_write",
    "compensable",
    "irreversible",
    "external_message",
)
_HELPER_TOOLS = frozenset(kind.tool for kind in KINDS.values())
_VERDICTS: tuple[Verdict, ...] = ("allow", "ask", "deny")


def read_policy(table: object) -> PolicySettings:
    """Give the policy the section holds, or raise ValueError naming the first problem.

    No `rules` is an empty table, under which every call asks.
    """
    if not isinstance(table, dict):
        raise ValueError("policy: the section must be a table")
    section = cast(dict[str, object], table)
    for key in section:
        if key not in _SECTION_KEYS:
            raise ValueError(f"policy: {key} is not a setting of this section")
    if "approval_minutes" not in section:
        raise ValueError("policy: approval_minutes is missing")
    minutes = section["approval_minutes"]
    if type(minutes) is not int or not 1 <= minutes <= _MOST_MINUTES:
        raise ValueError(
            f"policy: approval_minutes must be a whole number from 1 to {_MOST_MINUTES}"
        )
    listed = section.get("rules", [])
    if not isinstance(listed, list) or not all(
        isinstance(rule, dict) for rule in cast(list[object], listed)
    ):
        raise ValueError("policy: rules must be a list of tables")
    rules: list[Rule] = []
    for place, rule in enumerate(cast(list[dict[str, object]], listed), start=1):
        rules.append(_rule(place, rule, rules))
    return PolicySettings(approval_minutes=minutes, rules=tuple(rules))


def check_rules(rules: Sequence[Rule], entries: Mapping[str, ToolEntry]) -> None:
    """Raise ValueError for a rule that names no listed tool, or can never match.

    `entries` are the listed tools by name. A typo in a deny rule would
    otherwise refuse nothing. A connector tool that is not listed passes:
    its server's rows come and go with each review, and a private chat
    lists none, so the same settings must start every chat. Its class is
    checked whenever it is listed. A helper's tool passes too: whether it is
    listed follows the settings of the browser and the helpers, and a rule that
    refuses websites must still stand when one is switched on. So does a shell's,
    since the settings that ship have a rule for it and not every set of tools has one.
    """
    for place, rule in enumerate(rules, start=1):
        if rule.tool is None:
            continue
        where = f"policy.rules[{place}] ({rule.id})"
        entry = entries.get(rule.tool)
        own = rule.tool in _HELPER_TOOLS or rule.tool in _SHELL_TOOLS
        if entry is None and (own or is_connector_name(rule.tool)):
            continue
        if entry is None:
            raise ValueError(f"{where}: {rule.tool} is not a listed tool")
        if rule.action_class is not None and rule.action_class != entry.action_class:
            raise ValueError(
                f"{where}: {rule.tool} has the class {entry.action_class}, not"
                f" {rule.action_class}, so the rule never matches"
            )


def _rule(place: int, rule: dict[str, object], before: Sequence[Rule]) -> Rule:
    rule_id = _rule_id(place, rule, before)
    where = f"policy.rules[{place}] ({rule_id})"
    for key in rule:
        if key not in _RULE_KEYS:
            raise ValueError(f"{where}: {key} is not a setting of a rule")
    decision = _decision(where, rule)
    tool, action_class = _tool(where, rule), _action_class(where, rule)
    if tool is None and action_class is None:
        raise ValueError(f"{where}: a rule needs a tool, an action_class or both")
    command = None
    if "command" in rule:
        if tool not in _SHELL_TOOLS:
            raise ValueError(
                f"{where}: command is only for the tools shell and read_only_shell"
            )
        command = _command(where, rule["command"])
    return Rule(rule_id, decision, tool, action_class, command)


def _rule_id(place: int, rule: dict[str, object], before: Sequence[Rule]) -> str:
    where = f"policy.rules[{place}]"
    if "id" not in rule:
        raise ValueError(f"{where}: id is missing")
    rule_id = rule["id"]
    if not isinstance(rule_id, str) or not _ID.fullmatch(rule_id):
        raise ValueError(
            f"{where}: id must be 1 to 64 of a-z, 0-9 and _, with a letter first"
        )
    for earlier, other in enumerate(before, start=1):
        if other.id == rule_id:
            raise ValueError(
                f"{where}: id {rule_id} is already the id of rule {earlier}"
            )
    if rule_id in RESERVED_IDS:
        raise ValueError(f"{where}: id {rule_id} is kept for the harness's own rules")
    return rule_id


def _decision(where: str, rule: dict[str, object]) -> Verdict:
    if "decision" not in rule:
        raise ValueError(f"{where}: decision is missing")
    for verdict in _VERDICTS:
        if rule["decision"] == verdict:
            return verdict
    raise ValueError(f"{where}: decision must be allow, ask or deny")


def _tool(where: str, rule: dict[str, object]) -> str | None:
    tool = rule.get("tool")
    if tool is None:
        return None
    if not isinstance(tool, str) or not tool:
        raise ValueError(f"{where}: tool must be the name of a tool")
    return tool


def _action_class(where: str, rule: dict[str, object]) -> ActionClass | None:
    if "action_class" not in rule:
        return None
    for action_class in _CLASSES:
        if rule["action_class"] == action_class:
            return action_class
    raise ValueError(f"{where}: action_class must be one of {', '.join(_CLASSES)}")


def _command(where: str, given: object) -> tuple[str, ...]:
    words = cast(list[object], given) if isinstance(given, list) else None
    if words is None or not 1 <= len(words) <= _MOST_WORDS:
        raise ValueError(f"{where}: command must be a list of 1 to {_MOST_WORDS} words")
    for place, word in enumerate(words, start=1):
        if word != _ANY_REST and not (isinstance(word, str) and _WORD.fullmatch(word)):
            raise ValueError(
                f"{where}: word {place} of command must be 1 to 1000 ASCII letters,"
                " digits and marks of - _ . / : , + @ % ="
            )
    plain = cast(list[str], words)
    if _ANY_REST in plain[:-1] or plain == [_ANY_REST]:
        raise ValueError(
            f"{where}: * may be only the last word of command, and not the only one"
        )
    _check_first(where, plain[0])
    return tuple(plain)


def _check_first(where: str, first: str) -> None:
    # The checks of a shell line's first word, so a rule names only a line
    # `shell_words` can read.
    if first in RESERVED_WORDS:
        raise ValueError(
            f"{where}: command may not start with {first}, a reserved word of bash"
        )
    if "=" in first:
        raise ValueError(f"{where}: command may not start with a word that holds =")
    if first.startswith("%"):
        raise ValueError(
            f"{where}: command may not start with a word that starts with %"
        )
    if first in _RUNNERS:
        raise ValueError(
            f"{where}: command may not start with {first}, which runs other commands"
        )


# The rules the settings file ships with, so a rule you kept as shipped can
# be told from one you wrote. A test holds them equal to the file's.
SHIPPED_RULES = (
    Rule("reads", "allow", action_class="read"),
    Rule("file_changes", "allow", action_class="reversible_write"),
    Rule("commands", "allow", tool="shell"),
    Rule("changes_with_an_undo", "allow", action_class="compensable"),
)
