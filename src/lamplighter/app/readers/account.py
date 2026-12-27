"""Reads what a connected account is, from the connectors folder."""

from dataclasses import dataclass

from lamplighter.app.connector_file import is_set_aside, server_names
from lamplighter.core import Deleted, Thing
from lamplighter.ports import Failure, ThingName


@dataclass(frozen=True)
class AccountReader:
    """Reads the accounts in your own folder. An account is never private."""

    own_dir: str

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the account, titled by its name. One you removed left its file aside."""
        if name.id in server_names(self.own_dir):
            return Thing(name, name.id, False, False, None)
        if is_set_aside(self.own_dir, name.id):
            return Deleted(name, private=False)
        return None
