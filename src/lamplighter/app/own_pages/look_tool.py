"""The `look_at_lamplighter` tool: what one of Lamplighter's own pages shows now."""

from collections.abc import Callable, Mapping

from lamplighter.app.link.chat_acts import ChatActs
from lamplighter.app.own_pages import accounts, chats, deleted, needs_you, sent
from lamplighter.app.own_pages import settings_page as settings
from lamplighter.app.own_pages.page import Asking, Look, Looker, why_not
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from lamplighter.ports.owner_link import Refusal

LOOK_AT_LAMPLIGHTER = "look_at_lamplighter"
NOT_NOW = Failure(
    "unavailable",
    "none",
    "Lamplighter's own pages can't be read just now.",
    "own_pages",
)
_MOST_DAYS = 90
_OUTPUT_CAP = 30_000
_SENT = "sent_and_changed"
_LOOKERS: Mapping[str, Looker] = {
    "settings": settings.look,
    "needs_you": needs_you.look,
    "connections": accounts.look,
    "deleted": deleted.look,
    "chats": chats.look,
}
_SCHEMA: JsonObject = {
    "type": "object",
    "properties": {
        "page": {
            "type": "string",
            "enum": [
                "settings",
                "needs_you",
                "sent_and_changed",
                "connections",
                "deleted",
                "chats",
            ],
            "description": (
                "settings: every setting, such as the models, the limits on money and"
                " on how long work may run, the time zone jobs run in, notifications,"
                " keeping this Mac awake and what may be done without asking."
                " needs_you: what waits for the user, such as a question they speak"
                " of. sent_and_changed: what left this Mac. connections: the accounts"
                " and what may be done in each. deleted: what can still come back."
                " chats: this chat's name and folder."
            ),
        },
        "days": {
            "type": "integer",
            "minimum": 1,
            "maximum": _MOST_DAYS,
            "description": "For sent_and_changed: how many days back. 7 when left out.",
        },
    },
    "required": ["page"],
    "additionalProperties": False,
}
_SPEC = ToolSpec(
    LOOK_AT_LAMPLIGHTER,
    (
        "Read one of Lamplighter's own pages as it is now. Use it for any question"
        " about how Lamplighter is set up, what waits for the user, or what was done"
        " in their accounts, and before change_lamplighter. Never answer such a"
        " question from memory: it may have changed."
    ),
    _SCHEMA,
)


class LookTool:
    """Reads Lamplighter's own pages for a chat or a job. Satisfies ToolProvider.

    `acts` gives the pages' own reads, or None while they can't be reached yet.
    """

    def __init__(self, acts: Callable[[], ChatActs | None], knows_kept: bool) -> None:
        """Read through `acts`, and what is kept on this Mac if it may be known."""
        self._acts = acts
        self._knows_kept = knows_kept

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the tool's entry: a read, which may hold words from outside."""
        return (
            ToolEntry(
                _SPEC,
                "read",
                _OUTPUT_CAP,
                taints=True,
                outward=False,
                outside=True,
                seen_by_others=False,
                own_pages=True,
            ),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Give the page."""
        del name
        return str(arguments.get("page"))

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Give what the page shows, as text, with the rows you see under the step."""
        del name, confirmed
        acts = self._acts()
        if acts is None:
            return NOT_NOW
        chat = str(arguments.get("from_chat"))
        found = await _look(Asking(acts, chat, self._knows_kept), arguments)
        if isinstance(found, Failure):
            return found
        if isinstance(found, Refusal):
            return ToolResult(why_not(found), is_error=True, effect="none")
        return ToolResult(
            found.text,
            is_error=False,
            effect="none",
            clean=not found.outside,
            left_out=found.left_out,
            pages=found.links,
        )

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments
        return _is_a_read(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        """Refuse: the tool is a read, which is called."""
        del arguments, plan, confirmed
        return _is_a_read(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Give None: a read leaves nothing to check."""
        del probe
        return None


async def _look(asking: Asking, arguments: JsonObject) -> Look | Refusal | Failure:
    page = str(arguments.get("page"))
    if page == _SENT:
        days = arguments.get("days")
        return await sent.look(asking, days if isinstance(days, int) else sent.WEEK)
    return await _LOOKERS[page](asking)


def _is_a_read(name: str) -> ToolResult:
    return ToolResult(f"{name} changes nothing.", is_error=True, effect="none")
