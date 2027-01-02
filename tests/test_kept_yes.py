"""The rule "Always allow" would make: when it is offered, and what it allows."""

import asyncio
import dataclasses

import pytest

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core.kept_yes import command_to_allow, may_be_kept, rule_for
from lamplighter.core.policy import MODE_ASK, NO_RULE, Decision, Rule, table_decision
from lamplighter.ports import (
    Action,
    JsonObject,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from lamplighter.ports.json_value import JsonValue
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SPEC
from tests.test_asking import calls, one_run, payloads, says

ASKED = Decision("ask", NO_RULE, "no rule allows it")
READS = Rule("reads", "allow", action_class="read")


def shell(line: str, tool: str = "shell") -> Action:
    return Action(
        tool=tool,
        action_class="irreversible",
        target=line,
        args={"command": line},
        action_hash="a" * 64,
        outward=False,
        session_id="s1",
        reply_seq=1,
        call_index=0,
        attempt=1,
        effect_key="e",
        seen_by_others=False,
    )


@pytest.mark.parametrize("line", ["sips -z 100 100 a.png", "sips", "'sips' a.png"])
def test_a_plain_command_can_be_allowed_from_now_on(line: str) -> None:
    assert command_to_allow(shell(line), ASKED, [READS]) == ("sips", "*")


@pytest.mark.parametrize(
    "line",
    [
        # Each runs what its arguments, a file or a setting tell it to.
        "python3 make.py",
        "python3.13 make.py",
        "Python make.py",
        "bash -c ls",
        "git status",
        "find . -name a.png",
        "make all",
        "osascript a.scpt",
        "open a.html",
        "caffeinate -i ls",
        "rg --pre ./x a",
        "sort --compress-program=./x a",
        # Each puts bytes of the run's choice anywhere in the folder.
        "cp a.png b.png",
        "tee a.txt",
        # Each takes something away.
        "rm a.png",
        "mv a.png b.png",
        # Not one plain command, or a program named by its place.
        "sips a.png && ls",
        "sips $NAME",
        "./sips a.png",
        "bin/sips a.png",
        "A=b sips a.png",
    ],
)
def test_nothing_is_offered_for_a_line_that_could_do_anything(line: str) -> None:
    assert command_to_allow(shell(line), ASKED, [READS]) is None


def test_nothing_is_offered_where_a_rule_would_change_nothing() -> None:
    line = shell("sips a.png")
    # Your chat's mode asks before each change, whatever the table says.
    assert command_to_allow(line, Decision("ask", MODE_ASK, "mode"), [READS]) is None
    # A rule of yours asks, and the stricter rule stands.
    yours = Rule("ask_shell", "ask", tool="shell")
    asked = Decision("ask", "ask_shell", "rule ask_shell")
    assert command_to_allow(line, asked, [READS, yours]) is None
    assert command_to_allow(shell("sips", tool="launch"), ASKED, [READS]) is None


def test_the_rule_allows_that_command_and_no_other() -> None:
    rule = rule_for(("sips", "*"), [READS])
    assert rule is not None
    assert rule == Rule("always_sips", "allow", "shell", command=("sips", "*"))

    def decided(line: str) -> str:
        args: JsonObject = {"command": line}
        return table_decision("shell", "irreversible", args, [rule]).decision

    assert decided("sips b.png") == "allow"
    assert decided("ls") == "ask"
    assert decided("sips b.png; ls") == "ask"


def test_an_offer_made_before_an_update_is_checked_again() -> None:
    assert may_be_kept(("sips", "*"))
    assert not may_be_kept(("cp", "*"))
    assert not may_be_kept(("sips", "-z"))
    assert not may_be_kept(())


def test_a_rule_there_already_is_not_made_twice_and_an_id_is_never_shared() -> None:
    held = Rule("by_hand", "allow", "shell", command=("sips", "*"))
    assert rule_for(("sips", "*"), [held]) is None
    taken = Rule("always_sips", "deny", "shell", command=("sips", "x"))
    found = rule_for(("sips", "*"), [taken])
    assert found is not None and found.id == "always_sips_2"


# The question carries it.


class ShellTool(ScriptedTool):
    """A made-up shell: a scripted tool whose change cannot be undone."""

    @property
    def entry(self) -> ToolEntry:
        """The tool's entry, as the real shell's is classed."""
        return dataclasses.replace(super().entry, action_class="irreversible")


class UndoneShellTool(ScriptedTool):
    """A made-up shell whose every change an undo puts back."""

    @property
    def entry(self) -> ToolEntry:
        """The tool's entry, as a change that a press says yes to."""
        return dataclasses.replace(super().entry, action_class="compensable")


async def _nothing(arguments: JsonObject) -> ToolResult:
    raise AssertionError(f"nothing runs before a yes: {arguments}")


async def _page(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult("A page.", False, "none")


async def _others_skill(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult("A skill.", False, "none", clean=True, others_skill="sorting")


def _asks(
    line: str, first: str | None = None, shell_tool: type[ScriptedTool] = ShellTool
) -> JsonValue:
    schema: JsonObject = {
        "type": "object",
        "properties": {"command": {"type": "string"}},
    }
    tools = ScriptedTools(
        [
            shell_tool(ToolSpec("shell", "Run.", schema), _nothing),
            ScriptedTool(ToolSpec("page", "Read.", schema), _page, taints=True),
            ScriptedTool(
                ToolSpec("load_skill", "Load.", schema), _others_skill, taints=True
            ),
        ]
    )
    before = [] if first is None else [calls(ToolCallPart("c0", first, {}))]
    spec = dataclasses.replace(SPEC, rules=(READS,))
    # The question runs out unanswered, and the model says so.
    asks = calls(ToolCallPart("c1", "shell", {"command": line}))
    turns = [*before, asks, says("It was not run.")]
    loop = in_memory(ModelByRequest(in_order(*turns)), tools=tools)
    events = asyncio.run(one_run(loop, spec, "Make it smaller."))
    (asked,) = payloads(events, "approval_asked")
    return asked.get("always")


def test_the_question_says_what_always_allow_would_allow() -> None:
    assert _asks("sips a.png") == ["sips", "*"]
    assert _asks("rm a.png") is None


@pytest.mark.parametrize("first", ["page", "load_skill"])
def test_after_the_words_of_others_a_question_offers_no_rule(first: str) -> None:
    # A page, or a skill someone else wrote, may have chosen the command.
    assert _asks("sips a.png", first) is None


def test_a_question_a_press_answers_offers_no_rule() -> None:
    # The rule takes a touch, and this question takes none.
    offered = _asks("sips a.png", shell_tool=UndoneShellTool)
    assert offered is None
