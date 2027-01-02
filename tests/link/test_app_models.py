"""The models already on this Mac through the link: listed, and one put in use."""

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
from lamplighter.ports import EffortRange, FoundModel, FoundServer
from lamplighter.ports.owner_records import (
    AppModel,
    ModelOnAppsParams,
    ModelOnAppsReturns,
)
from tests.link.test_models import file_routes, in_use_routes, listed
from tests.link.version_kit import (
    VersionLink,
    asked,
    done,
    refused,
    version_link,
    version_stores,
)
from tests.settings_text import GOOD, LOCAL, with_local

STUDIO = Path("/studio")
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
    folder: Path,
    text: str = GOOD,
    servers: tuple[FoundServer, ...] = (OLLAMA, CLOSED),
    files: tuple[FoundModel, ...] = (),
) -> tuple[VersionLink, FakeModelServers]:
    apps = FakeModelServers(servers)
    stores = version_stores(folder, text)
    parts = AppModelsParts(apps, lambda: files, (STUDIO,), 64 * 1024**3)
    link = version_link(folder, stores=stores, more=[parts])
    link.draft_put_in_use()
    return link, apps


def shown(link: VersionLink) -> ModelOnAppsReturns:
    found = asyncio.run(model_on_apps(link.context, ModelOnAppsParams()))
    assert isinstance(found, ModelOnAppsReturns), found
    return found


def assign(link: VersionLink, use: str | None = "main", **more: Any) -> object:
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
        AppModel(
            name="made-up:31b",
            label="Made Up 31B",
            size_bytes=20_000,
            window=262_144,
            can_delete=False,
        ),
        AppModel(
            name="talker",
            label="Talker",
            size_bytes=20_000,
            window=262_144,
            unfit="no_tools",
            can_delete=False,
        ),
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


