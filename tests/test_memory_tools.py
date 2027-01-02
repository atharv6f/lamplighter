"""What the model is told of the memory tools, and how they join the provider's."""

import dataclasses

import pytest

from lamplighter.adapters import ScriptedTool, ScriptedTools
from lamplighter.core import MemorySettings, memory_specs, run_tools, with_memory
from lamplighter.core.memory_tools import memory_entries
from lamplighter.ports import (
    MEMORY_TYPES,
    MOST_QUOTE_CHARS,
    MOST_TEXT_CHARS,
    JsonObject,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import NOTE_SPEC, TICK_SPEC

MEMORY = MemorySettings(
    enabled=True, max_index_tokens=2_000, recall_max=10, max_per_run=10
)
OFF = dataclasses.replace(MEMORY, enabled=False)


async def _nothing(arguments: JsonObject) -> ToolResult:
    del arguments
    return ToolResult(text="", is_error=False, effect="none")


def provider(*specs: ToolSpec) -> ScriptedTools:
    return ScriptedTools([ScriptedTool(spec, _nothing) for spec in specs])


def properties(spec: ToolSpec) -> JsonObject:
    found = spec.arguments_schema["properties"]
    assert isinstance(found, dict)
    return found


def test_the_three_specs_bound_every_argument() -> None:
    remember, recall, forget = memory_specs(MEMORY)
    assert (remember.name, recall.name, forget.name) == ("remember", "recall", "forget")
    fields = properties(remember)
    assert isinstance(fields["text"], dict)
    assert fields["text"]["maxLength"] == MOST_TEXT_CHARS
    # A model on this Mac is told the length only in words.
    assert str(fields["text"]["description"]).endswith(
        f"At most {MOST_TEXT_CHARS} characters."
    )
    assert isinstance(fields["quote"], dict)
    assert fields["quote"]["maxLength"] == MOST_QUOTE_CHARS
    assert isinstance(fields["type"], dict)
    assert fields["type"]["enum"] == list(MEMORY_TYPES)
    assert remember.arguments_schema["required"] == ["text", "type"]
    assert recall.arguments_schema["required"] == ["query"]
    assert forget.arguments_schema["required"] == ["id", "reason"]
    for spec in (remember, recall, forget):
        assert spec.arguments_schema["additionalProperties"] is False


def test_recall_offers_up_to_the_settings_most() -> None:
    _, recall, _ = memory_specs(dataclasses.replace(MEMORY, recall_max=3))
    k = properties(recall)["k"]
    assert isinstance(k, dict)
    assert (k["minimum"], k["maximum"]) == (1, 3)
    assert k["description"] == "How many to give. 3 when left out."
    _, recall, _ = memory_specs(MEMORY)
    k = properties(recall)["k"]
    assert isinstance(k, dict)
    assert k["description"] == "How many to give. 5 when left out."


def test_each_memory_tool_is_a_read_that_sets_no_flag() -> None:
    for entry in memory_entries(MEMORY):
        assert entry.action_class == "read"
        assert (entry.taints, entry.outward, entry.outside) == (False, False, False)


def test_memory_on_joins_the_provider_tools_sorted_by_name() -> None:
    entries = provider(TICK_SPEC, NOTE_SPEC).list_tools()
    joined = with_memory(entries, MEMORY)
    assert [entry.spec.name for entry in joined] == [
        "forget",
        "note",
        "recall",
        "remember",
        "tick",
    ]


def test_memory_off_or_absent_leaves_the_provider_tools_as_they_are() -> None:
    entries = provider(TICK_SPEC, NOTE_SPEC).list_tools()
    assert with_memory(entries, OFF) == entries
    assert with_memory(entries, None) == entries


def test_a_provider_tool_with_a_memory_tool_name_stops_the_start() -> None:
    clash = dataclasses.replace(NOTE_SPEC, name="recall")
    tools = provider(clash, TICK_SPEC)
    with pytest.raises(ValueError) as raised:
        run_tools(tools.list_tools(), MEMORY, (), 0, ())
    assert str(raised.value) == (
        "a tool is named recall, which memory's tools use: rename it or set"
        " memory.enabled to false"
    )
    names = [e.spec.name for e in run_tools(tools.list_tools(), OFF, (), 0, ())]
    assert names == ["recall", "tick"]
