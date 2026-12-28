"""A tool's fields reach every model in the order the code or the app gives them.

llama.cpp lets a model write an object's optional fields only in the order its
tool was sent with, so fields sorted by name made right calls impossible.
"""

import dataclasses
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.anthropic.request import render_request as anthropic
from lamplighter.adapters.ollama.parts import render_request as ollama
from lamplighter.adapters.openai_chat.chat_provider import GOOGLE
from lamplighter.adapters.openai_chat.hosted_parts import render_hosted
from lamplighter.adapters.openai_chat.parts import render_request as openai_chat
from lamplighter.adapters.responses import CHATGPT, OPENAI
from lamplighter.adapters.responses.parts import render_request as responses
from lamplighter.app.connector_approval import copy_path, read_connector
from lamplighter.app.connector_file import mapping_path
from lamplighter.app.connector_save import save_approval
from lamplighter.core.account_calls import described_tools
from lamplighter.core.artifact_tools import artifact_entries
from lamplighter.core.context_build import shown_under
from lamplighter.core.prompt_front import Front
from lamplighter.core.sent_request import read_shown_under
from lamplighter.ports import (
    ConnectorServer,
    JsonObject,
    Message,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolSpec,
)
from tests.model_samples import REQUEST
from tests.run_history import CONTEXT
from tests.test_config_id import ENTRY
from tests.test_config_id import made as config_id_of
from tests.test_connector_file import HTTP_FILE, limits

# No two neighbours of these are in the order of their names.
FIELDS = ("version", "do", "part", "after", "old", "new", "text")
CHANGE = ToolSpec(
    name="change",
    description="Change a made-up thing.",
    arguments_schema={
        "type": "object",
        "properties": {
            "version": {"type": "integer"},
            "changes": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {name: {"type": "string"} for name in FIELDS},
                    "required": ["do"],
                },
            },
        },
    },
)
CALL = ToolCallPart(
    id="call_1",
    name="change",
    arguments={
        "version": 1,
        "changes": [{"do": "replace", "part": "p-1", "old": "tea", "new": "milk"}],
    },
)
ASKED = ModelRequest(
    system=("Be brief.",),
    messages=(
        Message("user", (TextPart("Change it."),)),
        Message("assistant", (CALL,)),
    ),
    tools=(CHANGE,),
    max_output=64,
    cache_hints=(),
    deadline_ms=1_000,
    retries=0,
)

type Render = Callable[[ModelRequest], bytes]
RENDERS: dict[str, Render] = {
    "openai_chat": lambda asked: openai_chat("made-up", asked, {}),
    "a hosted chat provider": lambda asked: render_hosted(GOOGLE, "made-up", asked, {}),
    "ollama": lambda asked: ollama("made-up", 4_096, asked, {}),
    "responses": lambda asked: responses(OPENAI, "made-up", asked, {}),
    "responses in a group": lambda asked: responses(CHATGPT, "made-up", asked, {}),
    "anthropic": lambda asked: anthropic("made-up", asked, {}),
}
every_adapter = pytest.mark.parametrize("render", RENDERS.values(), ids=RENDERS)


def found(value: object, name: str) -> list[Any]:
    """Give every value a field of this name has, anywhere in a body."""
    if isinstance(value, str) and value.startswith("{"):
        # The arguments of an earlier call are JSON inside a text.
        return found(json.loads(value), name)
    if isinstance(value, list):
        items = cast("list[object]", value)
        return [each for item in items for each in found(item, name)]
    if not isinstance(value, dict):
        return []
    fields = cast("dict[str, object]", value)
    here: list[Any] = [fields[name]] if name in fields else []
    return here + [each for item in fields.values() for each in found(item, name)]


@every_adapter
def test_a_tool_s_fields_are_sent_in_their_order(render: Render) -> None:
    outer, inner = found(json.loads(render(ASKED)), "properties")
    assert list(outer) == ["version", "changes"]
    assert list(inner) == list(FIELDS)


