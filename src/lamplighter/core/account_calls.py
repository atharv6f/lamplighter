"""The one tool through which a model calls the tools of the accounts it opened. Pure.

A request lists the same tools for the whole chat, whichever accounts are
open. A provider and a local server keep what they read of a request that
starts as the last one did, and the tools come first, so a tool added in the
middle of a chat would make them read all of it again.

So the answer to opening an account describes its tools, and the model calls
them through this one. The log holds each call under the account tool's own
name, so the policy, the questions put to you and the steps you see are of
the tool that runs. Only what a model is sent, and what it sends back, is in
this form.
"""

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.core.account_picks import SavedPick
from lamplighter.core.accounts import (
    Account,
    full_name,
    is_connector_name,
    server_of,
    tool_of,
)
from lamplighter.ports import (
    JsonObject,
    Message,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

USE_ACCOUNT_TOOL = "use_account_tool"
_TAKES = frozenset({"tool", "arguments", "account"})
USE_ENTRY = ToolEntry(
    spec=ToolSpec(
        USE_ACCOUNT_TOOL,
        "Call a tool of an account you have opened. The answer to opening it lists"
        " its tools, each with its arguments.",
        {
            "type": "object",
            "properties": {
                "tool": {
                    "type": "string",
                    "description": "The tool's name, such as github__get_me.",
                },
                "arguments": {
                    "type": "object",
                    "description": "The tool's own arguments.",
                },
            },
            "required": ["tool", "arguments"],
            "additionalProperties": False,
        },
    ),
    # A call of it that names an account's tool is taken as a call of that
    # tool. What is left names none, so it only ever gets `not_an_account_s`.
    action_class="read",
    output_cap=1_000,
    taints=False,
    outward=False,
    outside=False,
    seen_by_others=False,
)


def use_entry(accounts: Sequence[Account]) -> ToolEntry:
    """Give the entry of the one tool, for these accounts.

    It takes an account only when some app has two or more. With one of each it
    is the same as when no app could have two.
    """
    if not apps_with_more(accounts):
        return USE_ENTRY
    schema = USE_ENTRY.spec.arguments_schema
    properties = {
        **cast(JsonObject, schema["properties"]),
        "account": {
            "type": "string",
            "description": "Only if the user named one in their newest message."
            " Otherwise leave it out.",
        },
    }
    spec = replace(
        USE_ENTRY.spec, arguments_schema={**schema, "properties": properties}
    )
    return replace(USE_ENTRY, spec=spec)


def apps_with_more(accounts: Sequence[Account]) -> frozenset[str]:
    """Give the apps that two or more of the accounts are of."""
    count = Counter(each.service for each in accounts)
    return frozenset(app for app, how_many in count.items() if how_many > 1)


@dataclass(frozen=True, slots=True)
class ThroughOne:
    """What a call through the one tool asks for: a tool, its arguments, an account.

    `app` is what stands before the `__` of the name the model wrote, which may
    be an account's id as well as an app's name.
    """

    app: str
    tool: str
    arguments: JsonObject
    account: str | None


def through_one(call: ToolCallPart) -> ThroughOne | None:
    """Read a call through the one tool, or None when it names no account's tool.

    A call that does not fit the one tool's arguments gives None too, and is
    answered with what is wrong with it.
    """
    given = call.arguments
    if call.name != USE_ACCOUNT_TOOL or given is None:
        return None
    # Models leave the arguments out for a tool that takes none.
    name, arguments = given.get("tool"), given.get("arguments", {})
    account = given.get("account")
    if not isinstance(name, str) or not is_connector_name(name):
        return None
    if not isinstance(arguments, dict) or given.keys() - _TAKES:
        return None
    if not isinstance(account, str | None):
        return None
    return ThroughOne(server_of(name), tool_of(name), arguments, account)


def as_model_called(
    message: Message, listed: Sequence[ToolSpec], picks: Mapping[str, SavedPick]
) -> Message:
    """Give a saved reply's message as its model wrote it, for a request.

    `listed` are the tools of that request, and `picks` the reply's own, by the
    call's id. A call of an account's tool that is listed was made by the
    tool's own name, and stays so. A call of an app with more than one account
    says which it was made in, whether the model said so or the pick did.
    """
    if not any(tool.name == USE_ACCOUNT_TOOL for tool in listed):
        return message
    direct = {tool.name for tool in listed}
    parts = tuple(
        _through_one(part, picks.get(part.id))
        if isinstance(part, ToolCallPart)
        and is_connector_name(part.name)
        and part.name not in direct
        else part
        for part in message.parts
    )
    return replace(message, parts=parts)


def described_tools(tools: Sequence[ToolSpec]) -> str:
    """Give the text that describes an account's tools in the answer to opening it."""
    each = (
        f"{tool.name}: {tool.description}\nArguments: "
        + json.dumps(tool.arguments_schema, ensure_ascii=False, separators=(",", ":"))
        for tool in tools
    )
    return "\n".join((f"Call them with {USE_ACCOUNT_TOOL}:", *each))


def not_an_account_s(arguments: JsonObject) -> ToolResult:
    """Give the answer to a call through the one tool that names no account's tool."""
    return ToolResult(
        f"{arguments['tool']} is not an account's tool. The answer to opening an"
        " account lists its tools by their full names. Call any other tool by itself.",
        is_error=True,
        effect="none",
        refused=True,
    )


def _through_one(call: ToolCallPart, pick: SavedPick | None) -> ToolCallPart:
    if call.arguments is None:
        return call
    # A call from before there were picks was of the one account there was.
    tool = call.name if pick is None else full_name(pick.service, tool_of(call.name))
    whose: JsonObject = (
        {"account": pick.name} if pick is not None and pick.several else {}
    )
    # In the order the tool's own schema has them.
    asked: JsonObject = {"tool": tool, "arguments": call.arguments, **whose}
    return replace(call, name=USE_ACCOUNT_TOOL, arguments=asked)
