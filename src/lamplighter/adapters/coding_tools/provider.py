"""The tools a coding session has for its copy, beside the built-in ones."""

from lamplighter.adapters.coding_tools.push_branch import (
    MOST_MESSAGE_CHARS,
    PUSH_BRANCH,
    Pushing,
    apply_push,
    check_push,
    plan_push,
    push_asked,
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
_PUSH = (
    "Push the copy as it is now to its own branch on the repository's remote,"
    " as one commit on the base with this message. Asks first, and refuses a"
    " change the tests' rules refuse."
)
_PUSH_ONE_OF_SEVERAL = (
    "Push one repository's folder of the copy as it is now to its own branch on"
    " that repository's remote, as one commit with this message. Asks first."
    " Call it once for each repository you changed."
)
_MESSAGE: JsonObject = {
    "type": "string",
    "minLength": 1,
    "maxLength": MOST_MESSAGE_CHARS,
    "description": "The commit message.",
}


class CodingTools:
    """The coding tools of one copy. Satisfies ToolProvider.

    `rules` are the test rules of the copy's repository, and with no command
    in them `run_tests` is not listed: the agent runs what it finds with the
    shell. `output_cap` is
    the most characters of a result the model reads. `pushing` is where
    the copy's pushes go, or None when no repository of it has a remote, and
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
        """Give `push_branch` when the copy has a remote, then `run_tests` when it can.

        Both work on the copy as saved right before the call.
        """
        tests = (tests_entry(self._output_cap),) if self._rules.command else ()
        if self._pushing is None:
            return tests
        # A push is seen by whoever can read the remote, so it asks in a
        # session that read text from outside, whatever your rules say.
        push = ToolEntry(
            _push_spec(tuple(place.repo for place in self._pushing.places)),
            "external_message",
            self._output_cap,
            taints=False,
            outward=True,
            outside=False,
            seen_by_others=True,
            saves_first=True,
        )
        return (push, *tests)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give a push's remote and branch, or `workspace:<id>` for the rest."""
        if name == PUSH_BRANCH and self._pushing is not None:
            place = push_asked(self._pushing, arguments)
            # One with a problem goes nowhere: its plan gives the problem.
            if not isinstance(place, str):
                return place.target()
        return f"workspace:{self._workspace_id}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Run `run_tests` on the copy's newest save."""
        if name != RUN_TESTS or not self._rules.command:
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
        place = push_asked(self._pushing, arguments)
        if isinstance(place, str):
            return ToolResult(place, True, "none")
        return await plan_push(self._pushing, place, str(arguments["message"]))

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Push the commit the plan holds."""
        if name != PUSH_BRANCH or self._pushing is None:
            return no_such_tool(name, "a change")
        place = push_asked(self._pushing, arguments)
        if isinstance(place, str):
            return ToolResult(place, True, "none")
        return await apply_push(self._pushing, place, str(arguments["message"]), plan)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say whether a push's branch is at its commit, or None."""
        if self._pushing is None:
            return None
        return await check_push(self._pushing, probe)


def _push_spec(repos: tuple[str, ...]) -> ToolSpec:
    # A copy of one repository has only one to push, so nothing asks which.
    if len(repos) == 1:
        return ToolSpec(PUSH_BRANCH, _PUSH, _schema({"message": _MESSAGE}))
    which: JsonObject = {
        "type": "string",
        "enum": list(repos),
        "description": "The repository to push.",
    }
    properties: JsonObject = {"message": _MESSAGE, "repository": which}
    return ToolSpec(PUSH_BRANCH, _PUSH_ONE_OF_SEVERAL, _schema(properties))


def _schema(properties: JsonObject) -> JsonObject:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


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
