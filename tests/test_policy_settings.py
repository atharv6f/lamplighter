"""The `[policy]` section: each refusal by one line, and the checks against tools."""

import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.config import load_config
from lamplighter.app.policy_settings import SHIPPED_RULES, check_rules, read_policy
from lamplighter.core.policy import PolicySettings, Rule
from lamplighter.ports import ToolEntry, ToolSpec
from tests.settings_text import GOOD, POLICY

SETTINGS = Path(__file__).resolve().parent.parent / "lamplighter.toml"
SHELL_RULE: dict[str, Any] = {
    "id": "run_tests",
    "decision": "allow",
    "tool": "shell",
    "command": ["uv", "run", "pytest", "*"],
}


def with_rules(*rules: dict[str, Any]) -> dict[str, Any]:
    return {"approval_minutes": 30, "rules": list(rules)}


def refusal(table: Any) -> str:
    with pytest.raises(ValueError) as raised:
        read_policy(table)
    return str(raised.value)


def test_the_shipped_section_reads() -> None:
    found = read_policy(
        with_rules(
            {"id": "reads", "decision": "allow", "action_class": "read"},
            SHELL_RULE,
        )
    )
    assert found == PolicySettings(
        approval_minutes=30,
        rules=(
            Rule(id="reads", decision="allow", action_class="read"),
            Rule(
                id="run_tests",
                decision="allow",
                tool="shell",
                command=("uv", "run", "pytest", "*"),
            ),
        ),
    )


def test_no_rules_is_an_empty_table() -> None:
    assert read_policy({"approval_minutes": 5}) == PolicySettings(5, ())


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ("text", "policy: the section must be a table"),
        ({}, "policy: approval_minutes is missing"),
        (
            {"approval_minutes": 30, "mode": "x"},
            "policy: mode is not a setting of this section",
        ),
        (
            {"approval_minutes": 0},
            "policy: approval_minutes must be a whole number from 1 to 10080",
        ),
        (
            {"approval_minutes": 10081},
            "policy: approval_minutes must be a whole number from 1 to 10080",
        ),
        (
            {"approval_minutes": True},
            "policy: approval_minutes must be a whole number from 1 to 10080",
        ),
        (
            {"approval_minutes": 30.0},
            "policy: approval_minutes must be a whole number from 1 to 10080",
        ),
        (
            {"approval_minutes": 30, "rules": {"id": "a"}},
            "policy: rules must be a list of tables",
        ),
        (
            {"approval_minutes": 30, "rules": ["a"]},
            "policy: rules must be a list of tables",
        ),
    ],
)
def test_each_refusal_of_the_section(table: Any, message: str) -> None:
    assert refusal(table) == message


