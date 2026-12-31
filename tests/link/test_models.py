"""Your models through the link: listed as they stand, and the choice put in use."""

import asyncio
import dataclasses
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from lamplighter.app.account_models import PLAN, HostedClients
from lamplighter.app.link import LinkContext, OwnParts, WireSources
from lamplighter.app.link.act_runner import Plan, Unchanged, Written
from lamplighter.app.link.models import (
    MARKS,
    model_choose,
    model_list,
    models_mark,
)
from lamplighter.app.link.wire_models import ModelsParts, wire_models
from lamplighter.app.model_downloads import DownloadParts, ModelDownloads, ModelHub
from lamplighter.app.model_keys import ModelKeys, held_keys
from lamplighter.app.model_settings import ServerPlace
from lamplighter.ports import Failure, Secret
from lamplighter.ports.owner_records import (
    ModelChooseParams,
    ModelListParams,
    ModelListReturns,
)
from tests.account_kit import no_checks, no_client
from tests.fake_clock import START, FakeClock
from tests.hub_kit import MadeUpHub, model_of
from tests.link.test_moved_up import moved
from tests.link.version_kit import (
    VersionLink,
    asked,
    models_running,
    refused,
    rows_of,
    version_link,
    version_stores,
)
from tests.run_history import History
from tests.settings_text import GOOD, LOCAL, labelled, with_local

DOWN_AT = START - timedelta(minutes=3)
# A second model on this Mac.
LARGE = (
    LOCAL.replace('name = "local"', 'name = "local-large"')
    .replace('model = "local"', 'model = "local-large"')
    .replace("9931", "9932")
)


def local_only() -> str:
    """Give settings whose only model is on this Mac, and the default route to it."""
    start, end = GOOD.index("[[models]]"), GOOD.index("[[routes]]")
    routes = GOOD[end:].replace('models = ["frontier"]', 'models = ["local"]', 1)
    return GOOD[:start] + LOCAL.lstrip() + "\n" + routes


def with_local_only_named(model: str) -> str:
    """Give GOOD with `model`'s table before the routes, named by none of them."""
    at = GOOD.index("[[routes]]")
    return GOOD[:at] + model.lstrip() + "\n" + GOOD[at:]


@dataclass
class Answers:
    """A model's server that answers with `answer`."""

    answer: Failure | None

    async def health(self) -> Failure | None:
        return self.answer


GONE = Failure(kind="unavailable", effect="none", message="Refused.", source="local")


def link_on(
    tmp_path: Path, text: str = GOOD, models: ModelsParts | None = None
) -> VersionLink:
    # A link whose draft, from `text`, is the config in use.
    stores = version_stores(tmp_path, text)
    link = version_link(tmp_path, stores=stores, models=models)
    link.draft_put_in_use()
    return link


def listed(link: VersionLink) -> ModelListReturns:
    found = asyncio.run(model_list(link.context, ModelListParams()))
    assert isinstance(found, ModelListReturns), found
    return found


def choose(
    link: VersionLink, choice: str, rev: str | None = None, **more: Any
) -> object:
    shown = listed(link).rev if rev is None else rev
    return link.act("model.choose", choice=choice, rev=shown, **more)


def file_routes(link: VersionLink) -> dict[str, list[str]]:
    held = tomllib.loads(link.stores.settings.read_text())
    return {route["id"]: route["models"] for route in held["routes"]}


def in_use_routes(link: VersionLink) -> dict[str, tuple[str, ...]]:
    return dict(listed(link).routes)


def service_parts(
    keys: ModelKeys,
    files: Mapping[str, Path] | None = None,
    hub: ModelHub | None = None,
) -> ModelsParts:
    """Give the models' parts as the running service wires them, holding `keys`.

    `files` are the files the settings give models now, by the models'
    names, and `hub` is what downloads models, if anything does.
    """
    places = {
        name: ServerPlace("", "", file=str(file))
        for name, file in (files or {}).items()
    }
    held = SimpleNamespace(
        held=SimpleNamespace(keys=keys),
        not_fetched=lambda: frozenset({"local"}),
        servers_now=lambda: places,
        coming=frozenset,
    )
    running = SimpleNamespace(parts=held, model_health=dict, models_down=dict)
    downloads = () if hub is None else (hub,)
    built = OwnParts([no_checks(), HostedClients(no_client), *downloads])
    sources = SimpleNamespace(service=running, built=built)
    return wire_models(cast(WireSources, sources))


