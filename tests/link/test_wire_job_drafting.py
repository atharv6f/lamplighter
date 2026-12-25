"""A draft's config is read as your settings are now, not as the service started."""

import asyncio
import dataclasses
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Never, cast

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.config import Config, load_config, read_place
from lamplighter.app.config_record import config_record, refused_config
from lamplighter.app.link.checks_parts import CheckRunning
from lamplighter.app.link.job_drafting import JobDrafting
from lamplighter.app.link.own_parts import OwnParts, WireSources
from lamplighter.app.link.wire_job_drafting import wire_job_drafting
from lamplighter.app.model_settings import ServerPlace
from lamplighter.ports import Failure, ToolProvider
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock
from tests.loop_kit import note_tools
from tests.rollout_kit import override
from tests.settings_text import with_local


def drafting_with(
    tmp_path: Path,
    servers: Mapping[str, ServerPlace],
    in_use: ToolProvider | None | Failure = None,
) -> JobDrafting:
    """Give the drafting of a service started before the config in use had its model.

    `servers` is where the settings file says each local model is now, and
    `in_use` the tools of the config in use.
    """

    async def tools_in_use() -> ToolProvider | None | Failure:
        return in_use

    settings = settings_file(tmp_path, with_local())
    started = dataclasses.replace(read_place(settings), servers={})
    configs = InMemoryConfigStore(refused_config)
    rollout = InMemoryRolloutLedger()
    stored = asyncio.run(configs.put(config_record(load_config(settings))))
    assert isinstance(stored, str), stored
    assert asyncio.run(rollout.append(override(stored, None))) is None
    parts = SimpleNamespace(
        rollout=rollout,
        configs=configs,
        place=started,
        servers_now=lambda: servers,
        models=None,
        ids=CountingIds("draft"),
    )
    service = SimpleNamespace(
        parts=parts,
        settings=None,
        caps=None,
        tools_in_use=tools_in_use,
        opened=SimpleNamespace(acts=SimpleNamespace(save=_unused)),
    )
    running = CheckRunning(_unused, tmp_path)
    sources = SimpleNamespace(
        service=service, built=OwnParts([running]), code_revision="made-up"
    )
    drafting = wire_job_drafting(cast(WireSources, sources))
    assert drafting is not None
    return drafting


async def config_of(drafting: JobDrafting) -> Config | Failure:
    """Give the config a draft started now would use."""
    return await drafting.config()


def _unused(*args: object) -> Never:
    raise AssertionError(f"a test drafted: {args}")


def test_a_draft_uses_a_local_model_added_since_the_service_started(
    tmp_path: Path,
) -> None:
    place = ServerPlace(base_url="http://127.0.0.1:9940", server_dir="")
    config = asyncio.run(config_of(drafting_with(tmp_path, {"local": place})))
    assert isinstance(config, Config), config
    (local,) = [model for model in config.models if model.name == "local"]
    assert local.base_url == "http://127.0.0.1:9940"


def test_a_config_whose_model_is_nowhere_is_a_failure_and_no_crash(
    tmp_path: Path,
) -> None:
    config = asyncio.run(config_of(drafting_with(tmp_path, {})))
    assert isinstance(config, Failure), config
    assert config.kind == "invalid_input"
    assert "local" in config.message


HERE = {"local": ServerPlace(base_url="http://127.0.0.1:9940", server_dir="")}


def tools_of(drafting: JobDrafting) -> list[str] | Failure:
    """Give the names of the tools a draft started now would be told of."""

    async def asked() -> list[str] | Failure:
        config = await drafting.config()
        assert isinstance(config, Config), config
        found = await drafting.tools(config)
        if isinstance(found, Failure):
            return found
        return [entry.spec.name for entry in found]

    return asyncio.run(asked())


def test_a_draft_knows_every_tool_a_run_on_the_config_in_use_lists(
    tmp_path: Path,
) -> None:
    found = tools_of(drafting_with(tmp_path, HERE, note_tools(FakeClock())))
    assert not isinstance(found, Failure), found
    # A sub-run is started by a tool of the harness, which no provider lists.
    assert {"note", "tick", "explore"} <= set(found)


def test_a_config_taken_out_of_use_or_a_store_s_failure_ends_the_draft(
    tmp_path: Path,
) -> None:
    gone = tools_of(drafting_with(tmp_path / "a", HERE, None))
    assert isinstance(gone, Failure)
    assert "it was taken out of use" in gone.message
    down = Failure(kind="unavailable", effect="none", message="Down.", source="store")
    assert tools_of(drafting_with(tmp_path / "b", HERE, down)) == down