GOOD_RULE = {"id": "r", "decision": "deny", "tool": "shell"}


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        (
            {**GOOD_RULE, "why": "x"},
            "policy.rules[2] (r): why is not a setting of a rule",
        ),
        ({"decision": "deny", "tool": "shell"}, "policy.rules[2]: id is missing"),
        (
            {**GOOD_RULE, "id": "Run"},
            "policy.rules[2]: id must be 1 to 64 of a-z, 0-9 and _, with a letter"
            " first",
        ),
        (
            {**GOOD_RULE, "id": "a" * 65},
            "policy.rules[2]: id must be 1 to 64 of a-z, 0-9 and _, with a letter"
            " first",
        ),
        (
            {**GOOD_RULE, "id": 7},
            "policy.rules[2]: id must be 1 to 64 of a-z, 0-9 and _, with a letter"
            " first",
        ),
        (
            {**GOOD_RULE, "id": "first"},
            "policy.rules[2]: id first is already the id of rule 1",
        ),
        (
            {**GOOD_RULE, "id": "no_rule"},
            "policy.rules[2]: id no_rule is kept for the harness's own rules",
        ),
        ({"id": "r", "tool": "shell"}, "policy.rules[2] (r): decision is missing"),
        (
            {**GOOD_RULE, "decision": "maybe"},
            "policy.rules[2] (r): decision must be allow, ask or deny",
        ),
        (
            {"id": "r", "decision": "deny"},
            "policy.rules[2] (r): a rule needs a tool, an action_class or both",
        ),
        (
            {**GOOD_RULE, "tool": ""},
            "policy.rules[2] (r): tool must be the name of a tool",
        ),
        (
            {**GOOD_RULE, "action_class": "write"},
            "policy.rules[2] (r): action_class must be one of read,"
            " reversible_write, compensable, irreversible, external_message",
        ),
        (
            {"id": "r", "decision": "deny", "tool": "write_file", "command": ["ls"]},
            "policy.rules[2] (r): command is only for the tools shell and"
            " read_only_shell",
        ),
        (
            {"id": "r", "decision": "deny", "action_class": "read", "command": ["ls"]},
            "policy.rules[2] (r): command is only for the tools shell and"
            " read_only_shell",
        ),
        (
            {**GOOD_RULE, "command": []},
            "policy.rules[2] (r): command must be a list of 1 to 64 words",
        ),
        (
            {**GOOD_RULE, "command": ["a"] * 65},
            "policy.rules[2] (r): command must be a list of 1 to 64 words",
        ),
        (
            {**GOOD_RULE, "command": "ls -la"},
            "policy.rules[2] (r): command must be a list of 1 to 64 words",
        ),
        (
            {**GOOD_RULE, "command": ["ls", "a b"]},
            "policy.rules[2] (r): word 2 of command must be 1 to 1000 ASCII"
            " letters, digits and marks of - _ . / : , + @ % =",
        ),
        (
            {**GOOD_RULE, "command": ["ls", ""]},
            "policy.rules[2] (r): word 2 of command must be 1 to 1000 ASCII"
            " letters, digits and marks of - _ . / : , + @ % =",
        ),
        (
            {**GOOD_RULE, "command": ["ls", "x" * 1001]},
            "policy.rules[2] (r): word 2 of command must be 1 to 1000 ASCII"
            " letters, digits and marks of - _ . / : , + @ % =",
        ),
        (
            {**GOOD_RULE, "command": ["ls", "café"]},
            "policy.rules[2] (r): word 2 of command must be 1 to 1000 ASCII"
            " letters, digits and marks of - _ . / : , + @ % =",
        ),
        (
            {**GOOD_RULE, "command": ["ls", 3]},
            "policy.rules[2] (r): word 2 of command must be 1 to 1000 ASCII"
            " letters, digits and marks of - _ . / : , + @ % =",
        ),
        (
            {**GOOD_RULE, "command": ["*"]},
            "policy.rules[2] (r): * may be only the last word of command, and"
            " not the only one",
        ),
        (
            {**GOOD_RULE, "command": ["git", "*", "log"]},
            "policy.rules[2] (r): * may be only the last word of command, and"
            " not the only one",
        ),
        (
            {**GOOD_RULE, "command": ["if", "x"]},
            "policy.rules[2] (r): command may not start with if, a reserved"
            " word of bash",
        ),
        (
            {**GOOD_RULE, "command": ["A=1", "ls"]},
            "policy.rules[2] (r): command may not start with a word that holds =",
        ),
        (
            {**GOOD_RULE, "command": ["%1"]},
            "policy.rules[2] (r): command may not start with a word that starts with %",
        ),
    ],
)
def test_each_refusal_of_a_rule(rule: dict[str, Any], message: str) -> None:
    first = {"id": "first", "decision": "allow", "action_class": "read"}
    assert refusal(with_rules(first, rule)) == message


@pytest.mark.parametrize(
    "runner",
    [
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
    ],
)
def test_a_rule_for_a_program_that_runs_other_commands_is_refused(
    runner: str,
) -> None:
    rule = {**GOOD_RULE, "command": [runner, "*"]}
    assert refusal(with_rules(rule)) == (
        f"policy.rules[1] (r): command may not start with {runner}, which runs"
        " other commands"
    )


def test_a_star_as_the_last_word_is_taken() -> None:
    read = read_policy(with_rules({**GOOD_RULE, "command": ["git", "*"]}))
    assert read.rules[0].command == ("git", "*")