# The list.


def test_a_model_is_listed_with_the_words_for_how_much_it_can_think(
    tmp_path: Path,
) -> None:
    levels = 'cache_hints = 4\nefforts = ["low", "high"]\nusual_effort = "low"'
    text = with_local().replace("cache_hints = 4", levels, 1)
    found = listed(link_on(tmp_path, text))
    words = {model.name: model.thinking for model in found.models}
    # Nothing is known of the one on this Mac, so it has no choice.
    assert words == {"frontier": ("normal", "deep"), "local": ()}


def test_a_model_added_before_there_were_levels_is_listed_with_them(
    tmp_path: Path,
) -> None:
    weights = (
        'weights_dir = "~/lamplighter-models/weights/Qwen4-35B-A3B-UD-Q4_K_M"\n'
        'weights_from = { repo = "made-up/Qwen4-35B-A3B-GGUF", revision = "'
        + "a" * 40
        + '", files = ["m.gguf"] }\ncount ='
    )
    text = with_local().replace("made-up-1", "claude-opus-5-5")
    link = link_on(tmp_path, text.replace("count =", weights, 1))
    found = listed(link)
    words = {model.name: model.thinking for model in found.models}
    # The one on this Mac is told by its weights, which only the settings name.
    assert words == {
        "frontier": ("quick", "normal", "deep", "max"),
        "local": ("quick", "normal", "deep"),
    }
    # A draft that does not load says nothing of where it is kept.
    (tmp_path / "settings" / "settings.toml").write_text("made up")
    words = {model.name: model.thinking for model in listed(link).models}
    assert words["local"] == () and len(words["frontier"]) == 4


def test_a_paid_model_is_listed_with_its_key_and_the_routes(tmp_path: Path) -> None:
    found = listed(link_on(tmp_path))
    (model,) = found.models
    assert (model.name, model.on_this_mac, model.priced) == ("frontier", False, True)
    assert model.key_set is True and model.up is None and model.weights_hash is None
    assert found.routes == {"default": ("frontier",)}
    assert found.choice == "paid_only"
    assert found.moved_up == 0


def test_a_model_on_this_mac_shows_whether_it_answers(tmp_path: Path) -> None:
    parts = ModelsParts(
        health=lambda: {"local": Answers(None)},
        down=lambda: {},
        has_key=lambda _: False,
    )
    found = listed(link_on(tmp_path, with_local(), parts))
    frontier, local = found.models
    assert (local.name, local.on_this_mac, local.priced) == ("local", True, False)
    assert local.up is True and local.down_since is None
    assert local.weights_hash == "0" * 64 and local.key_set is None
    assert frontier.key_set is False
    assert (frontier.images, local.images) == (True, False)
    assert (frontier.window, local.window) == (None, 65_536)
    # The private route always stays on this Mac, so only the other counts.
    assert found.routes == {"private": ("local",), "default": ("frontier",)}
    assert found.choice == "paid_only"


def test_the_service_says_which_providers_it_holds_a_key_for(tmp_path: Path) -> None:
    keys = held_keys(Secret("openai", "made-up-key-0003"))
    parts = service_parts(keys)
    names = [name for name, _ in keys.items()]
    assert [name for name in names if parts.has_key(name)] == ["openai"]
    assert parts.accounts is not None and parts.accounts.accounts() == [PLAN]
    assert parts.not_fetched() == {"local"}