def test_a_model_in_the_settings_is_listed_by_the_name_they_give_it(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    settings = link.stores.settings
    text = settings.read_text()
    settings.write_text(text.replace('label = "Made Up 31B"', 'label = "My model"'))
    [gemma, talker] = shown(link).apps[0].models
    assert (gemma.label, talker.label) == ("My model", "Talker")


def test_a_model_of_an_app_says_which_app_runs_it(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    runs = {model.name: model.app for model in listed(link).models}
    assert runs == {"frontier": None, "made-up-31b": "ollama"}


def test_a_link_with_nothing_to_ask_the_apps_with_lists_none(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    assert shown(link).apps == ()
    refused(assign(link), "not_ready")


# Put in use.


def test_the_main_model_is_written_into_the_settings_and_the_routes(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    done(assign(link))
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
    done(assign(link, "backup"))
    found = listed(link)
    assert (found.main, found.backup) == ("frontier", "made-up-31b")


@pytest.mark.parametrize("use", ["main", "backup"])
def test_what_is_kept_here_then_uses_it_too(tmp_path: Path, use: str) -> None:
    link, _ = link_on(tmp_path, with_local())
    done(assign(link, use))
    assert file_routes(link)["kept_here"] == ["made-up-31b"]
    assert in_use_routes(link)["kept_here"] == ("made-up-31b",)


def test_a_model_is_added_with_no_use_and_the_routes_stay(tmp_path: Path) -> None:
    # A ladder of three, longer than the page shows, is not cut either.
    third = LOCAL.replace('name = "local"', 'name = "third"')
    third = third.replace('model = "local"', 'model = "third"').lstrip()
    longer = with_local().replace(
        'models = ["frontier"]', 'models = ["frontier", "local", "third"]'
    )
    text = longer.replace("[[routes]]", third + "\n[[routes]]", 1)
    link, _ = link_on(tmp_path, text)
    before = file_routes(link), in_use_routes(link)
    name = done(assign(link, None))
    assert name == "made-up-31b"
    assert (file_routes(link), in_use_routes(link)) == before
    assert name in [model.name for model in listed(link).models]
    assert done(assign(link, None)) == name


def test_the_same_again_changes_nothing(tmp_path: Path) -> None:
    link, _ = link_on(tmp_path)
    assign(link)
    before = link.stores.settings.stat()
    done(assign(link))
    # Not even the same words are written again.
    assert link.stores.settings.stat() == before


def test_an_app_that_moved_is_followed_under_the_same_name(tmp_path: Path) -> None:
    server = FoundServer("llama_cpp", "http://127.0.0.1:8080", "ready", (GEMMA,))
    link, apps = link_on(tmp_path, servers=(server,))
    done(assign(link, app="llama_cpp"))
    narrow = dataclasses.replace(GEMMA, window=40_000)
    apps.there = (
        FoundServer("llama_cpp", "http://127.0.0.1:9931", "ready", (narrow,)),
    )
    done(assign(link, app="llama_cpp"))
    [_, model] = file_models(link)
    assert (model["name"], model["window"]) == ("made-up-31b", 40_000)
    assert model["base_url"] == "http://127.0.0.1:9931"


def test_an_app_that_only_moved_is_followed_too(tmp_path: Path) -> None:
    server = FoundServer("llama_cpp", "http://127.0.0.1:8080", "ready", (GEMMA,))
    link, apps = link_on(tmp_path, servers=(server,))
    done(assign(link, app="llama_cpp"))
    # The config is the same one: only the settings file says where it is.
    apps.there = (dataclasses.replace(server, address="http://127.0.0.1:9931"),)
    done(assign(link, app="llama_cpp"))
    assert file_models(link)[1]["base_url"] == "http://127.0.0.1:9931"
    assert listed(link).main == "made-up-31b"


def test_a_downloaded_file_is_listed_and_put_in_use(tmp_path: Path) -> None:
    file = dataclasses.replace(GEMMA, name="/hub/Made-Up-31B-Q4_K_M.gguf")
    link, _ = link_on(tmp_path, servers=(), files=(file,))
    [app] = shown(link).apps
    assert (app.app, app.state) == ("lamplighter", "ready")
    done(assign(link, app="lamplighter", name=file.name))
    _, added = file_models(link)
    assert (added["app"], added["model"]) == ("lamplighter", "Made-Up-31B-Q4_K_M")
    assert added["model_file"] == file.name
    assert "base_url" not in added
    [model] = shown(link).apps[0].models
    assert (model.name, model.model) == (file.name, "made-up-31b")


def test_a_model_of_another_app_keeps_no_file_of_lm_studio_listed(
    tmp_path: Path,
) -> None:
    same = dataclasses.replace(GEMMA, name="same", label="Same")
    link, apps = link_on(
        tmp_path,
        servers=(dataclasses.replace(OLLAMA, models=(same,)),),
        files=(dataclasses.replace(GEMMA, name=f"{STUDIO}/same.gguf"),),
    )
    done(assign(link, name="same"))
    apps.there = (dataclasses.replace(CLOSED, state="ready", models=(GEMMA,)),)
    assert [app.app for app in shown(link).apps] == ["lm_studio"]


def test_one_name_in_two_apps_is_two_models(tmp_path: Path) -> None:
    servers = (
        dataclasses.replace(OLLAMA, models=(GEMMA,)),
        FoundServer("llama_cpp", "http://127.0.0.1:9931", "ready", (GEMMA,)),
    )
    link, _ = link_on(tmp_path, servers=servers)
    assign(link)
    ollama, llama_cpp = shown(link).apps
    assert ollama.models[0].model == "made-up-31b"
    assert llama_cpp.models[0].model is None


def test_a_name_another_model_has_is_not_taken(tmp_path: Path) -> None:
    link, apps = link_on(tmp_path)
    named = dataclasses.replace(GEMMA, label="Frontier")
    apps.there = (dataclasses.replace(OLLAMA, models=(named,)),)
    done(assign(link))
    assert listed(link).main == "frontier-2"


def test_other_changes_of_the_draft_ask_before_they_go_in_use_with_it(
    tmp_path: Path,
) -> None:
    link, _ = link_on(tmp_path)
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(text.replace("made-up-1", "made-up-9"))
    # The model you changed by hand is not on this Mac.
    asked(assign(link), "press")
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


def test_a_model_too_big_for_the_mac_is_listed_and_refused(tmp_path: Path) -> None:
    giant = dataclasses.replace(GEMMA, size_bytes=50 * 1024**3)
    link, _ = link_on(tmp_path, servers=(dataclasses.replace(OLLAMA, models=(giant,)),))
    assert shown(link).apps[0].models[0].unfit == "too_big"
    refused(assign(link), "bad_request")
    assert len(file_models(link)) == 1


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


# A model put in use before models had levels.

THINKS = dataclasses.replace(GEMMA, thinking=EffortRange(("none", "high"), "high"))


def link_with_one_added_earlier(folder: Path) -> tuple[VersionLink, FakeModelServers]:
    """Give a service started since, which no app has told anything yet."""
    link, apps = link_on(folder)
    done(assign(link))
    parts = AppModelsParts(apps, tuple, (STUDIO,), 64 * 1024**3)
    return version_link(folder, stores=link.stores, more=[parts]), apps


def words_of_it(link: VersionLink) -> tuple[str, ...]:
    (words,) = [m.thinking for m in listed(link).models if m.label == GEMMA.label]
    return words


def test_an_app_is_asked_what_a_model_added_earlier_can_do(tmp_path: Path) -> None:
    link, apps = link_with_one_added_earlier(tmp_path)
    apps.there = (dataclasses.replace(OLLAMA, state="closed", models=()),)
    before = listed(link)
    assert words_of_it(link) == ()
    # It is asked again once it is open, with nothing to add or put in use.
    apps.there = (dataclasses.replace(OLLAMA, models=(THINKS,)),)
    assert words_of_it(link) == ("quick", "normal")
    # What it says is no choice of yours, so a page's act is not refused for it.
    assert listed(link).rev == before.rev
    # Having answered, it is not asked at each read.
    apps.there = ()
    assert words_of_it(link) == ("quick", "normal")


def test_a_slow_app_does_not_hold_the_list_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    link, apps = link_with_one_added_earlier(tmp_path)

    async def never() -> tuple[FoundServer, ...]:
        await asyncio.Event().wait()
        return ()

    monkeypatch.setattr(apps, "look", never)
    monkeypatch.setattr("lamplighter.app.link.models._LEVELS_S", 0.01)
    assert words_of_it(link) == ()


# The wire.


def test_only_the_service_asks_the_apps() -> None:
    parts = AppModelsParts(FakeModelServers([]), tuple, (), 1)
    built = OwnParts([parts])
    for service, given in ((SimpleNamespace(), parts), (None, None)):
        sources = SimpleNamespace(service=service, built=built)
        assert wire_app_models(cast(WireSources, sources)) is given
    assert wire_app_models in WIRES
