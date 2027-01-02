"""Answers the two tools a run asks you with and hands things to you with."""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.asking import (
    ASK_YOU,
    ASKING_TOOLS,
    HAND_OVER,
    asked_of,
    handed_of,
    with_asking,
)
from lamplighter.core.asking_checks import (
    PRIVATE_SEARCH,
    SEARCH_FIRST,
    STILL_THEIRS,
    Heard,
    asks_for_a_page,
    why_not_asked,
    why_not_handed,
)
from lamplighter.core.given_addresses import SEARCH_THE_WEB
from lamplighter.core.questions_in_a_row import MOST_IN_A_ROW
from lamplighter.core.refusal_rule import REFUSALS_IN_A_ROW
from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEntry,
    ToolProvider,
    ToolResult,
)

ASKED_NOTED = "Asked. Your turn ends here, and their answer is their next message."
HANDED_NOTED = (
    "The user has it, with a button that opens it. It isn't done: only they can"
    " finish it. Say so in your closing words."
)
NOT_ASKED = "Not asked."
ENOUGH_ASKED = "You asked three already. Go on with your best guess."
_NOT_HANDED = "Not handed over."
# One fewer than the refusals in a row after which a model is told to stop, so a
# question you are needed for always reaches you: refusal_rule.py.
MOST_TURNED_BACK = REFUSALS_IN_A_ROW - 1
# What a policy reads as the thing the call touches.
_TARGET = "you"


@dataclass(frozen=True, slots=True)
class AskingRead:
    """What the two tools are answered from, read as the call is made.

    `may_be_opened` are the texts an address may come from. `private_search`
    says the search words hold a detail that may not leave this Mac. `number` is the
    place a question would have among those asked in a row.
    """

    calls: tuple[CallRecord, ...]
    heard: Heard
    may_be_opened: tuple[str, ...]
    private_search: bool
    number: int = 1


class WithAsking:
    """A provider's tools, with the two answered here. A ToolProvider.

    A question is turned back once in a run at most for the same thing, and
    `MOST_TURNED_BACK` times in all. Then it is put to you. One that comes after
    too many in a row is turned back each time, and so is an address that nobody
    gave: a wrong page is worse than none.
    """

    def __init__(self, tools: ToolProvider, read: AskingRead) -> None:
        """Answer the two from `read`, and leave every other call to `tools`."""
        self._tools = tools
        self._read = read

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the provider's entries and the two tools', by name."""
        return with_asking(self._tools.list_tools())

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give you as what the two touch, or the provider's target."""
        return _TARGET if name in ASKING_TOOLS else self._tools.target(name, arguments)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Take the question or what is handed over, or run the provider's read."""
        if name not in ASKING_TOOLS:
            return await self._tools.call(name, arguments, confirmed)
        if name == ASK_YOU:
            return self._ask(arguments)
        return self._hand_over(arguments)

    def _ask(self, arguments: JsonObject) -> ToolResult:
        if self._read.number > MOST_IN_A_ROW:
            return _refused(f"{NOT_ASKED} {ENOUGH_ASKED}")
        calls = self._read.calls
        if _turned_back(calls) >= MOST_TURNED_BACK:
            return _said(ASKED_NOTED)
        asked = asked_of(arguments)
        faults = why_not_asked(asked, self._read.heard)
        if asks_for_a_page(asked) and self._has_not_searched():
            faults = (SEARCH_FIRST, *faults)
        for wrong in faults:
            # Once handed over, that is done, and a question is about the rest.
            done = wrong == STILL_THEIRS and _was_handed_over(calls)
            if not done and not _was_told(calls, wrong):
                return _refused(f"{NOT_ASKED} {wrong}")
        return _said(ASKED_NOTED)

    def _has_not_searched(self) -> bool:
        can = any(entry.spec.name == SEARCH_THE_WEB for entry in self.list_tools())
        return can and all(call.key[0] != SEARCH_THE_WEB for call in self._read.calls)

    def _hand_over(self, arguments: JsonObject) -> ToolResult:
        wrong = why_not_handed(handed_of(arguments), self._read.may_be_opened)
        if wrong is None and self._read.private_search:
            wrong = PRIVATE_SEARCH
        if wrong is None:
            return _said(HANDED_NOTED)
        return _refused(f"{_NOT_HANDED} {wrong}")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Plan the provider's change."""
        return await self._tools.plan(name, arguments)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Apply the provider's change."""
        return await self._tools.apply(name, arguments, plan, confirmed)

    async def check(self, probe: JsonObject) -> bool | None:
        """Check the provider's probe."""
        return await self._tools.check(probe)


def _turned_back(calls: Sequence[CallRecord]) -> int:
    return sum(call.key[0] == ASK_YOU and call.refused for call in calls)


def _was_handed_over(calls: Sequence[CallRecord]) -> bool:
    return any(
        call.key[0] == HAND_OVER and call.result == HANDED_NOTED for call in calls
    )


def _was_told(calls: Sequence[CallRecord], wrong: str) -> bool:
    told = f"{NOT_ASKED} {wrong}"
    return any(call.key[0] == ASK_YOU and call.result == told for call in calls)


def _said(text: str) -> ToolResult:
    return ToolResult(text=text, is_error=False, effect="none")


def _refused(text: str) -> ToolResult:
    return ToolResult(text=text, is_error=True, effect="none", refused=True)
