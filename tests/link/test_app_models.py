"""The models of other apps through the link: listed, and one put in use."""

import asyncio
import dataclasses
import tomllib
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from lamplighter.adapters import FakeModelServers
from lamplighter.app.app_models import AppModelsParts
from lamplighter.app.link import OwnParts, WireSources
from lamplighter.app.link.app_models import model_on_apps
from lamplighter.app.link.wire_app_models import wire_app_models
from lamplighter.app.link.wiring import WIRES
from lamplighter.ports import FoundModel, FoundServer
from lamplighter.ports.owner_records import (
    AppModel,
    ModelOnAppsParams,
    ModelOnAppsReturns,
)
from tests.link.test_models import file_routes, in_use_routes, listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    refused,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, with_local

DONE = {"at_pos": 0}
GEMMA = FoundModel(
    name="made-up:31b",
    label="Made Up 31B",
    size_bytes=20_000,
    window=262_144,
    tools=True,
    on_this_mac=True,
)
TALKER = dataclasses.replace(GEMMA, name="talker", label="Talker", tools=False)
OLLAMA = FoundServer("ollama", "http://127.0.0.1:11434", "ready", (GEMMA, TALKER))
CLOSED = FoundServer("lm_studio", "http://127.0.0.1:1234", "closed", ())


def link_on(
    folder: Path, text: str = GOOD, servers: tuple[FoundServer, ...] = (OLLAMA, CLOSED)
) -> tuple[VersionLink, FakeModelServers]:
    apps = FakeModelServers(servers)
    stores = version_stores(folder, text)
    parts = AppModelsParts(apps, 64 * 1024**3)
    link = version_link(folder, stores=stores, more=[parts])
    link.draft_put_in_use()
    return link, apps


def shown(link: VersionLink) -> ModelOnAppsReturns:
    found = asyncio.run(model_on_apps(link.context, ModelOnAppsParams()))
    assert isinstance(found, ModelOnAppsReturns), found
    return found


def assign(link: VersionLink, use: str = "main", **more: Any) -> object:
    fields = {"app": "ollama", "name": GEMMA.name, "rev": listed(link).rev, **more}
    return link.act("model.assign_from_app", use=use, **fields)


def file_models(link: VersionLink) -> list[dict[str, Any]]:
    return tomllib.loads(link.stores.settings.read_text())["models"]


# The list.


def test_each_app_is_listed_with_its_state_and_what_cannot_be_used(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    found = shown(link)
    assert found.rev == listed(link).rev
    ollama, lm_studio = found.apps
    assert (ollama.app, ollama.state) == ("ollama", "ready")
    assert ollama.models == (
        AppModel(name="made-up:31b", label="Made Up 31B", size_bytes=20_000),
        AppModel(name="talker", label="Talker", size_bytes=20_000, unfit="no_tools"),
    )
    assert (lm_studio.app, lm_studio.state, lm_studio.models) == (
        "lm_studio",
        "closed",
        (),
    )


def test_a_model_put_in_use_is_listed_with_its_name_in_the_settings(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    [gemma, talker] = shown(link).apps[0].models
    assert (gemma.model, talker.model) == ("made-up-31b", None)


def test_a_link_with_nothing_to_ask_the_apps_with_lists_none(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    assert shown(link).apps == ()
    refused(assign(link), "not_ready")


# Put in use.


def test_the_main_model_is_written_into_the_settings_and_the_routes(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    assert assign(link) == DONE
    frontier, added = file_models(link)
    assert frontier["name"] == "frontier"
    assert added == {
        "name": "made-up-31b",
        "label": "Made Up 31B",
        "adapter": "ollama",
        "model": "made-up:31b",
        "base_url": "http://127.0.0.1:11434",
        "window": 65_536,
        "max_output": 16_000,
        "tool_calls": True,
        "cache_hints": 0,
        "count_error_permille": 0,
        "concurrent_requests": 1,
    }
    found = listed(link)
    assert (found.main, found.backup) == ("made-up-31b", None)
    [_, model] = found.models
    assert (model.label, model.on_this_mac, model.priced) == (
        "Made Up 31B",
        True,
        False,
    )
    assert model.weights_hash is None and model.key_set is None


def test_a_backup_from_an_app_keeps_the_main_model(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assert assign(link, "backup") == DONE
    found = listed(link)
    assert (found.main, found.backup) == ("frontier", "made-up-31b")


@pytest.mark.parametrize("use", ["main", "backup"])
def test_private_chats_then_use_it_too(tmp_path: Path, use: str) -> None:
    link, _ = link_on(tmp_path, with_local())
    assert assign(link, use) == DONE
    assert file_routes(link)["private"] == ["made-up-31b"]
    assert in_use_routes(link)["private"] == ("made-up-31b",)


def test_the_same_again_changes_nothing(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    before = link.stores.settings.read_text()
    assert assign(link) == DONE
    assert link.stores.settings.read_text() == before


def test_an_app_that_moved_is_followed_under_the_same_name(tmp_path: Path) -> None:
    server = FoundServer("llama_cpp", "http://127.0.0.1:8080", "ready", (GEMMA,))
    link, apps = link_on(tmp_path, servers=(server,))
    assert assign(link, app="llama_cpp") == DONE
    narrow = dataclasses.replace(GEMMA, window=40_000)
    apps.there = (
        FoundServer("llama_cpp", "http://127.0.0.1:9931", "ready", (narrow,)),
    )
    assert assign(link, app="llama_cpp") == DONE
    [_, model] = file_models(link)
    assert (model["name"], model["window"]) == ("made-up-31b", 40_000)
    assert model["base_url"] == "http://127.0.0.1:9931"


def test_a_name_another_model_has_is_not_taken(tmp_path: Path) -> None:
    link, apps = link_on(tmp_path)
    named = dataclasses.replace(GEMMA, label="Frontier")
    apps.there = (dataclasses.replace(OLLAMA, models=(named,)),)
    assert assign(link) == DONE
    assert listed(link).main == "frontier-2"


def test_other_changes_of_the_draft_ask_before_they_go_in_use_with_it(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(text.replace("made-up-1", "made-up-9"))
    # The model you changed by hand is not on this Mac.
    asked(assign(link), "strong")
    assert len(file_models(link)) == 1


# What is refused.


@pytest.mark.parametrize(
    ("more", "reason"),
    [
        ({"name": "talker"}, "bad_request"),
        ({"name": "gone"}, "changed_since_shown"),
        ({"app": "lm_studio"}, "changed_since_shown"),
        ({"rev": "old"}, "changed_since_shown"),
    ],
)
def test_what_cannot_be_put_in_use_is_refused_and_writes_nothing(
    tmp_path: Path, more: dict[str, str], reason: str
) -> None:
    link, _ = link_on(tmp_path)
    before = link.stores.settings.read_text()
    refused(assign(link, **more), reason)
    assert link.stores.settings.read_text() == before


def test_the_main_model_is_not_its_own_backup(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    refused(assign(link, "backup"), "bad_request")
    assert listed(link).main == "made-up-31b"


def test_a_draft_that_does_not_load_is_refused(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    rev = listed(link).rev
    link.stores.settings.write_text("not toml")
    refused(assign(link, rev=rev), "changed_since_shown")


# The wire.


def test_only_the_service_asks_the_apps() -> None:
    parts = AppModelsParts(FakeModelServers([]), 1)
    built = OwnParts([parts])
    for service, given in ((SimpleNamespace(), parts), (None, None)):
        sources = SimpleNamespace(service=service, built=built)
        assert wire_app_models(cast(WireSources, sources)) is given
    assert wire_app_models in WIRES
