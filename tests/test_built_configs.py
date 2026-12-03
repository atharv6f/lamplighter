"""The run parts of each stored config, built once each, even when asked at once."""

import asyncio
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app.built_configs import BuiltConfigs
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.ports import Failure, JsonObject
from tests.service_kit import place_of, refused_config, service_config
from tests.test_service_run_config import variant_of


class SlowStore(InMemoryConfigStore):
    """A store whose reads wait on the drive, as the file store's do."""

    async def get(self, config_id: str) -> JsonObject | Failure:
        await asyncio.sleep(0.01)
        return await super().get(config_id)


def test_two_asks_at_once_for_a_new_config_build_it_once(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    store = SlowStore(refused_config)
    built: list[str | None] = []

    def build(made: Config) -> str:
        built.append(made.stored_as)
        return f"parts of {made.stored_as}"

    configs = BuiltConfigs(build, store, place_of(config))

    async def scene() -> list[str | Failure]:
        stored = await store.put(config_record(variant_of(config)))
        assert isinstance(stored, str), stored
        return list(await asyncio.gather(configs(stored), configs(stored)))

    first, second = asyncio.run(scene())
    assert first == second and isinstance(first, str)
    assert len(built) == 1


def test_a_config_the_store_lacks_is_its_failure_and_nothing_is_built(
    tmp_path: Path,
) -> None:
    config = service_config(tmp_path)
    configs = BuiltConfigs(
        lambda made: "parts", InMemoryConfigStore(refused_config), place_of(config)
    )
    assert isinstance(asyncio.run(configs("e" * 64)), Failure)
