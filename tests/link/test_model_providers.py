"""The providers' models through the link: listed with a key, and one put in use."""

import asyncio
import dataclasses
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.app.app_models import free_name
from lamplighter.app.link.model_providers import model_providers
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.model_catalog import CatalogModel, model_catalog
from lamplighter.ports.owner_records import (
    ModelProvider,
    ModelProvidersParams,
    ModelProvidersReturns,
    ProviderModel,
)
from tests.link.test_models import file_routes, listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    refused,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, with_local

DONE = {"at_pos": 0}
# A model the list has, and settings that name it already.
SHIPPED = model_catalog()[0].models[1].id
NAMED = GOOD.replace('model = "made-up-1"', f'model = "{SHIPPED}"')


def link_on(folder: Path, text: str = GOOD, *keys: str) -> VersionLink:
    held = keys or ("anthropic", "openai")
    parts = ModelsParts(
        health=dict, down=lambda: {}, has_key=lambda provider: provider in held
    )
    link = version_link(folder, stores=version_stores(folder, text), models=parts)
    link.draft_put_in_use()
    return link


def shown(link: VersionLink) -> dict[str, ModelProvider]:
    found = asyncio.run(model_providers(link.context, ModelProvidersParams()))
    assert isinstance(found, ModelProvidersReturns), found
    assert found.rev == listed(link).rev
    return {provider.name: provider for provider in found.providers}


def newest(provider: str) -> CatalogModel:
    [row] = [row for row in model_catalog() if row.name == provider]
    return row.models[0]


def assign(link: VersionLink, by: str = "openai", **more: Any) -> object:
    given = {"use": "main", "provider": by, "rev": listed(link).rev, **more}
    name = {} if "name" in given else {"name": newest(by).id}
    return link.act("model.assign_from_provider", **given, **name)


def file_models(link: VersionLink) -> list[dict[str, Any]]:
    return tomllib.loads(link.stores.settings.read_text())["models"]


# The list.


def test_the_models_are_those_of_the_providers_with_a_key(tmp_path: Path) -> None:
    found = shown(link_on(tmp_path))
    assert list(found) == [provider.name for provider in model_catalog()]
    openai, openrouter = found["openai"], found["openrouter"]
    assert (openai.label, openai.key_set) == ("OpenAI", True)
    model = newest("openai")
    assert openai.models[0] == ProviderModel(
        name=model.id,
        label=model.label,
        input_price=model.prices.input_uncached,
        output_price=model.prices.output,
    )
    assert (openrouter.key_set, openrouter.models) == (False, ())
    assert openrouter.key_page == "https://openrouter.ai/settings/keys"
    assert openrouter.credit_page == "https://openrouter.ai/settings/credits"


def test_a_model_you_wrote_in_is_listed_with_your_own_name_and_prices(
    tmp_path: Path,
) -> None:
    text = GOOD.replace(
        'name = "frontier"\n', 'name = "frontier"\nlabel = "My Own"\n', 1
    )
    link = link_on(tmp_path, text)
    last = shown(link)["anthropic"].models[-1]
    assert (last.name, last.label, last.model) == (
        "made-up-1",
        "My Own",
        "frontier",
    )
    prices = file_models(link)[0]["prices"]
    assert (last.input_price, last.output_price) == (
        prices["input_uncached"],
        prices["output"],
    )
    names = [model.name for model in shown(link)["openai"].models]
    assert "made-up-1" not in names


def test_a_model_in_the_settings_is_listed_once_with_its_name_there(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, NAMED)
    named = [m for m in shown(link)["anthropic"].models if m.model is not None]
    assert [(m.name, m.model) for m in named] == [(SHIPPED, "frontier")]


def test_a_model_you_wrote_in_is_not_offered_without_its_key(tmp_path: Path) -> None:
    link = link_on(tmp_path, GOOD, "openai")
    assert shown(link)["anthropic"].models == ()


# Put in use.


def test_a_new_main_model_is_written_into_the_settings_and_the_routes(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path)
    model = newest("openai")
    assert assign(link) == DONE
    _, added = file_models(link)
    assert added == {
        "name": added["name"],
        "label": model.label,
        "adapter": "openai",
        "model": model.id,
        "window": model.window,
        "max_output": model.max_output,
        "tool_calls": True,
        "cache_hints": 0,
        "count_error_permille": 50,
        "concurrent_requests": 4,
        "prices": dataclasses.asdict(model.prices),
    }
    found = listed(link)
    assert (found.main, found.backup) == (added["name"], None)
    assert (found.models[1].label, found.models[1].priced) == (model.label, True)
    [used] = [m for m in shown(link)["openai"].models if m.model is not None]
    assert (used.name, used.model) == (model.id, added["name"])


def test_a_model_of_anthropic_is_told_where_to_cache(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    assert assign(link, "anthropic") == DONE
    assert file_models(link)[1]["cache_hints"] == 4


def test_a_backup_keeps_the_main_model(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    assert assign(link, use="backup") == DONE
    found = listed(link)
    assert found.main == "frontier"
    assert found.backup == file_models(link)[1]["name"]


def test_a_model_the_settings_name_keeps_its_entry(tmp_path: Path) -> None:
    link = link_on(tmp_path, NAMED)
    before = file_models(link)[0]
    assign(link)
    assert assign(link, "anthropic", name=SHIPPED) == DONE
    assert listed(link).main == "frontier"
    assert file_models(link)[0] == before
    assert len(file_models(link)) == 2


def test_a_new_model_does_not_take_a_name_already_used(tmp_path: Path) -> None:
    taken = free_name(newest("openai").label, ())
    link = link_on(tmp_path, GOOD.replace('"frontier"', f'"{taken}"'))
    assert assign(link) == DONE
    assert [model["name"] for model in file_models(link)] == [taken, f"{taken}-2"]


def test_the_same_again_changes_nothing(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    assign(link)
    before = link.stores.settings.stat()
    assert assign(link) == DONE
    assert link.stores.settings.stat() == before


def test_leaving_this_mac_is_asked_about_with_the_name_you_know(
    tmp_path: Path,
) -> None:
    text = with_local().replace('models = ["frontier"]', 'models = ["local"]')
    link = link_on(tmp_path, text)
    _, lines = asked(assign(link), "strong")
    assert f"Chats and jobs start on {newest('openai').label}." in lines
    assert file_routes(link)["default"] == ["local"]


# Refused.


def test_a_provider_with_no_key_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    before = link.stores.settings.read_text()
    refused(assign(link, "openrouter"), "no_key")
    assert link.stores.settings.read_text() == before
    # One the settings name is refused too, once its key is gone.
    gone = link_on(tmp_path / "b", NAMED, "openai")
    refused(assign(gone, "anthropic", name=SHIPPED), "no_key")


@pytest.mark.parametrize(
    "given",
    [
        {"name": "made-up-model"},
        {"provider": "made-up", "name": "made-up-model"},
        {"rev": "made-up-rev"},
    ],
    ids=["model", "provider", "rev"],
)
def test_what_is_no_longer_there_is_refused(
    tmp_path: Path, given: dict[str, Any]
) -> None:
    link = link_on(tmp_path)
    before = link.stores.settings.read_text()
    refused(assign(link, **given), "changed_since_shown")
    assert link.stores.settings.read_text() == before


def test_a_backup_that_is_the_main_model_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    assign(link)
    refused(assign(link, use="backup"), "bad_request")


def test_a_paid_model_never_answers_private_chats(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    before = link.stores.settings.read_text()
    refused(assign(link, use="private"), "bad_request")
    assert link.stores.settings.read_text() == before
