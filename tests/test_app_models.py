"""How a model that another app offers becomes an entry of the settings."""

import dataclasses

import pytest

from lamplighter.app.app_models import (
    entry_fields,
    free_name,
    label_of,
    unfit,
    window_for,
)
from lamplighter.app.model_settings import read_model_behaviour
from lamplighter.ports import FoundModel, ServerKind

GIB = 1024**3
MODEL = FoundModel(
    name="made-up:30b",
    label="Made Up 30B",
    size_bytes=20 * GIB,
    window=262_144,
    tools=True,
    on_this_mac=True,
)


def test_a_model_here_with_tools_and_a_window_is_fit() -> None:
    assert unfit(MODEL) is None
    assert unfit(dataclasses.replace(MODEL, window=16_384, size_bytes=None)) is None


@pytest.mark.parametrize(
    ("model", "why"),
    [
        (dataclasses.replace(MODEL, on_this_mac=False), "not_on_this_mac"),
        (dataclasses.replace(MODEL, tools=False), "no_tools"),
        # An app that does not say is not taken at its silence.
        (dataclasses.replace(MODEL, tools=None), "no_tools"),
        (dataclasses.replace(MODEL, window=16_383), "small_window"),
        (dataclasses.replace(MODEL, window=None), "small_window"),
    ],
)
def test_a_model_that_cannot_be_used_says_why(model: FoundModel, why: str) -> None:
    assert unfit(model) == why


@pytest.mark.parametrize(
    ("kind", "most", "memory", "window"),
    [
        ("ollama", 262_144, 64 * GIB, 65_536),
        ("ollama", 262_144, 48 * GIB, 65_536),
        ("lm_studio", 262_144, 36 * GIB, 32_768),
        ("lm_studio", 20_000, 64 * GIB, 20_000),
        # It runs with the window it was started with, whatever the memory.
        ("llama_cpp", 131_072, 16 * GIB, 131_072),
    ],
)
def test_the_window_fits_the_model_and_the_mac(
    kind: ServerKind, most: int, memory: int, window: int
) -> None:
    assert window_for(kind, most, memory) == window


@pytest.mark.parametrize("kind", ["ollama", "lm_studio", "llama_cpp"])
@pytest.mark.parametrize("most", [16_384, 262_144])
def test_the_settings_take_the_entry_of_each_kind(kind: ServerKind, most: int) -> None:
    model = dataclasses.replace(MODEL, window=most)
    fields = entry_fields(kind, model, "made-up", 64 * GIB)
    [entry] = read_model_behaviour([fields])
    assert entry.yours is not None and entry.yours.kind == kind
    assert (entry.name, entry.profile.model) == ("made-up", "made-up:30b")
    assert entry.profile.tool_calls and entry.profile.stays_on_mac
    assert entry.profile.max_output == min(16_000, entry.profile.window // 4)


@pytest.mark.parametrize(
    ("label", "taken", "name"),
    [
        ("Gemma 4 31B", (), "gemma-4-31b"),
        ("gemma4:31b", ("other",), "gemma4-31b"),
        ("Gemma 4", ("gemma-4",), "gemma-4-2"),
        ("Gemma 4", ("gemma-4", "gemma-4-2"), "gemma-4-3"),
        ("模型", (), "model"),
        ("a" * 60, (), "a" * 40),
        ("a" * 60, ("a" * 40,), "a" * 38 + "-2"),
        ("a" * 39 + " b", (), "a" * 39),
    ],
)
def test_the_name_is_one_the_settings_take_and_nobody_has(
    label: str, taken: tuple[str, ...], name: str
) -> None:
    assert free_name(label, taken) == name


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Gemma 4", "Gemma 4"),
        (" a\nb ", "ab"),
        ("x" * 70, "x" * 60),
        ("", "Unnamed model"),
    ],
)
def test_the_label_is_one_the_settings_take(given: str, shown: str) -> None:
    assert label_of(dataclasses.replace(MODEL, label=given)) == shown
