"""The run parts of each stored config a process runs, each built the first time."""

import asyncio
import dataclasses
from collections.abc import Callable, Mapping

from lamplighter.app.config import Config, Place
from lamplighter.app.config_record import config_from_record
from lamplighter.app.model_settings import ServerPlace
from lamplighter.ports import ConfigStore, Failure


def no_servers_read() -> Mapping[str, ServerPlace]:
    """Read no settings: every local model stays where the process found it."""
    return {}


class BuiltConfigs[Parts]:
    """Builds the parts of a stored config once, and keeps them for later runs.

    Callers can rely on this:

    - Each config id is built at most once, by `build`, from the record
      the store holds, turned into settings with this Mac's `place`, even
      when two runs ask for it at once. A config cannot change once
      stored, but your connectors, which every config's tools hold, can:
      `forget` drops every config's parts, and the next run on each
      builds them again.
    - Where the local models are is read again at each ask. A model you
      added since the process started is found, and once a server moved,
      every config is built anew on its new address.
    - A failure of the store, or one `build` gives, is given as it is,
      and nothing is kept, so a later run asks again.
    - `keep` puts in parts already built, such as those of the config the
      process started on, and they are given as they are.
    """

    def __init__(
        self,
        build: Callable[[Config], Parts | Failure],
        configs: ConfigStore,
        place: Place,
        servers_now: Callable[[], Mapping[str, ServerPlace]],
    ) -> None:
        """Build with `build` the configs that `configs` holds, for `place`.

        `servers_now` reads where your settings file says each local model
        is now. One it does not name stays where `place` says.
        """
        self._build = build
        self._configs = configs
        self._place = place
        self._servers_now = servers_now
        self._kept: dict[str, Parts] = {}
        # Reading a record waits on the drive, so a second ask for the same
        # new config could start before the first is kept.
        self._one_at_a_time = asyncio.Lock()

    def keep(self, config_id: str, parts: Parts) -> None:
        """Keep `parts` as those of the config stored as `config_id`."""
        self._kept[config_id] = parts

    def forget(self) -> None:
        """Drop the parts of every config, kept or put in, for later runs to build."""
        self._kept.clear()

    async def __call__(self, config_id: str) -> Parts | Failure:
        """Give the parts of the config stored as `config_id`."""
        async with self._one_at_a_time:
            return await self._kept_or_built(config_id)

    async def _kept_or_built(self, config_id: str) -> Parts | Failure:
        servers = {**self._place.servers, **self._servers_now()}
        if servers != self._place.servers:
            self._place = dataclasses.replace(self._place, servers=servers)
            self.forget()
        if config_id in self._kept:
            return self._kept[config_id]
        record = await self._configs.get(config_id)
        if isinstance(record, Failure):
            return record
        made = self._build(config_from_record(record, self._place))
        if isinstance(made, Failure):
            return made
        self._kept[config_id] = made
        return made
