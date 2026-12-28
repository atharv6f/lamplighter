"""A made-up account whose one tool says what was trained, and the call that uses it."""

import json
from dataclasses import dataclass, field

from lamplighter.core.accounts import Account
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.ports import (
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    ServerQuestion,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from tests.page_kit import SHEET_ID

FIND = "gym__list_sessions"
BOOK = "gym__book_session"
GYM = Account("gym", "gym", "Gym", "Work")
GYM_SET = GrantedSet("gym", "Sessions.", (BOOK, FIND), GYM)
ASKED: JsonObject = {"week": 3}
COLUMNS: tuple[JsonObject, ...] = (
    {"column": "Day", "found_at": "start.dateTime"},
    {"column": "Exercise", "found_at": "what"},
    {"column": "Weight", "found_at": "kilos"},
)


def session(day: str, what: str | None, kilos: JsonValue = None) -> JsonObject:
    """Give one session as the account tells it."""
    return {
        "start": {"dateTime": f"{day}T18:00:00+00:00"},
        "what": what,
        "kilos": kilos,
    }


def answer(*sessions: JsonObject) -> str:
    """Give the account's answer."""
    return json.dumps({"total": len(sessions), "sessions": list(sessions)})


@dataclass
class MadeUpGym:
    """An account with a tool that finds sessions. Satisfies ToolProvider."""

    says: str | Failure | ServerQuestion = field(default_factory=answer)
    is_error: bool = False
    cap: int = 30_000
    asked: list[tuple[str, JsonObject]] = field(
        default_factory=list[tuple[str, JsonObject]]
    )

    def list_tools(self) -> tuple[ToolEntry, ...]:
        """Give the read, and a tool that books."""
        spec = ToolSpec(FIND, "List sessions.", {"type": "object"})
        book = ToolSpec(BOOK, "Book a session.", {"type": "object"})
        return (
            ToolEntry(book, "irreversible", self.cap, True, True, True, True),
            ToolEntry(spec, "read", self.cap, True, False, True, False),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        """Name the account."""
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Give what the account says."""
        del confirmed
        self.asked.append((name, arguments))
        if not isinstance(self.says, str):
            return self.says
        return ToolResult(self.says, is_error=self.is_error, effect="none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        """Say that it is done, with nothing to change."""
        return ToolResult(self.says_text(), is_error=False, effect="none")

    def says_text(self) -> str:
        """Give the text of its answer."""
        return self.says if isinstance(self.says, str) else ""

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        """Never asked for."""
        raise AssertionError(name)

    async def check(self, probe: JsonObject) -> bool | None:
        """Never asked for."""
        raise AssertionError(probe)


def looks(arguments: JsonObject = ASKED, tool: str = FIND) -> ToolCallPart:
    """Give the call that asks the account."""
    return ToolCallPart("c1", tool, arguments)


def fills(*columns: JsonObject, **more: JsonValue) -> ToolCallPart:
    """Give the call that fills the training log with what the account said."""
    arguments: JsonObject = {
        "id": SHEET_ID,
        "tool": FIND,
        "rows_at": "sessions",
        "columns": list(columns or COLUMNS),
        **more,
    }
    return ToolCallPart("c2", "fill_sheet", arguments)
