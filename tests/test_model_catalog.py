"""The list of the providers' models, and the script that writes it."""

import json
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.app.config import load_config
from lamplighter.app.model_catalog import hosted_entry, model_catalog, models_as_listed
from lamplighter.app.model_settings import LABEL, PROVIDERS, read_models
from lamplighter.app.thinking_levels import hosted_levels
from scripts import model_catalog as script


def listed(**more: Any) -> dict[str, Any]:
    """Give one made-up model as the open list has it."""
    return {
        "id": "made-up-9",
        "name": "Made Up 9",
        "tool_call": True,
        "modalities": {"input": ["text", "image"], "output": ["text"]},
        "release_date": "2026-01-02",
        "limit": {"context": 200_000, "output": 32_000},
        "cost": {"input": 0.3, "output": 1.2, "cache_read": 0.03},
        **more,
    }


def row_of(*models: dict[str, Any]) -> Any:
    provider = {"name": "Made Up", "models": {m["id"]: m for m in models}}
    return script.provider_row("openai", provider)


def test_every_provider_with_an_adapter_has_its_models() -> None:
    catalog = model_catalog()
    # A ChatGPT plan says itself which models it may use.
    asked = [name for name in PROVIDERS if name != "chatgpt"]
    assert [provider.name for provider in catalog] == asked
    assert all(provider.models for provider in catalog)


def test_every_model_on_the_list_is_taken_by_the_settings() -> None:
    for provider in model_catalog():
        entries = [
            {**hosted_entry(provider.name, model, f"m-{at}"), LABEL: model.label}
            for at, model in enumerate(provider.models)
        ]
        read = read_models(entries)
        assert [entry.profile.images for entry in read] == [
            model.images for model in provider.models
        ]


def test_the_list_agrees_with_the_settings_this_product_ships_with() -> None:
    [shipped, *_] = load_config(Path("lamplighter.toml")).models
    [anthropic] = [p for p in model_catalog() if p.name == "anthropic"]
    model = anthropic.model(shipped.profile.model)
    assert model is not None
    assert (model.label, model.prices) == (shipped.label, shipped.prices)
    assert (model.window, model.max_output) == (
        shipped.profile.window,
        shipped.profile.max_output,
    )
    levels = hosted_levels("anthropic", shipped.profile.model)
    assert (levels.efforts, levels.usual) == (
        shipped.profile.efforts,
        shipped.profile.usual_effort,
    )


def test_a_model_on_the_list_comes_with_how_hard_it_can_think() -> None:
    [anthropic] = [p for p in model_catalog() if p.name == "anthropic"]
    model = anthropic.model("claude-opus-5-5")
    assert model is not None
    entry = hosted_entry("anthropic", model, "made-up")
    assert (entry["efforts"], entry["usual_effort"]) == (
        ["low", "medium", "high", "xhigh", "max"],
        "medium",
    )


def test_a_row_says_whether_the_model_takes_images() -> None:
    blind = listed(id="b", modalities={"input": ["text"], "output": ["text"]})
    rows = {row["id"]: row["images"] for row in row_of(listed(), blind)["models"]}
    assert rows == {"made-up-9": True, "b": False}


def test_prices_are_whole_micro_dollars() -> None:
    [model] = row_of(listed())["models"]
    assert model["prices"] == {
        "input_uncached": 300_000,
        "cache_read": 30_000,
        # No price of its own for what goes into the cache.
        "cache_write": 300_000,
        "output": 1_200_000,
        "cache_write_hour": None,
    }


def test_anthropics_price_for_an_hour_is_twice_the_inputs() -> None:
    provider = {"name": "Anthropic", "models": {"made-up-9": listed()}}
    [model] = script.provider_row("anthropic", provider)["models"]
    assert model["prices"]["cache_write_hour"] == 600_000


def test_a_price_there_is_none_of_is_left_out_of_the_settings() -> None:
    def prices(provider: str) -> object:
        [found] = [one for one in model_catalog() if one.name == provider]
        entry = hosted_entry(provider, found.models[0], "made_up")
        return entry["prices"]

    assert "cache_write_hour" not in cast(dict[str, int], prices("openai"))
    assert "cache_write_hour" in cast(dict[str, int], prices("anthropic"))


def test_a_cached_token_with_no_price_of_its_own_costs_what_any_does() -> None:
    [model] = row_of(listed(cost={"input": 0.3, "output": 1.2}))["models"]
    assert model["prices"]["cache_read"] == 300_000


@pytest.mark.parametrize(
    ("size", "output"), [(99_999, 9_000_000), (100_000, 1_200_000)]
)
def test_a_price_for_longer_prompts_counts_only_when_a_prompt_can_be_so_long(
    size: int, output: int
) -> None:
    longer = {"input": 3, "output": 9, "tier": {"type": "context", "size": size}}
    cost = {"input": 0.3, "output": 1.2, "tiers": [longer]}
    [model] = row_of(listed(cost=cost))["models"]
    assert model["prices"]["output"] == output


@pytest.mark.parametrize(
    "more",
    [
        {"tool_call": False},
        {"modalities": {"input": ["image"], "output": ["text"]}},
        {"modalities": {"input": ["text"], "output": ["text", "image"]}},
        {"status": "deprecated"},
        {"cost": {"input": 1}},
        {"limit": {"context": 80_000, "output": 0}},
        {"limit": {"context": 80_000, "output": 80_000}},
        {"limit": {"context": 32_767, "output": 4_000}},
        {"id": "made-up-9:free"},
        {"id": "~made-up"},
        {"id": "made-up-latest"},
        {"id": "made-up-9-healthcare"},
    ],
)
def test_a_model_no_chat_could_use_is_left_out(more: dict[str, Any]) -> None:
    assert row_of(listed(**more))["models"] == []


@pytest.mark.parametrize(
    ("window", "most"), [(32_768, 8_192), (60_000, 15_000), (64_000, 32_000)]
)
def test_a_small_window_keeps_most_of_itself_for_the_prompt(
    window: int, most: int
) -> None:
    limit = {"context": window, "output": 32_000}
    [model] = row_of(listed(limit=limit))["models"]
    assert (model["window"], model["max_output"]) == (window, most)


def test_a_model_named_with_its_date_is_left_out_beside_its_twin() -> None:
    dated = listed(id="made-up-9-20260102")
    assert [m["id"] for m in row_of(listed(), dated)["models"]] == ["made-up-9"]
    assert len(row_of(dated)["models"]) == 1


def test_the_newest_come_first() -> None:
    names = [("b", "2026-01-02"), ("c", "2026-03-04"), ("a", "2026-01-02")]
    models = [listed(id=n, name=n, release_date=day) for n, day in names]
    assert [m["id"] for m in row_of(*models)["models"]] == ["c", "a", "b"]


def test_the_text_written_is_the_rows_with_a_line_for_each_model() -> None:
    row = row_of(listed(), listed(id="made-up-10"))
    text = script.catalog_text([row, row])
    assert json.loads(text) == [row, row]
    assert sum("made-up-" in line for line in text.splitlines()) == 4


def test_only_a_model_just_as_the_list_has_it_counts_as_listed() -> None:
    [first, *_] = model_catalog()
    entry = hosted_entry(first.name, first.models[0], "mine")
    cheap = {**entry, "name": "cheap", "prices": {"output": 1}}
    record: Any = {"settings": {"models": [entry, cheap, {**entry, "adapter": "x"}]}}
    assert models_as_listed(record) == ["mine"]
