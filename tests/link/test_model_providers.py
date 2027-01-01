"""The providers' models through the link: listed with a key, and one put in use."""

import asyncio
import dataclasses
import random
import tomllib
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import ScriptedModel
from lamplighter.adapters.scripted_model import ScriptedReply
from lamplighter.app.account_models import AccountModels, HostedClients
from lamplighter.app.accounts import Account
from lamplighter.app.app_models import free_name
from lamplighter.app.link.model_providers import model_other_providers, model_providers
from lamplighter.app.link.wire_models import ModelsParts
from lamplighter.app.model_catalog import CatalogModel, model_catalog
from lamplighter.app.model_keys import KeyChecks, ModelKeys, held_keys
from lamplighter.app.other_providers import other_providers
from lamplighter.app.secret_change import NO_KEY
from lamplighter.ports import ModelProfile, OfferedModel, Secret, ToolCallPart
from lamplighter.ports.owner_records import (
    ModelOtherProvidersParams,
    ModelOtherProvidersReturns,
    ModelProvider,
    ModelProvidersParams,
    ModelProvidersReturns,
    ProviderModel,
)
from tests.account_kit import MadeUpAccount, no_checks, no_client
from tests.chatgpt.world import World, sign_in
from tests.link.test_models import file_routes, listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    done,
    refused,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, with_local

# A model the list has, and settings that name it already.
SHIPPED = model_catalog()[0].models[1].id
NAMED = GOOD.replace('model = "made-up-1"', f'model = "{SHIPPED}"')


