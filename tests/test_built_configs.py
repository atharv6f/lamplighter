"""The run parts of each stored config, built once each, even when asked at once."""

import asyncio
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryConfigStore
from lamplighter.app.built_configs import BuiltConfigs, no_servers_read
from lamplighter.app.config import Config
from lamplighter.app.config_record import config_record
from lamplighter.app.model_settings import ServerPlace
from lamplighter.ports import Failure, JsonObject
from tests.service_kit import place_of, refused_config, service_config
from tests.test_service_run_config import variant_of, with_a_model_of_ollama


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

    configs = BuiltConfigs(build, store, place_of(config), no_servers_read)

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
        lambda made: "parts",
        InMemoryConfigStore(refused_config),
        place_of(config),
        no_servers_read,
    )
    assert isinstance(asyncio.run(configs("e" * 64)), Failure)


def test_forgotten_parts_are_built_again_at_the_next_ask(tmp_path: Path) -> None:
    # As after your connectors were built again: the next run builds anew.
    config = service_config(tmp_path)
    store = InMemoryConfigStore(refused_config)
    built: list[str | None] = []

    def build(made: Config) -> str:
        built.append(made.stored_as)
        return f"parts {len(built)}"

    configs = BuiltConfigs(build, store, place_of(config), no_servers_read)

    async def scene() -> list[str | Failure]:
        stored = await store.put(config_record(variant_of(config)))
        assert isinstance(stored, str), stored
        configs.keep("f" * 64, "parts put in")
        first = await configs(stored)
        kept = await configs(stored)
        configs.forget()
        return [first, kept, await configs(stored), await configs("f" * 64)]

    first, kept, again, put_in = asyncio.run(scene())
    assert (first, kept, again) == ("parts 1", "parts 1", "parts 2")
    # Parts put in are dropped too: the store is asked for that config.
    assert isinstance(put_in, Failure)


HERE = ServerPlace(base_url="http://127.0.0.1:11434", server_dir="")
MOVED = ServerPlace(base_url="http://127.0.0.1:11500", server_dir="")


def test_a_model_added_after_the_start_is_found_and_followed(tmp_path: Path) -> None:
    config = service_config(tmp_path)
    store = InMemoryConfigStore(refused_config)
    there: dict[str, ServerPlace] = {}
    addresses: list[str | None] = []

    def build(made: Config) -> str:
        addresses.append(made.models[-1].base_url)
        return f"parts {len(addresses)}"

    configs = BuiltConfigs(build, store, place_of(config), lambda: there)

    async def scene() -> None:
        stored = await store.put(
            config_record(with_a_model_of_ollama(variant_of(config)))
        )
        assert isinstance(stored, str), stored
        there["added"] = HERE
        assert await configs(stored) == "parts 1"
        assert await configs(stored) == "parts 1"
        there["added"] = MOVED
        assert await configs(stored) == "parts 2"
        # A file that does not read right now moves nothing.
        there.clear()
        assert await configs(stored) == "parts 2"

    asyncio.run(scene())
    assert addresses == [HERE.base_url, MOVED.base_url]