def test_the_service_says_which_models_have_lost_their_file(tmp_path: Path) -> None:
    site = MadeUpHub({})
    parts = DownloadParts(site.client, FakeClock(), tmp_path, lambda _: 0)
    downloads = ModelDownloads(parts)
    coming = model_of("made-up/coming", {"coming.gguf": b"made up"}, "coming.gguf")
    assert downloads.begin(coming) is None
    here = tmp_path / "here.gguf"
    here.write_bytes(b"made up")
    files = {
        "deleted": tmp_path / "deleted.gguf",
        "here": here,
        "coming": tmp_path / "made-up/coming/coming.gguf",
    }
    keys = held_keys(Secret("openai", "made-up-key-0003"))
    service = service_parts(keys, files, ModelHub(site.client, downloads, 0))
    assert service.without_file() == {"deleted"}


def test_the_service_lists_a_model_on_this_mac_beside_a_paid_one(
    tmp_path: Path,
) -> None:
    keys = held_keys(Secret("anthropic", "made-up-key-0003"))
    # No provider's key is held under the name of the local model's adapter.
    assert "openai_chat" not in dict(keys.items())
    link = link_on(tmp_path, with_local(), service_parts(keys))
    frontier, local = listed(link).models
    assert (frontier.name, frontier.key_set) == ("frontier", True)
    assert (local.name, local.key_set) == ("local", None)


def test_a_model_on_this_mac_that_is_down_says_since_when(tmp_path: Path) -> None:
    parts = ModelsParts(
        health=lambda: {"local": Answers(GONE)},
        down=lambda: {"local": DOWN_AT},
        has_key=lambda _: True,
    )
    (_, local) = listed(link_on(tmp_path, with_local(), parts)).models
    assert local.up is False
    assert local.down_since == "2026-11-26T07:32:12.345Z"


def test_the_model_work_starts_on_now_is_the_first_that_can_answer(
    tmp_path: Path,
) -> None:
    # Work tries both models on this Mac. It started here, so it never moves on
    # to the paid one by itself.
    checks: dict[str, Answers] = {}
    coming: set[str] = set()
    parts = ModelsParts(
        health=lambda: checks,
        down=dict,
        has_key=lambda _: True,
        coming=lambda: frozenset(coming),
    )
    text = with_local(with_local_only_named(LARGE)).replace(
        'models = ["frontier"]', 'models = ["local-large", "local", "frontier"]'
    )
    link = link_on(tmp_path, text, parts)

    def now(large: Failure | None, local: Failure | None) -> tuple[str | None, ...]:
        checks.update({"local-large": Answers(large), "local": Answers(local)})
        found = listed(link)
        assert (found.main, found.private) == ("local-large", "local-large")
        return found.answers_now, found.private_now

    assert now(None, None) == ("local-large", "local-large")
    assert now(GONE, None) == ("local", "local")
    assert now(GONE, GONE) == (None, None)
    # A model on its way passes its check, and answers nothing yet.
    coming.add("local")
    assert now(GONE, None) == (None, None)


def test_a_paid_main_model_with_no_key_gives_way_to_its_backup(tmp_path: Path) -> None:
    keys = {"anthropic"}
    parts = ModelsParts(
        health=lambda: {"local": Answers(None)},
        down=dict,
        has_key=lambda provider: provider in keys,
    )
    text = with_local().replace(
        'models = ["frontier"]', 'models = ["frontier", "local"]'
    )
    link = link_on(tmp_path, text, parts)
    assert listed(link).answers_now == "frontier"
    keys.clear()
    assert listed(link).answers_now == "local"


def test_what_is_kept_here_with_no_route_of_its_own_starts_on_this_mac(
    tmp_path: Path,
) -> None:
    at = GOOD.index("[[routes]]")
    text = GOOD[:at] + LOCAL.lstrip() + "\n" + GOOD[at:]
    text = text.replace('models = ["frontier"]', 'models = ["frontier", "local"]')
    parts = ModelsParts(
        health=lambda: {"local": Answers(None)}, down=dict, has_key=lambda _: True
    )
    found = listed(link_on(tmp_path, text, parts))
    assert (found.answers_now, found.private_now) == ("frontier", "local")


