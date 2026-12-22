"""The model clients of one settings file, where a hosted one needs its key now."""

from collections.abc import Callable, Iterator, Mapping
from typing import override

from lamplighter.ports import ModelClient, Secret


class KeyedClients(Mapping[str, ModelClient]):
    """Every client by its model's name, holding a hosted one only while it has a key.

    A key you add is therefore used by the next run, and a key you take out
    stops the next run from choosing its models, both with no restart.

    A client is still given by name once its key is gone. A run that chose
    the model a moment ago is then refused by the provider, as with a key
    that no longer works, and nothing breaks.
    """

    def __init__(
        self,
        clients: Mapping[str, ModelClient],
        key_of: Mapping[str, Callable[[], Secret | None]],
    ) -> None:
        """Take every client, and what gives the key of each hosted one, by its name."""
        self._all = clients
        self._key_of = key_of

    @override
    def __getitem__(self, name: str) -> ModelClient:
        return self._all[name]

    @override
    def __contains__(self, name: object) -> bool:
        if not isinstance(name, str) or name not in self._all:
            return False
        key = self._key_of.get(name)
        return key is None or key() is not None

    @override
    def __iter__(self) -> Iterator[str]:
        return (name for name in self._all if name in self)

    @override
    def __len__(self) -> int:
        return sum(1 for _ in self)
