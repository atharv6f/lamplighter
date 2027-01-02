"""How a model that another app offers becomes an entry of the settings."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters import FakeModelServers
from lamplighter.app.app_models import (
    AppModelsParts,
    entry_fields,
    found_here,
    free_name,
    label_of,
    unfit,
    window_for,
)
from lamplighter.app.model_settings import read_model_behaviour
from lamplighter.ports import (
    EffortRange,
    FoundModel,
    FoundServer,
    ServerKind,
    ServerState,
)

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
    assert unfit("ollama", MODEL, 64 * GIB) is None
    assert (
        unfit(
            "ollama",
            dataclasses.replace(MODEL, window=32_768, size_bytes=None),
            64 * GIB,
        )
        is None
    )


@pytest.mark.parametrize(
    ("model", "why"),
    [
        (dataclasses.replace(MODEL, on_this_mac=False), "not_on_this_mac"),
        (dataclasses.replace(MODEL, tools=False), "no_tools"),
        # An app that does not say is not taken at its silence.
        (dataclasses.replace(MODEL, tools=None), "no_tools"),
        (dataclasses.replace(MODEL, window=32_767), "small_window"),
        (dataclasses.replace(MODEL, window=None), "small_window"),
        (dataclasses.replace(MODEL, size_bytes=39 * GIB), "too_big"),
        # What stays on the disk is not held against it, and the rest is.
        (
            dataclasses.replace(MODEL, size_bytes=50 * GIB, table_bytes=11 * GIB),
            "too_big",
        ),
        (dataclasses.replace(MODEL, size_bytes=49 * GIB, table_bytes=11 * GIB), None),
    ],
)
def test_a_model_that_cannot_be_used_says_why(
    model: FoundModel, why: str | None
) -> None:
    assert unfit("ollama", model, 64 * GIB) == why


def test_a_model_may_take_six_tenths_of_the_memory() -> None:
    big = dataclasses.replace(MODEL, size_bytes=60)
    assert unfit("lamplighter", big, 100) is None
    assert unfit("lamplighter", big, 99) == "too_big"
    # A server that is up has the model in memory: it fits already.
    assert unfit("llama_cpp", big, 99) is None


@pytest.mark.parametrize(
    ("kind", "most", "memory", "window"),
    [
        ("ollama", 262_144, 64 * GIB, 65_536),
        ("ollama", 262_144, 48 * GIB, 65_536),
        ("lm_studio", 262_144, 36 * GIB, 32_768),
        ("lm_studio", 20_000, 64 * GIB, 20_000),
        ("lamplighter", 262_144, 64 * GIB, 65_536),
        # It runs with the window it was started with, whatever the memory.
        ("llama_cpp", 131_072, 16 * GIB, 131_072),
    ],
)
def test_the_window_fits_the_model_and_the_mac(
    kind: ServerKind, most: int, memory: int, window: int
) -> None:
    assert window_for(kind, most, memory) == window


@pytest.mark.parametrize("kind", ["ollama", "lm_studio", "llama_cpp"])
@pytest.mark.parametrize("most", [32_768, 262_144])
def test_the_settings_take_the_entry_of_each_kind(kind: ServerKind, most: int) -> None:
    model = dataclasses.replace(MODEL, window=most)
    fields = entry_fields(kind, model, "made-up", 64 * GIB)
    [entry] = read_model_behaviour([fields])
    assert entry.yours is not None and entry.yours.kind == kind
    assert (entry.name, entry.profile.model) == ("made-up", "made-up:30b")
    assert entry.profile.tool_calls and entry.profile.stays_on_mac
    assert entry.profile.max_output == min(16_000, entry.profile.window // 4)


def test_the_entry_says_how_hard_a_model_can_think_when_that_is_known() -> None:
    said = EffortRange(("low", "high"), "high")
    known = dataclasses.replace(MODEL, thinking=said)
    for model, efforts in ((known, said.efforts), (MODEL, ())):
        fields = entry_fields("ollama", model, "made-up", 64 * GIB)
        [entry] = read_model_behaviour([fields])
        assert entry.profile.efforts == efforts


@pytest.mark.parametrize(
    ("images", "sees"), [(True, True), (False, False), (None, False)]
)
def test_the_entry_says_that_a_model_sees_images(
    images: bool | None, sees: bool
) -> None:
    model = dataclasses.replace(MODEL, images=images)
    fields = entry_fields("ollama", model, "made-up", 64 * GIB)
    [entry] = read_model_behaviour([fields])
    assert entry.profile.images == sees


@pytest.mark.parametrize(
    ("path", "called"),
    [
        ("/made up/Made-Up_8B.Q4_K_M.gguf", "Made-Up_8B.Q4_K_M"),
        # llama.cpp reads a comma as the end of a name.
        ("/a/one, two.gguf", "one-two"),
        ("/a/" + "x" * 240 + ".gguf", "x" * 200),
    ],
)
def test_a_file_is_called_by_its_name(path: str, called: str) -> None:
    file = dataclasses.replace(MODEL, name=path)
    fields = entry_fields("lamplighter", file, "made-up", 64 * GIB)
    [entry] = read_model_behaviour([fields])
    assert entry.yours is not None and entry.yours.kind == "lamplighter"
    assert entry.profile.model == called


STUDIO = Path("/home/.lmstudio/models")


def look(state: ServerState, files: list[str], in_use: list[str]) -> list[str]:
    """Give the paths of the files listed beside LM Studio in this state."""
    there = FoundServer("lm_studio", "http://127.0.0.1:1234", state, ())
    parts = AppModelsParts(
        FakeModelServers([there]),
        lambda: tuple(dataclasses.replace(MODEL, name=name) for name in files),
        (STUDIO,),
        64 * GIB,
    )
    first, *more = asyncio.run(found_here(parts, in_use))
    assert first == there
    assert all((s.kind, s.state) == ("lamplighter", "ready") for s in more)
    assert all(server.models for server in more)
    return [model.name for server in more for model in server.models]


def test_the_files_stand_as_an_app_of_their_own() -> None:
    assert look("closed", ["/hub/a.gguf", "/hub/b.gguf"], []) == [
        "/hub/a.gguf",
        "/hub/b.gguf",
    ]
    assert look("closed", [], []) == []


def test_a_file_that_is_there_twice_is_given_once() -> None:
    assert look("closed", ["/hub/a.gguf", f"{STUDIO}/m/a.gguf"], []) == ["/hub/a.gguf"]


def test_lm_studio_s_files_are_not_listed_twice_while_it_is_open() -> None:
    files = ["/hub/a.gguf", f"{STUDIO}/m/b.gguf", f"{STUDIO}/m/c.gguf"]
    assert look("closed", files, []) == files
    assert look("ready", files, []) == files[:1]
    # The one you use stays, or the page would lose your main model.
    assert look("ready", files, ["c"]) == [files[0], files[2]]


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
