"""The tools a coding session has for its copy, beside the built-in ones."""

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


class CodingTools:
    """The coding tools of one copy. Satisfies ToolProvider.

    `rules` are the test rules of the copy's repository. `output_cap` is
    the most characters of a result the model reads.
    """

    def __init__(
        self,
        workspace: Workspace,
        runner: TestRunner,
        workspace_id: str,
        rules: TestRules,
        output_cap: int,
    ) -> None:
        """Work on the copy `workspace_id` of `workspace`."""
        self._workspace = workspace
        self._runner = runner
        self._workspace_id = workspace_id
        self._rules = rules
        self._output_cap = output_cap

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give `run_tests`: a read of the copy, saved first."""
        # Its text is your tests' output and the agent's own code, neither
        # of which is text from outside.
        return (
            ToolEntry(
                _SPEC,
                "read",
                self._output_cap,
                taints=False,
                outward=False,
                outside=False,
                seen_by_others=False,
                saves_first=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give `workspace:<id>`: every coding tool works on the whole copy."""
        del name, arguments
        return f"workspace:{self._workspace_id}"

    async def call(self, name: str, arguments: JsonObject) -> ToolResult | Failure:
        """Run `run_tests` on the copy's newest save."""
        if name != RUN_TESTS:
            return Failure(
                kind="invalid_input",
                effect="none",
                message=f"There is no tool named {name}.",
                source=_SOURCE,
            )
        if arguments:
            return ToolResult(NO_ARGUMENTS, True, "none")
        return await run_tests(
            self._workspace, self._runner, self._workspace_id, self._rules
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: `run_tests` is a read."""
        del arguments
        return _not_a_change(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan
    ) -> ToolResult | Failure:
        """Refuse: `run_tests` is a read."""
        del arguments, plan
        return _not_a_change(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: no coding tool makes a probe."""
        del probe
        return None


def _not_a_change(name: str) -> Failure:
    return Failure(
        kind="invalid_input",
        effect="none",
        message=f"{name} is a read, so it has no plan.",
        source=_SOURCE,
    )
