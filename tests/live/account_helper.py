"""One small tool in place of an account's own, behind which a helper makes the call.

The chat's model says in words what it wants of an account. A second request to
the same model, which holds that account's tools whole and nothing of the chat,
turns the words into the exact call. The call's own result goes back to the chat,
so nothing is summed up on the way.
"""

from collections.abc import Sequence

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.ports import (
    JsonObject,
    Message,
    ModelClient,
    ModelRequest,
    TextEvent,
    TextPart,
    ToolCallEvent,
    ToolCallPart,
    ToolResult,
    ToolSpec,
    UsageEvent,
)
from tests.live.account_questions import Account, Asked, tools_of

_DOES = "Look something up, or make a change, in"
_REQUEST: JsonObject = {
    "type": "string",
    "description": "What to find or do there, in a full sentence.",
}


class Helped:
    """The accounts behind a helper, and the calls it has made."""

    def __init__(
        self, model: ModelClient, given: Sequence[Account], asked: Asked
    ) -> None:
        self._model = model
        self._accounts = {each.server: each for each in given}
        self._tools = tools_of(given, asked)
        self.made: list[ToolCallPart] = []
        self.requests = self.read = self.wrote = 0

    def one_for_all(self) -> ScriptedTools:
        """Give a single tool, which names every account."""
        lines = [
            f"- {name}: {each.title}. {' '.join(each.abouts)}"
            for name, each in self._accounts.items()
        ]
        schema: JsonObject = {
            "type": "object",
            "properties": {
                "account": {"type": "string", "enum": [*self._accounts]},
                "request": _REQUEST,
            },
            "required": ["account", "request"],
            "additionalProperties": False,
        }
        about = "\n".join([f"{_DOES} an account the user connected:", *lines])

        async def run(arguments: JsonObject) -> ToolResult:
            server = str(arguments["account"])
            return await self._help(server, str(arguments["request"]))

        spec = ToolSpec("use_account", about, schema)
        return ScriptedTools([ScriptedTool(spec, run, taints=True)])

    def one_for_each(self) -> ScriptedTools:
        """Give a tool for each account, named after it."""
        return ScriptedTools([self._one(each) for each in self._accounts.values()])

    def _one(self, account: Account) -> ScriptedTool:
        async def run(arguments: JsonObject) -> ToolResult:
            return await self._help(account.server, str(arguments["request"]))

        spec = ToolSpec(
            f"ask_{account.server}",
            f"{_DOES} the user's {account.title}. {' '.join(account.abouts)}",
            {
                "type": "object",
                "properties": {"request": _REQUEST},
                "required": ["request"],
                "additionalProperties": False,
            },
        )
        return ScriptedTool(spec, run, taints=True)

    async def _help(self, server: str, request: str) -> ToolResult:
        account = self._accounts[server]
        calls, said = await self._picked(account, request)
        if not calls:
            return ToolResult(said or "It made no call.", True, "none")
        self.made.extend(calls)
        results: list[str] = []
        for call in calls:
            result = await self._tools.call(call.name, call.arguments or {})
            assert isinstance(result, ToolResult), result
            results.append(f"{call.name}: {result.text}")
        return ToolResult("\n".join(results), False, "none")

    async def _picked(
        self, account: Account, request: str
    ) -> tuple[list[ToolCallPart], str]:
        asking = ModelRequest(
            system=(
                f"You work in the user's {account.title} account for their assistant."
                " Make the tool call that does what it asks. If no tool can do it,"
                " say why in one sentence.",
            ),
            messages=(Message("user", (TextPart(request),)),),
            tools=tuple(
                ToolSpec(tool.name, tool.description, tool.schema)
                for tool in account.tools
            ),
            max_output=2_000,
            cache_hints=(),
            deadline_ms=120_000,
            retries=0,
            reasoning_allowed=False,
        )
        calls: list[ToolCallPart] = []
        said = ""
        self.requests += 1
        known = {tool.name for tool in account.tools}
        async for event in self._model.stream(asking):
            if isinstance(event, ToolCallEvent) and event.part.name in known:
                calls.append(event.part)
            elif isinstance(event, TextEvent):
                said += event.text
            elif isinstance(event, UsageEvent):
                used = event.usage
                counts = (used.input_uncached, used.cache_read, used.cache_write)
                self.read += sum(each or 0 for each in counts)
                self.wrote += used.output or 0
        return calls[:3], said
