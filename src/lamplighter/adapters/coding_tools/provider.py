"""The tools a coding session has for its copy, beside the built-in ones."""

from lamplighter.adapters.coding_tools.push_branch import (
    MOST_MESSAGE_CHARS,
    PUSH_BRANCH,
    Pushing,
    apply_push,
    check_push,
    message_problem,
    plan_push,
)
from lamplighter.adapters.coding_tools.run_tests import run_tests
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    TestRules,
    TestRunner,
    ToolEntry,
    ToolResult,
    ToolSpec,
    Workspace,
)

RUN_TESTS = "run_tests"
NO_ARGUMENTS = "run_tests takes no arguments."
_SOURCE = "ToolProvider/coding"
_SPEC = ToolSpec(
    RUN_TESTS,
    "Run the repository's tests on the copy as it is now, and say whether"
    " the change passes: the change's rules first, then the tests.",
    {"type": "object", "properties": {}, "additionalProperties": False},
)
_PUSH_SPEC = ToolSpec(
    PUSH_BRANCH,
    "Push the copy as it is now to its own branch on the repository's remote,"
    " as one commit on the base with this message. Asks first, and refuses a"
    " change the tests' rules refuse.",
    {
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "minLength": 1,
                "maxLength": MOST_MESSAGE_CHARS,
                "description": "The commit message.",
            }
        },
        "required": ["message"],
        "additionalProperties": False,
    },
)


class CodingTools:
    """The coding tools of one copy. Satisfies ToolProvider.

    `rules` are the test rules of the copy's repository. `output_cap` is
    the most characters of a result the model reads. `pushing` is where
    the copy's pushes go, or None when its repository has no remote, and
    then `push_branch` is not listed.
    """

    def __init__(
        self,
        workspace: Workspace,
        runner: TestRunner,
        workspace_id: str,
        rules: TestRules,
        output_cap: int,
        pushing: Pushing | None,
    ) -> None:
        """Work on the copy `workspace_id` of `workspace`."""
        self._workspace = workspace
        self._runner = runner
        self._workspace_id = workspace_id
        self._rules = rules
        self._output_cap = output_cap
        self._pushing = pushing

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give `push_branch` when the copy has a remote, then `run_tests`.

        Both work on the copy as saved right before the call.
        """
        tests = tests_entry(self._output_cap)
        if self._pushing is None:
            return (tests,)
        # A push is seen by whoever can read the remote, so it asks in a
        # session that read text from outside, whatever your rules say.
        push = ToolEntry(
            _PUSH_SPEC,
            "external_message",
            self._output_cap,
            taints=False,
            outward=True,
            outside=False,
            seen_by_others=True,
            saves_first=True,
        )
        return (push, tests)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give a push's remote and branch, or `workspace:<id>` for the rest."""
        del arguments
        if name == PUSH_BRANCH and self._pushing is not None:
            return self._pushing.place.target()
        return f"workspace:{self._workspace_id}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run `run_tests` on the copy's newest save."""
        if name != RUN_TESTS:
            return no_such_tool(name, "a read")
        if arguments:
            return ToolResult(NO_ARGUMENTS, True, "none")
        return await run_tests(
            self._workspace, self._runner, self._workspace_id, self._rules
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan a push of the copy's newest save."""
        if name != PUSH_BRANCH or self._pushing is None:
            return no_such_tool(name, "a change")
        problem = message_problem(arguments)
        if problem is not None:
            return ToolResult(problem, True, "none")
        return await plan_push(self._pushing, str(arguments["message"]))

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Push the commit the plan holds."""
        if name != PUSH_BRANCH or self._pushing is None:
            return no_such_tool(name, "a change")
        problem = message_problem(arguments)
        if problem is not None:
            return ToolResult(problem, True, "none")
        return await apply_push(self._pushing, str(arguments["message"]), plan)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether a push's branch is at its commit, or None."""
        if self._pushing is None:
            return None
        return await check_push(self._pushing, probe)


def tests_entry(output_cap: int) -> ToolEntry:
    """Give `run_tests`'s entry, which reads the copy as saved right before it."""
    # The tests' text is your tests' output and the agent's own code,
    # neither of which is text from outside.
    return ToolEntry(
        _SPEC,
        "read",
        output_cap,
        taints=False,
        outward=False,
        outside=False,
        seen_by_others=False,
        saves_first=True,
    )


def no_such_tool(name: str, kind: str) -> Failure:
    """Give the failure of a call to a coding tool that is not there."""
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"There is no coding tool named {name} that is {kind}.",
        source=_SOURCE,
    )
