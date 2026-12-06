"""A tool provider whose results show each hidden character, for a review's run."""

from dataclasses import replace

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
    visible_within,
)

# The most a built-in tool reads in, as a fetch's cap. Each hidden
# character grows to several, so a shown text is cut to this, or to the
# text's own size when that is larger: never larger than a text a tool
# could give, which is a choice on the safe side, as the least blob
# could hold a shown text three times as large.
_MOST_SHOWN_BYTES = 8_388_608
CUT_NOTE = "\n[Cut here: the text grew as its hidden characters were shown.]"


class VisibleResults:
    """The tools of a provider, each text they give with its hidden characters shown.

    Satisfies ToolProvider. A review reads someone else's change, and a
    character no one can see, as a zero-width space or a mark that turns
    the text around, is a way to hide words from you and not from the
    model. So every result text and failure message is passed through
    `visible_text` before the model or you read it. A shown text never
    grows past the larger of its own size and 8,388,608 UTF-8 bytes: past
    that it is cut, with a note.
    """

    def __init__(self, provider: ToolProvider) -> None:
        """Show the hidden characters of what `provider` gives."""
        self._provider = provider

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries."""
        return self._provider.list_tools()

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the target as the provider gives it."""
        return self._provider.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Run the read on the provider, and show what it gave."""
        return _shown(await self._provider.call(name, arguments, confirmed))

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the change on the provider, and show a result it gave instead."""
        planned = await self._provider.plan(name, arguments)
        return planned if isinstance(planned, Plan) else _shown(planned)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the change on the provider, and show what it gave."""
        return _shown(await self._provider.apply(name, arguments, plan, confirmed))

    async def check(self, probe: JsonObject) -> bool | None:
        """Give the provider's answer to the probe."""
        return await self._provider.check(probe)


def _shown[T: ToolResult | ServerQuestion | Failure](given: T) -> T:
    if isinstance(given, ServerQuestion):
        # Its words are escaped where they are put to you, and your yes is
        # bound to them as the server sent them.
        return given
    if isinstance(given, ToolResult):
        return replace(given, text=shown_text(given.text))
    return replace(given, message=shown_text(given.message))


def shown_text(text: str) -> str:
    """Give `text` with its hidden characters shown, cut when it grew too large."""
    most = max(_MOST_SHOWN_BYTES, len(text.encode("utf-8")))
    return visible_within(text, most, CUT_NOTE)