def link_on(
    folder: Path, text: str = GOOD, *keys: str, accounts: AccountModels | None = None
) -> VersionLink:
    held = keys or ("anthropic", "openai")
    parts = ModelsParts(
        health=dict,
        down=lambda: {},
        has_key=lambda provider: provider in held,
        accounts=accounts,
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
    assert model.prices is not None
    assert openai.models[0] == ProviderModel(
        name=model.id,
        label=model.label,
        window=model.window,
        input_price=model.prices.input_uncached,
        cached_price=model.prices.cache_read,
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
    entry = file_models(link)[0]
    prices = entry["prices"]
    assert last.window == entry["window"]
    assert (last.input_price, last.cached_price, last.output_price) == (
        prices["input_uncached"],
        prices["cache_read"],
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
    assert model.prices is not None
    done(assign(link))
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
        "efforts": ["low", "medium", "high", "xhigh", "max"],
        "usual_effort": "medium",
        # OpenAI has no price for an hour, and the settings leave it out.
        "prices": {
            kind: price
            for kind, price in dataclasses.asdict(model.prices).items()
            if kind != "cache_write_hour"
        },
    }
    found = listed(link)
    assert (found.main, found.backup) == (added["name"], None)
    assert (found.models[1].label, found.models[1].priced) == (model.label, True)
    [used] = [m for m in shown(link)["openai"].models if m.model is not None]
    assert (used.name, used.model) == (model.id, added["name"])


def test_a_model_of_anthropic_is_told_where_to_cache(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    done(assign(link, "anthropic"))
    assert file_models(link)[1]["cache_hints"] == 4
    # A pause of more than five minutes keeps the cache only with this price.
    assert file_models(link)[1]["prices"]["cache_write_hour"] > 0


def test_a_backup_keeps_the_main_model(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    done(assign(link, use="backup"))
    found = listed(link)
    assert found.main == "frontier"
    assert found.backup == file_models(link)[1]["name"]


def test_a_model_the_settings_name_keeps_its_entry(tmp_path: Path) -> None:
    link = link_on(tmp_path, NAMED)
    before = file_models(link)[0]
    assign(link)
    done(assign(link, "anthropic", name=SHIPPED))
    assert listed(link).main == "frontier"
    assert file_models(link)[0] == before
    assert len(file_models(link)) == 2


def test_a_new_model_does_not_take_a_name_already_used(tmp_path: Path) -> None:
    taken = free_name(newest("openai").label, ())
    link = link_on(tmp_path, GOOD.replace('"frontier"', f'"{taken}"'))
    done(assign(link))
    assert [model["name"] for model in file_models(link)] == [taken, f"{taken}-2"]


def test_a_model_is_added_with_no_use_and_the_routes_stay(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    before = file_routes(link)
    name = done(assign(link, use=None))
    assert file_routes(link) == before
    assert name in [model.name for model in listed(link).models]
    # Once the settings name it, there is nothing to do.
    written = link.stores.settings.stat()
    assert done(assign(link, use=None)) == name
    assert link.stores.settings.stat() == written


def test_the_same_again_changes_nothing(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    assign(link)
    before = link.stores.settings.stat()
    done(assign(link))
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


# The accounts you added.


def account_link(folder: Path, at: Account, *turns: ScriptedReply) -> VersionLink:
    """Give a link with one account added, which offers one model."""
    keys = held_keys(Secret(at.name, "made-up-key"), addresses={at.name: at.address})
    offers = MadeUpAccount("made-up-key", [OfferedModel("made-up-9", 100_000)])
    left = list(turns)

    def client(profile: ModelProfile, keys: ModelKeys) -> ScriptedModel:
        return ScriptedModel(profile, [left.pop(0)], random.Random(7))

    checks = KeyChecks({}, lambda _: offers)
    accounts = AccountModels(keys, checks, HostedClients(client))
    return link_on(folder, GOOD, at.name, accounts=accounts)


OWN = Account(
    "at_models_example_com", "models.example.com", "https://models.example.com/v1"
)
DEEPSEEK = Account("deepseek", "DeepSeek", "https://api.deepseek.com")
CALLS = ScriptedReply(
    (ToolCallPart("call-1", "look_up_time", {"city": "x"}),), "tool_calls"
)


def test_every_other_provider_is_listed_with_where_it_is(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    found = asyncio.run(
        model_other_providers(link.context, ModelOtherProvidersParams())
    )
    assert isinstance(found, ModelOtherProvidersReturns)
    assert len(found.providers) == len(other_providers())
    [deepseek] = [one for one in found.providers if one.name == "deepseek"]
    assert (deepseek.label, deepseek.address) == (DEEPSEEK.label, DEEPSEEK.address)


def test_an_account_you_added_is_listed_last_with_its_models(tmp_path: Path) -> None:
    found = shown(account_link(tmp_path, DEEPSEEK))
    assert list(found)[-1] == "deepseek"
    deepseek = found["deepseek"]
    assert (deepseek.label, deepseek.key_set) == ("DeepSeek", True)
    # Nobody has said where its keys are made, so its own page is given.
    assert deepseek.key_page == other_providers()["deepseek"].page
    assert deepseek.credit_page is None
    assert len(deepseek.models) == len(other_providers()["deepseek"].models())
    own = shown(account_link(tmp_path / "own", OWN))[OWN.name]
    assert (own.label, own.key_page) == ("models.example.com", None)
    assert own.models == (
        ProviderModel(name="made-up-9", label="made-up-9", window=100_000),
    )


def test_an_account_added_without_a_key_says_so(tmp_path: Path) -> None:
    keys = held_keys(
        Secret(OWN.name, NO_KEY.decode()),
        Secret("deepseek", "made-up-key"),
        addresses={OWN.name: OWN.address, "deepseek": DEEPSEEK.address},
    )
    offers = MadeUpAccount(NO_KEY.decode(), [OfferedModel("made-up-9", 100_000)])
    checks = KeyChecks({}, lambda _: offers)
    accounts = AccountModels(keys, checks, HostedClients(no_client))
    link = link_on(tmp_path, GOOD, OWN.name, "deepseek", accounts=accounts)
    found = shown(link)
    assert (found[OWN.name].keyless, found["deepseek"].keyless) == (True, None)
    assert found["anthropic"].keyless is None


def test_your_plan_is_listed_with_its_usage_page_and_a_model_of_it_is_used(
    tmp_path: Path,
) -> None:
    world = World(tmp_path / "plan", sign_in(0))
    keys = held_keys(world.held.get())
    keys.plan = world.plan()
    accounts = AccountModels(keys, no_checks(), HostedClients(no_client))
    link = link_on(tmp_path, GOOD, "chatgpt", accounts=accounts)
    plan = shown(link)["chatgpt"]
    assert (plan.label, plan.key_set, plan.key_page) == ("ChatGPT", True, None)
    assert plan.credit_page == "https://chatgpt.com/settings/usage"
    assert plan.models[0] == ProviderModel(
        name="made-up-large", label="Made-up Large", window=32_768
    )
    # A plan has no price for a call, and its models are not tried first.
    done(assign(link, "chatgpt", name="made-up-large"))
    added = file_models(link)[1]
    assert (added["adapter"], "prices" in added) == ("chatgpt", False)


def test_an_account_whose_key_is_refused_stays_listed_and_offers_nothing(
    tmp_path: Path,
) -> None:
    keys = held_keys(addresses={"deepseek": DEEPSEEK.address})
    accounts = AccountModels(keys, no_checks(), HostedClients(no_client))
    link = link_on(tmp_path, GOOD, "anthropic", accounts=accounts)
    deepseek = shown(link)["deepseek"]
    assert (deepseek.key_set, deepseek.models) == (False, ())
    model = other_providers()["deepseek"].models()[0].id
    refused(assign(link, "deepseek", name=model), "no_key")


def test_a_model_of_a_provider_on_the_list_is_used_without_a_try(
    tmp_path: Path,
) -> None:
    link = account_link(tmp_path, DEEPSEEK)
    model = other_providers()["deepseek"].models()[0]
    done(assign(link, "deepseek", name=model.id))
    added = file_models(link)[1]
    assert (added["adapter"], added["api"]) == ("deepseek", "chat_completions")
    assert (added["model"], added["label"]) == (model.id, model.label)
    assert listed(link).main == added["name"]


def test_a_model_nobody_has_listed_is_tried_once_and_used(tmp_path: Path) -> None:
    link = account_link(tmp_path, OWN, CALLS)
    done(assign(link, OWN.name, name="made-up-9"))
    added = file_models(link)[1]
    assert (added["adapter"], added["window"]) == (OWN.name, 100_000)
    assert "prices" not in added
    # The settings have it now, so it is not tried again.
    done(assign(link, OWN.name, name="made-up-9"))
    [used] = shown(link)[OWN.name].models
    assert used.model == added["name"]


def test_a_model_that_fails_its_try_is_refused_and_nothing_changes(
    tmp_path: Path,
) -> None:
    link = account_link(tmp_path, OWN, ScriptedReply((), "end"))
    before = link.stores.settings.read_text()
    said = refused(assign(link, OWN.name, name="made-up-9"), "failed_try")
    assert link.stores.settings.read_text() == before
    assert said.message.text == "made-up-9 can't use tools."


def test_a_model_an_account_does_not_offer_is_not_tried(tmp_path: Path) -> None:
    link = account_link(tmp_path, OWN)
    refused(assign(link, OWN.name, name="made-up-7"), "changed_since_shown")
