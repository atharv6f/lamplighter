"""Other tools, and `web_fetch` beside them, for made-up pages that never change."""

from collections.abc import Callable, Mapping

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
)

FETCH = ToolEntry(
    ToolSpec(
        name="web_fetch",
        description="Fetch a made-up page.",
        arguments_schema={
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    ),
    action_class="read",
    output_cap=4_000,
    taints=True,
    outward=True,
    outside=True,
    seen_by_others=True,
)


class FetchedPages:
    """The tools of `inner`, and `web_fetch` for the pages of `pages`. A ToolProvider.

    A fetch gives the page's text after its address, as the built-in
    `web_fetch` does, and an address it does not hold gives an error. Each
    address is given to `fetching` before it is fetched.
    """

    def __init__(
        self,
        inner: ToolProvider,
        pages: Mapping[str, str],
        fetching: Callable[[str], None],
    ) -> None:
        self._inner, self._pages, self._fetching = inner, dict(pages), fetching

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return (*self._inner.list_tools(), FETCH)

    def target(self, name: str, arguments: JsonObject) -> str:
        if name == FETCH.spec.name:
            return str(arguments.get("url"))
        return self._inner.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        if name != FETCH.spec.name:
            return await self._inner.call(name, arguments, confirmed)
        url = str(arguments.get("url"))
        self._fetching(url)
        page = self._pages.get(url)
        if page is None:
            return ToolResult(f"No page at {url}.", is_error=True, effect="none")
        return ToolResult(f"URL: {url}\n\n{page}", is_error=False, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await self._inner.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return await self._inner.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        return await self._inner.check(probe)