@every_adapter
def test_an_earlier_call_is_sent_as_the_model_wrote_it(render: Render) -> None:
    sent = found(json.loads(render(ASKED)), "changes")
    # The other "changes" is the field's own schema.
    ((written,),) = [cast("list[object]", s) for s in sent if isinstance(s, list)]
    assert list(cast("dict[str, object]", written)) == ["do", "part", "old", "new"]


@every_adapter
@pytest.mark.parametrize("asked", [ASKED, REQUEST], ids=["change", "sample"])
def test_the_same_request_gives_the_same_bytes(
    render: Render, asked: ModelRequest
) -> None:
    # Built apart, as after a restart, and not the same object twice.
    again = dataclasses.replace(
        asked,
        tools=tuple(
            dataclasses.replace(
                tool, arguments_schema=json.loads(json.dumps(tool.arguments_schema))
            )
            for tool in asked.tools
        ),
    )
    assert render(asked) == render(again)


def test_the_words_of_a_change_can_follow_the_part_they_are_in() -> None:
    (change,) = [
        each.spec for each in artifact_entries(["slides"]) if "change" in each.spec.name
    ]
    body = json.loads(
        openai_chat("made-up", dataclasses.replace(ASKED, tools=(change,)), {})
    )
    fields = next(each for each in found(body, "properties") if "old" in each)
    order = list(fields)
    assert order.index("part") < order.index("old") < order.index("new")


def test_an_app_s_tool_keeps_its_order_from_your_yes_to_the_model(
    tmp_path: Path,
) -> None:
    fields = {name: {"type": "string"} for name in ("title", "folder", "body", "at")}
    tools: dict[str, JsonObject] = {
        "list_notes": {
            "name": "list_notes",
            "inputSchema": {"type": "object", "properties": {**fields}},
        },
        "create_note": {
            "name": "create_note",
            "inputSchema": {
                "type": "object",
                "properties": {**fields, "share_with": {"type": "string"}},
            },
        },
        "delete_note": {
            "name": "delete_note",
            "inputSchema": {"type": "object", "properties": {"id": {}}},
        },
    }
    own, store, text = tmp_path / "own", tmp_path / "store", HTTP_FILE.encode()
    path = mapping_path(str(own), "notes")
    path.parent.mkdir(parents=True)
    path.write_bytes(text)
    at = "2026-11-26T07:35:12.345Z"
    said = save_approval(
        str(store), "notes", text, "2026-06-18", tools, at, frozenset()
    )
    assert said is None
    assert copy_path(str(store), "notes").is_file()
    server = read_connector(str(own), str(store), "notes", limits(tmp_path))
    assert isinstance(server, ConnectorServer), server
    schemas = {row.server_tool: row.arguments_schema for row in server.rows}
    listed: Any = schemas["list_notes"]["properties"]
    created: Any = schemas["create_note"]["properties"]
    assert list(listed) == ["title", "folder", "body", "at"]
    # The file fixes the folder and drops the last, and the rest stay in place.
    assert list(created) == ["title", "body", "at"]
    told = described_tools([ToolSpec("notes__list", "List.", schemas["list_notes"])])
    assert told.index('"title"') < told.index('"folder"') < told.index('"at"')


def test_what_a_request_was_shown_under_reads_back_in_its_order() -> None:
    named = shown_under(Front((CHANGE,), ("Be brief.",)), CONTEXT, 1_000)
    assert named.handle.sha256 == hashlib.sha256(named.text.encode()).hexdigest()
    shown = read_shown_under(named.text.encode())
    assert shown is not None
    properties: Any = shown.front.tools[0].arguments_schema["properties"]
    assert list(properties["changes"]["items"]["properties"]) == list(FIELDS)


def test_another_order_of_a_tool_s_fields_is_another_config() -> None:
    def with_order(*names: str) -> str:
        schema: JsonObject = {"type": "object", "properties": {n: {} for n in names}}
        spec = dataclasses.replace(ENTRY.spec, arguments_schema=schema)
        return config_id_of(tools=(dataclasses.replace(ENTRY, spec=spec),))

    assert with_order("b", "a") == with_order("b", "a")
    assert with_order("b", "a") != with_order("a", "b")
