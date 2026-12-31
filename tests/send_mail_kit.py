"""A made-up mail account beside the made-up chat app, and a job that writes to Mira."""

import dataclasses

from lamplighter.core.connector_grant import GrantedSet
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    SendLine,
    SendRule,
    ToolEntry,
    ToolResult,
)
from tests.send_kit import CLUB_JOB, NOTES, READ, SEND, WAITING, ClubTools

EMAIL = "mail__send_email"
MIRA = "mira@example.com"
WITH_MAIL = dataclasses.replace(
    WAITING,
    connector_sets=(*WAITING.connector_sets, GrantedSet("mail.all", "Mail.", (EMAIL,))),
    preloaded_sets=(*WAITING.preloaded_sets, "mail.all"),
)
MAIL_JOB = dataclasses.replace(
    CLUB_JOB,
    connector_tools=(EMAIL, NOTES, READ),
    sends=(SendLine(EMAIL, MIRA, MIRA, 1),),
)


class MailTools(ClubTools):
    """The same made-up tools, and one that sends an email to a list of people."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        found = super().list_tools()
        people: JsonObject = {"type": "array", "items": {"type": "string"}}
        text: JsonObject = {"type": "string"}
        schema: JsonObject = {
            "type": "object",
            "properties": {
                "to": people,
                "cc": people,
                "subject": text,
                "body": text,
                "replyToMessageId": text,
            },
            "required": ["to", "subject", "body"],
            "additionalProperties": False,
        }
        send = next(each for each in found if each.spec.name == SEND)
        spec = dataclasses.replace(send.spec, name=EMAIL, arguments_schema=schema)
        rule = SendRule("to", ("subject", "body"), None)
        return (*found, dataclasses.replace(send, spec=spec, sends=rule))

    def target(self, name: str, arguments: JsonObject) -> str:
        return super().target(SEND if name == EMAIL else name, _shown(name, arguments))

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        return await super().plan(name, _shown(name, arguments))

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        return await super().apply(name, _shown(name, arguments), plan, confirmed)


def _shown(name: str, arguments: JsonObject) -> JsonObject:
    # An email is kept as the post it stands for. A post is one already.
    if name != EMAIL:
        return arguments
    people = arguments["to"]
    assert isinstance(people, list)
    text = f"{arguments['subject']}\n{arguments['body']}"
    return {"to": ", ".join(map(str, people)), "text": text}
