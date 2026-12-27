"""One read that names the repositories your GitHub connection reaches.

GitHub's own server has no tool for it: its search looks through all of
GitHub, and what it lists needs an owner first. So this asks the port that
also fills the app's list of repositories.
"""

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    RepoHost,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

LIST_REPOSITORIES = "list_repositories"
# About 1,000 tokens of names. A person who has more finds the one they mean
# among those they work on now.
_MOST_NAMES = 100


class RepoListing:
    """The one read of one account, on the repositories `host` gives.

    Satisfies ToolProvider.
    """

    def __init__(self, account: str, host: RepoHost) -> None:
        """List what `host` gives at each call, as a tool of the account."""
        self._name = f"{account}__{LIST_REPOSITORIES}"
        self._host = host

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the one read."""
        return (_entry(self._name),)

    def target(self, name: str, arguments: JsonObject) -> str:
        """Name the tool: the read touches no one repository."""
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give the names, those changed last first."""
        del confirmed
        if name != self._name:
            return _unknown(name)
        if arguments:
            return ToolResult(f"{name} takes no arguments.", True, "none")
        found = await self._host.repos()
        if isinstance(found, Failure):
            return found
        return ToolResult(_told([repo.name for repo in found]), False, "none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: nothing here makes a change."""
        del arguments
        return _unknown(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: nothing here makes a change."""
        del arguments, plan, confirmed
        return _unknown(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Say it cannot tell: no probe is this provider's."""
        del probe
        return None


def _entry(name: str) -> ToolEntry:
    return ToolEntry(
        spec=ToolSpec(
            name,
            "List the repositories this connection reaches.",
            {"type": "object", "properties": {}, "additionalProperties": False},
        ),
        action_class="read",
        output_cap=20_000,
        # A repository someone shared with you has a name they chose.
        taints=True,
        outward=True,
        outside=True,
        seen_by_others=False,
    )


def _told(names: list[str]) -> str:
    if not names:
        return "It reaches no repository."
    if len(names) > _MOST_NAMES:
        shown = ", ".join(names[:_MOST_NAMES])
        return f"It reaches more than these {_MOST_NAMES}, changed last: {shown}"
    return f"It reaches these {len(names)} and no other: {', '.join(names)}"


def _unknown(name: str) -> Failure:
    message = f"{name} is not a change or a read of this list."
    return Failure("invalid_input", "none", message, "RepoListing")