def test_a_model_never_downloaded_is_not_here_and_a_paid_one_has_no_answer(
    tmp_path: Path,
) -> None:
    absent = [frozenset({"local"})]
    parts = ModelsParts(
        health=dict,
        down=lambda: {},
        has_key=lambda _: True,
        not_fetched=lambda: absent[0],
    )
    link = link_on(tmp_path, with_local(), parts)
    before = listed(link)
    assert [model.here for model in before.models] == [None, False]
    assert before.models[1].up is None
    absent[0] = frozenset()
    after = listed(link)
    assert [model.here for model in after.models] == [None, True]
    # The page is read live, so its mark stays.
    assert after.rev == before.rev


def test_a_model_whose_file_was_deleted_is_not_here(tmp_path: Path) -> None:
    gone = [frozenset[str]()]
    parts = ModelsParts(
        health=dict,
        down=lambda: {},
        has_key=lambda _: True,
        without_file=lambda: gone[0],
    )
    link = link_on(tmp_path, with_local(), parts)
    assert [model.here for model in listed(link).models] == [None, True]
    gone[0] = frozenset({"local"})
    assert [model.here for model in listed(link).models] == [None, False]


def test_the_first_model_on_a_new_mac_takes_no_yes(tmp_path: Path) -> None:
    parts = ModelsParts(
        health=dict,
        down=lambda: {},
        has_key=lambda _: True,
        not_fetched=lambda: frozenset({"local"}),
    )
    link = link_on(tmp_path, with_local(), parts)
    choose(link, "this_mac_only")
    assert choose(link, "paid_only") == {"at_pos": 0}
    assert in_use_routes(link)["default"] == ("frontier",)


def test_each_model_shows_the_label_your_settings_file_gives_it(
    tmp_path: Path,
) -> None:
    text = labelled(with_local(), "local", "Made-up Local")
    # The local model's label stays beside its live reading.
    parts = ModelsParts(
        health=lambda: {"local": Answers(None)}, down=lambda: {}, has_key=lambda _: True
    )
    frontier, local = listed(link_on(tmp_path, text, parts)).models
    assert (frontier.name, frontier.label) == ("frontier", None)
    assert (local.name, local.label, local.up) == ("local", "Made-up Local", True)


def test_a_label_written_later_shows_at_once_and_moves_the_mark(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, with_local())
    before = listed(link)
    rows = len(rows_of(link.stores))
    settings = link.stores.settings
    settings.write_text(labelled(settings.read_text(), "local", "Made-up Local"))
    after = listed(link)
    # A label changes nothing a run does, so no new config is put in use.
    assert [model.label for model in after.models] == [None, "Made-up Local"]
    assert after.rev != before.rev
    assert len(rows_of(link.stores)) == rows


def test_a_draft_that_does_not_load_shows_no_labels(tmp_path: Path) -> None:
    link = link_on(tmp_path, labelled(GOOD, "frontier", "Made-up Paid Model"))
    link.stores.settings.write_text("not = [settings")
    (frontier,) = listed(link).models
    assert frontier.label is None


def test_nothing_in_use_lists_no_models(tmp_path: Path) -> None:
    found = listed(version_link(tmp_path))
    assert found.models == () and found.routes == {} and found.choice is None


