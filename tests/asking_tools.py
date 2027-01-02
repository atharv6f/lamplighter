"""A made-up read and change whose server asks you to confirm each call first."""

from dataclasses import dataclass, field

from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ServerQuestion,
    ToolEffect,
    ToolEntry,
    ToolResult,
    ToolSpec,
    question_hash,
)
from tests.kill_kit import Killed

_OBJECT: JsonObject = {"type": "object", "properties": {"q": {"type": "string"}}}
LOOK = ToolSpec("look", "Look at a made-up mailbox.", _OBJECT)
PUT = ToolSpec("put", "Put a made-up note in it.", _OBJECT)
QUESTION = ServerQuestion(
    server="made_up_mail",
    text="Made-up mail asks: may Lamplighter read this?",
    yes="MADE_UP_ONCE",
    label="Allow once",
)


@dataclass
class AskingTools:
    """Two tools whose server asks before each call. A ToolProvider.

    A call runs only when it is given the hash of the question the server
    asks now, which a test may change. `given` notes the `confirmed` of
    every call, and `ran` the names of the calls that ran. With
    `dies_on_yes`, the process dies once as a confirmed call starts. With
    `others_see`, others see that the read was made.
    """

    question: ServerQuestion = QUESTION
    given: list[str | None] = field(default_factory=list[str | None])
    ran: list[str] = field(default_factory=list[str])
    dies_on_yes: bool = False
    others_see: bool = False

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return (
            ToolEntry(
                LOOK,
                "read",
                1_000,
                True,
                True,
                True,
                self.others_see,
                beside_others=True,
            ),
            ToolEntry(PUT, "reversible_write", 1_000, True, True, True, False),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        return f"{name}/{arguments.get('q')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return self._asked_or_ran(name, confirmed, "Looked.", "none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | ServerQuestion | Failure:
        return self._asked_or_ran(name, confirmed, "Put.", "done")

    async def check(self, probe: JsonObject) -> bool | None:
        return None

    def _asked_or_ran(
        self, name: str, confirmed: str | None, text: str, effect: ToolEffect
    ) -> ToolResult | ServerQuestion:
        self.given.append(confirmed)
        if confirmed != question_hash(self.question):
            return self.question
        if self.dies_on_yes:
            self.dies_on_yes = False
            raise Killed
        self.ran.append(name)
        return ToolResult(text, is_error=False, effect=effect)
