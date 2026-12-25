"""A loop whose tools are a made-up mail account that may ask for a new sign-in."""

from dataclasses import dataclass, field, replace

from lamplighter.adapters import ScriptedReply
from lamplighter.core.connector_grant import GrantedSet
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import SPEC
from tests.waiting_clock import JumpingClock

_OBJECT: JsonObject = {"type": "object", "properties": {"q": {"type": "string"}}}
READ = "mail__list"
SEND = "mail__send"
# A run that starts with the account open, so its tools are listed at once.
MAIL_SPEC: RunSpec = replace(
    SPEC,
    connector_sets=(GrantedSet("mail.all", "Mail", (READ, SEND)),),
    preloaded_sets=("mail.all",),
)
NOTES_READ = "notes__list"
# The same with a second account open beside it.
BOTH_SPEC: RunSpec = replace(
    MAIL_SPEC,
    connector_sets=(
        *MAIL_SPEC.connector_sets,
        GrantedSet("notes.all", "Notes", (NOTES_READ,)),
    ),
    preloaded_sets=("mail.all", "notes.all"),
)
SIGN_IN_AGAIN = Failure(
    "needs_user", "none", "mail needs you to sign in again.", "ToolProvider/test"
)


def listing(call_id: str = "c1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name=READ, arguments={"q": "today"})


def notes_listing(call_id: str = "c2") -> ToolCallPart:
    return ToolCallPart(id=call_id, name=NOTES_READ, arguments={"q": "today"})


def sending(call_id: str = "c1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name=SEND, arguments={"q": "Hello."})


@dataclass
class Mail:
    """The account's two tools: a read, and a send that others see. A ToolProvider.

    Each call fails with `refused` until it is None, and then does its work.
    Each plan of a send uses up one of `no_plans`, and fails with it.
    """

    refused: Failure | None = SIGN_IN_AGAIN
    asked: list[str] = field(default_factory=list[str])
    sent: list[str] = field(default_factory=list[str])
    no_plans: list[Failure] = field(default_factory=list[Failure])

    def list_tools(self) -> tuple[ToolEntry, ...]:
        read = ToolEntry(
            ToolSpec(READ, "List made-up mail.", _OBJECT),
            action_class="read",
            output_cap=8_000,
            taints=True,
            outward=True,
            outside=True,
            seen_by_others=False,
            beside_others=True,
        )
        send = replace(
            read,
            spec=ToolSpec(SEND, "Send a made-up mail.", _OBJECT),
            action_class="external_message",
            seen_by_others=True,
            beside_others=False,
        )
        return read, send

    def target(self, name: str, arguments: JsonObject) -> str:
        return f"{name}/{arguments.get('q')}"

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        del arguments, confirmed
        self.asked.append(name)
        if self.refused is not None:
            return self.refused
        return ToolResult("One made-up mail.", is_error=False, effect="none")

    async def plan(self, name: str, arguments: JsonObject) -> Plan | Failure:
        if self.no_plans:
            return self.no_plans.pop(0)
        return Plan(self.target(name, arguments), probe=None, undo=None)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        del plan, confirmed
        self.asked.append(name)
        if self.refused is not None:
            return self.refused
        self.sent.append(str(arguments.get("q")))
        return ToolResult("Sent.", is_error=False, effect="done")

    async def check(self, probe: JsonObject) -> None:
        del probe


class MailAndNotes(Mail):
    """The mail account's tools beside a read of a second account."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        read, send = super().list_tools()
        return read, send, replace(read, spec=replace(read.spec, name=NOTES_READ))


def mail_loop(mail: Mail, *replies: ScriptedReply) -> Loop:
    """A loop on the account that plays the replies in order, then says it is done."""
    model = ModelByRequest(in_order(*replies, DONE, DONE, DONE))
    return in_memory(model, JumpingClock(), mail)