def test_runs_that_moved_up_in_the_last_week_are_counted(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    recent = History("sess-recent")
    moved(recent, "run-1")
    moved(recent, "run-2")
    old = History("sess-old")
    moved(old, "run-3")
    # A week and a moment before the link's clock.
    week_ago = "2026-11-19T07:35:12.344Z"
    old_events = [dataclasses.replace(e, at=week_ago) for e in old.events]
    link.saved([*recent.events, *old_events])
    assert listed(link).moved_up == 2


def test_the_mark_leaves_out_what_the_service_reads_live(tmp_path: Path) -> None:
    up = link_on(tmp_path / "up", with_local())
    down = link_on(
        tmp_path / "down",
        with_local(),
        ModelsParts(
            health=lambda: {"local": Answers(GONE)},
            down=lambda: {"local": DOWN_AT},
            has_key=lambda _: False,
        ),
    )
    assert listed(up).rev == listed(down).rev


def test_the_mark_of_the_collection_is_the_page_s(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    mark = asyncio.run(_marked(link.context))
    assert mark == listed(link).rev
    # With no version's stores wired, the page is empty.
    bare = dataclasses.replace(link.context, own=OwnParts([]))
    assert asyncio.run(_marked(bare)) == models_mark((), ())


# The choice.


def test_keeping_more_on_this_mac_is_done_at_once(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    assert choose(link, "this_mac_first") == {"at_pos": 0}
    assert file_routes(link) == {"private": ["local"], "default": ["local", "frontier"]}
    assert in_use_routes(link)["default"] == ("local", "frontier")
    assert listed(link).choice == "this_mac_first"
    assert choose(link, "this_mac_only") == {"at_pos": 0}
    assert listed(link).choice == "this_mac_only"


def test_sending_more_off_this_mac_needs_a_strong_yes(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    choose(link, "this_mac_only")
    shown = listed(link).rev
    confirm, lines = asked(choose(link, "paid_only", shown), "strong")
    assert lines[0] == "Chats and jobs use the paid model."
    assert file_routes(link)["default"] == ["local"]
    assert choose(link, "paid_only", shown, confirm=confirm) == {"at_pos": 0}
    assert in_use_routes(link) == {"private": ("local",), "default": ("frontier",)}


def test_the_choice_in_use_already_changes_nothing(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    link.edit("\n# A note of yours, not in use.\n")
    before = link.stores.settings.read_text()
    count = len(rows_of(link.stores))
    params = ModelChooseParams(choice="paid_only", rev="any", request_id="req-same")
    found = asyncio.run(model_choose(link.context, params, "Made-up Mac app"))
    assert isinstance(found, Unchanged), found
    assert choose(link, "paid_only", "any") == {"at_pos": 0}
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == count


def test_a_choice_on_this_mac_with_no_model_there_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path)
    for choice in ("this_mac_only", "this_mac_first"):
        refused(choose(link, choice), "no_local_model")


def test_a_paid_choice_with_no_paid_model_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, local_only())
    found = refused(choose(link, "this_mac_first"), "no_key")
    assert "no paid model" in found.message.text


def test_a_paid_choice_is_refused_until_there_is_a_key(tmp_path: Path) -> None:
    keys: list[str] = []
    parts = ModelsParts(health=dict, down=lambda: {}, has_key=keys.__contains__)
    link = link_on(tmp_path, with_local(), parts)
    choose(link, "this_mac_only")
    for choice in ("this_mac_first", "paid_only"):
        found = refused(choose(link, choice), "no_key")
        assert "Add one first" in found.message.text
    assert listed(link).models[0].key_set is False
    # Another provider's key is no key for this model.
    keys.append("openai")
    assert listed(link).models[0].key_set is False
    refused(choose(link, "paid_only"), "no_key")
    # Added while the service runs, the key counts at once.
    keys.append("anthropic")
    assert listed(link).models[0].key_set is True
    asked(choose(link, "paid_only"), "strong")


def test_with_two_paid_models_the_key_of_one_is_enough(tmp_path: Path) -> None:
    keys = ["openai"]
    parts = ModelsParts(health=dict, down=lambda: {}, has_key=keys.__contains__)
    second = GOOD[: GOOD.index("[[routes]]")].replace('"frontier"', '"second"')
    second = second.replace('"anthropic"', '"openai"').replace(
        "cache_hints = 4", "cache_hints = 0"
    )
    text = with_local()
    at = text.index("[[models]]")
    link = link_on(tmp_path, text[:at] + second.lstrip() + text[at:], parts)
    choose(link, "this_mac_only")
    asked(choose(link, "paid_only"), "strong")
    keys.clear()
    refused(choose(link, "paid_only"), "no_key")


def test_a_choice_the_settings_would_refuse_changes_nothing(tmp_path: Path) -> None:
    # A model on this Mac that takes no tool calls, in no route yet.
    at = GOOD.index("[[routes]]")
    no_tools = LOCAL.replace("tool_calls = true", "tool_calls = false")
    link = link_on(tmp_path, GOOD[:at] + no_tools.lstrip() + "\n" + GOOD[at:])
    before = link.stores.settings.read_text()
    found = refused(choose(link, "this_mac_first"), "bad_request")
    # Only the reason: the app shows it to someone who has picked a model.
    assert found.message.text == (
        "routes 'default' names 'local', which takes no tool calls, and the"
        " tools are always on."
    )
    assert link.stores.settings.read_text() == before


def test_with_no_model_on_this_mac_no_key_is_asked_about(tmp_path: Path) -> None:
    link = link_on(tmp_path, GOOD, models_running(has_key=False))
    refused(choose(link, "this_mac_first"), "no_local_model")


def test_a_choice_writes_every_model_of_its_kind_into_the_ladder(
    tmp_path: Path,
) -> None:
    # No route names the second model on this Mac yet.
    link = link_on(tmp_path, with_local(with_local_only_named(LARGE)))
    choose(link, "this_mac_first")
    # In the settings' order: the second model was written first.
    assert file_routes(link)["default"] == ["local-large", "local", "frontier"]
    assert choose(link, "this_mac_first") == {"at_pos": 0}


def test_a_choice_from_a_page_since_changed_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    shown = listed(link).rev
    choose(link, "this_mac_first")
    refused(choose(link, "this_mac_only", shown), "changed_since_shown")


def test_a_draft_that_does_not_load_is_refused(tmp_path: Path) -> None:
    link = link_on(tmp_path, with_local())
    link.edit("\n[run]\nmax_steps = 3\n")
    found = refused(choose(link, "this_mac_first"), "changed_since_shown")
    assert "does not load" in found.message.text


def test_a_hand_edit_of_the_routes_before_the_write_writes_nothing(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, with_local())
    params = ModelChooseParams(
        choice="this_mac_first", rev=listed(link).rev, request_id="req-edit"
    )
    plan = asyncio.run(model_choose(link.context, params, "Made-up Mac app"))
    assert isinstance(plan, Plan) and isinstance(plan.way, Written), plan
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace('models = ["frontier"]', 'models = ["frontier", "local"]')
    )
    before = link.stores.settings.read_text()
    found = asyncio.run(_written(plan.way))
    message = refused(found, "changed_since_shown").message.text
    assert "routes in the settings file changed" in message
    assert link.stores.settings.read_text() == before
    assert len(rows_of(link.stores)) == 1


def test_a_repeat_after_a_kill_between_the_file_and_the_override_asks_again(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, with_local())
    shown = listed(link).rev
    # The file as the act writes it, with nothing put in use: a kill
    # after the write.
    text = link.stores.settings.read_text()
    link.stores.settings.write_text(
        text.replace('models = ["frontier"]', 'models = ["local", "frontier"]')
    )
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    confirm, lines = asked(choose(after_kill, "this_mac_first", shown), "press")
    assert "Your draft goes in use whole, with:" in lines
    found = choose(after_kill, "this_mac_first", shown, confirm=confirm)
    assert found == {"at_pos": 0}
    assert in_use_routes(link)["default"] == ("local", "frontier")


def test_a_repeat_after_a_kill_past_the_override_gets_the_answer(
    tmp_path: Path,
) -> None:
    link = link_on(tmp_path, with_local())
    shown = listed(link).rev
    assert choose(link, "this_mac_first", shown) == {"at_pos": 0}
    count = len(rows_of(link.stores))
    after_kill = version_link(tmp_path, "acts-after-kill.db", link.stores)
    assert choose(after_kill, "this_mac_first", shown) == {"at_pos": 0}
    assert len(rows_of(link.stores)) == count


async def _marked(context: LinkContext) -> object:
    return await MARKS["models"](context)


async def _written(way: Written) -> object:
    return await way.write()
