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
from collections.abc import Sequence
from dataclasses import replace

from lamplighter.core.connector_grant import is_connector_name
from lamplighter.core.reply import Reply
from lamplighter.ports import (
    JsonObject,
    Message,
    ToolCallPart,
    ToolEntry,
    ToolResult,
    ToolSpec,
)

USE_ACCOUNT_TOOL = "use_account_tool"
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


def with_own_names(reply: Reply, listed: Sequence[ToolSpec]) -> Reply:
    """Give a reply with each call made through the one tool as the call it asks for.

    `listed` are the tools of the request it answers. A call that names no
    account's tool, or that does not fit the one tool's arguments, stays as
    it is, and is answered with what is wrong with it.
    """
    if not _calls_through_one(listed):
        return reply
    parts = tuple(
        _own_call(part) if isinstance(part, ToolCallPart) else part
        for part in reply.message.parts
    )
    return replace(reply, message=replace(reply.message, parts=parts))


def as_model_called(message: Message, listed: Sequence[ToolSpec]) -> Message:
    """Give a saved reply's message as its model wrote it, for a request.

    `listed` are the tools of that request. A call of an account's tool that
    they hold was made by the tool's own name, and stays so.
    """
    if not _calls_through_one(listed):
        return message
    direct = {tool.name for tool in listed}
    parts = tuple(
        _through_one(part)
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
        True,
        "none",
    )


def _calls_through_one(listed: Sequence[ToolSpec]) -> bool:
    return any(tool.name == USE_ACCOUNT_TOOL for tool in listed)


def _own_call(call: ToolCallPart) -> ToolCallPart:
    given = call.arguments
    if call.name != USE_ACCOUNT_TOOL or given is None:
        return call
    # Models leave the arguments out for a tool that takes none.
    name, arguments = given.get("tool"), given.get("arguments", {})
    if not isinstance(name, str) or not is_connector_name(name):
        return call
    if not isinstance(arguments, dict) or given.keys() - {"tool", "arguments"}:
        return call
    return replace(call, name=name, arguments=arguments)


def _through_one(call: ToolCallPart) -> ToolCallPart:
    if call.arguments is None:
        return call
    asked: JsonObject = {"tool": call.name, "arguments": call.arguments}
    return replace(call, name=USE_ACCOUNT_TOOL, arguments=asked)