def entry(name: str, action_class: Any) -> ToolEntry:
    spec = ToolSpec(name=name, description="d", arguments_schema={"type": "object"})
    return ToolEntry(spec, action_class, 30_000, False, False, False, False)


ENTRIES = {
    "shell": entry("shell", "irreversible"),
    "read_file": entry("read_file", "read"),
}


def test_a_rule_for_a_tool_that_is_not_listed_is_refused() -> None:
    rules = (
        Rule(id="ok", decision="allow", action_class="read"),
        Rule(id="typo", decision="deny", tool="shel"),
    )
    with pytest.raises(ValueError) as raised:
        check_rules(rules, ENTRIES)
    assert str(raised.value) == "policy.rules[2] (typo): shel is not a listed tool"


def test_a_rule_for_a_tool_that_starts_a_helper_passes_unlisted() -> None:
    # A helper has no tool that starts another, and what the owner set for
    # reading websites must still let it start.
    rules = (Rule(id="allow_research", decision="allow", tool="research_web"),)
    check_rules(rules, ENTRIES)


def test_the_rule_for_commands_passes_where_no_shell_is_listed() -> None:
    listed = {name: each for name, each in ENTRIES.items() if name != "shell"}
    check_rules((Rule("commands", "allow", tool="shell"),), listed)


def test_a_connector_tool_s_rule_passes_unlisted_and_is_checked_listed() -> None:
    # A private chat lists no connector, and a review can take a row away,
    # so the same settings must still start the chat.
    rules = (Rule(id="notes", decision="deny", tool="notes__add_note"),)
    check_rules(rules, ENTRIES)
    wrong = (
        Rule(id="never", decision="deny", tool="notes__add_note", action_class="read"),
    )
    listed = {
        **ENTRIES,
        "notes__add_note": entry("notes__add_note", "reversible_write"),
    }
    with pytest.raises(ValueError) as raised:
        check_rules(wrong, listed)
    assert str(raised.value) == (
        "policy.rules[1] (never): notes__add_note has the class reversible_write, not"
        " read, so the rule never matches"
    )


def test_a_rule_whose_tool_has_another_class_is_refused() -> None:
    rules = (Rule(id="never", decision="deny", tool="shell", action_class="read"),)
    with pytest.raises(ValueError) as raised:
        check_rules(rules, ENTRIES)
    assert str(raised.value) == (
        "policy.rules[1] (never): shell has the class irreversible, not read,"
        " so the rule never matches"
    )


def test_rules_that_fit_the_tools_pass() -> None:
    rules = (
        Rule(id="a", decision="allow", tool="shell", action_class="irreversible"),
        Rule(id="b", decision="ask", action_class="external_message"),
    )
    check_rules(rules, ENTRIES)


def test_the_settings_file_needs_the_section(tmp_path: Path) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(GOOD.replace(POLICY, ""), encoding="utf-8")
    with pytest.raises(ValueError) as raised:
        load_config(settings)
    assert str(raised.value) == "policy: the section is missing"


def test_the_settings_file_gives_its_table(tmp_path: Path) -> None:
    settings = tmp_path / "lamplighter.toml"
    settings.write_text(GOOD, encoding="utf-8")
    assert load_config(settings).policy == PolicySettings(
        approval_minutes=30,
        rules=(
            Rule(id="reads", decision="allow", action_class="read"),
            Rule(id="file_changes", decision="allow", action_class="reversible_write"),
        ),
    )


def test_the_shipped_settings_file_has_the_shipped_table() -> None:
    shipped = load_config(Path(__file__).parents[1] / "lamplighter.toml")
    assert shipped.policy.approval_minutes == 4320
    assert [rule.id for rule in shipped.policy.rules] == [
        "reads",
        "file_changes",
        "commands",
        "changes_with_an_undo",
    ]


def test_the_rules_kept_as_shipped_are_the_settings_file_s() -> None:
    shipped = tomllib.loads(SETTINGS.read_text(encoding="utf-8"))["policy"]
    assert read_policy(shipped).rules == SHIPPED_RULES
