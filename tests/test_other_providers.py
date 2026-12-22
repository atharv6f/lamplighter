"""The list of providers you can find by name, and the script that writes it."""

import json
from typing import Any

import pytest

from lamplighter.app.accounts import Account, account_at
from lamplighter.app.model_catalog import CatalogModel, hosted_entry
from lamplighter.app.model_settings import LABEL, PROVIDERS, read_models
from lamplighter.app.other_providers import other_providers
from lamplighter.core import Prices
from lamplighter.ports import NAME_PATTERN
from scripts import other_providers as script
from tests.test_model_catalog import listed


def provider(**more: Any) -> dict[str, Any]:
    """Give one made-up provider as the open list has it."""
    return {
        "name": "Made Up",
        "npm": "@ai-sdk/openai-compatible",
        "api": "https://api.example.com/v1/",
        "doc": "https://example.com/docs",
        "models": {"made-up-9": listed()},
        **more,
    }


def rows_of(**providers: dict[str, Any]) -> list[Any]:
    return list(script.provider_rows(providers))


def test_every_provider_on_the_list_can_be_added() -> None:
    providers = other_providers()
    # The ones people know best, under the names they know.
    known = {"DeepSeek", "Mistral", "Groq", "xAI", "Together AI", "Moonshot AI"}
    labels = {one.label for one in providers.values()}
    assert known - {"xAI"} <= labels
    assert len(providers) > 250
    for name, one in providers.items():
        assert NAME_PATTERN.fullmatch(name) and name not in PROVIDERS
        assert not name.startswith("at_")
        assert one.address.startswith("https://") and one.page.startswith("https://")
        assert isinstance(account_at(one.address), Account)


def test_every_model_on_the_list_is_taken_by_the_settings() -> None:
    for name, one in other_providers().items():
        models = one.models()
        entries = [
            {**hosted_entry(name, model, f"m-{at}"), LABEL: model.label[:60]}
            for at, model in enumerate(models)
        ]
        assert models and len(read_models(entries)) == len(entries)


def test_a_row_has_the_address_and_the_models_in_short() -> None:
    [row] = rows_of(made_up=provider())
    assert row == {
        "name": "made_up",
        "label": "Made Up",
        "address": "https://api.example.com/v1",
        "page": "https://example.com/docs",
        "models": [
            [
                "made-up-9",
                "Made Up 9",
                200_000,
                32_000,
                True,
                300_000,
                30_000,
                300_000,
                1_200_000,
            ]
        ],
    }


def test_a_short_model_is_read_back_whole() -> None:
    [first, *_] = other_providers()["deepseek"].models()
    assert isinstance(first, CatalogModel) and isinstance(first.prices, Prices)
    assert isinstance(first.images, bool)


@pytest.mark.parametrize(
    "more",
    [
        {"api": "https://${HOST}/v1"},
        {"api": "http://127.0.0.1:1234/v1"},
        {"npm": "@ai-sdk/anthropic"},
        {"models": {}},
        {"models": {"a": listed(tool_call=False)}},
    ],
    ids=["not one address", "this Mac", "another format", "no models", "no tools"],
)
def test_a_provider_no_account_would_work_at_is_left_out(more: dict[str, Any]) -> None:
    assert rows_of(made_up=provider(**more)) == []


def test_the_providers_with_a_place_of_their_own_are_left_out() -> None:
    assert rows_of(openai=provider(), google=provider()) == []


def test_a_provider_with_a_library_of_its_own_gets_its_address_here() -> None:
    [row] = rows_of(groq=provider(npm="@ai-sdk/groq", api=None))
    assert row["address"] == "https://api.groq.com/openai/v1"


def test_a_model_with_no_price_is_kept_without_one() -> None:
    model = listed()
    del model["cost"]
    [row] = rows_of(made_up=provider(models={"made-up-9": model}))
    assert row["models"] == [["made-up-9", "Made Up 9", 200_000, 32_000, True]]


@pytest.mark.parametrize(
    ("window", "output", "most"),
    [(200_000, 200_000, 100_000), (200_000, 0, 100_000), (40_000, 30_000, 10_000)],
)
def test_the_most_output_leaves_room_for_a_prompt(
    window: int, output: int, most: int
) -> None:
    model = listed(limit={"context": window, "output": output})
    [row] = rows_of(made_up=provider(models={"made-up-9": model}))
    assert row["models"][0][2:4] == [window, most]


def test_the_newest_models_come_first_and_providers_by_their_label() -> None:
    models = {
        "old": listed(id="old", release_date="2026-01-01"),
        "new": listed(id="new", release_date="2026-02-01"),
    }
    rows = rows_of(b=provider(name="beta", models=models), a=provider(name="Gamma"))
    assert [row["label"] for row in rows] == ["beta", "Gamma"]
    assert [model[0] for model in rows[0]["models"]] == ["new", "old"]


@pytest.mark.parametrize(
    ("name", "key"),
    [("fireworks-ai", "fireworks_ai"), ("302ai", "p302ai"), ("a.b--C", "a_b_c")],
)
def test_a_name_is_one_the_keychain_takes(name: str, key: str) -> None:
    assert script.key_name(name) == key


def test_the_text_has_a_line_for_each_provider() -> None:
    rows = rows_of(a=provider(), b=provider())
    text = script.list_text(rows)
    assert json.loads(text) == rows and len(text.splitlines()) == 4
