"""Reads what a connected account is, from what you chose for your accounts."""

from dataclasses import dataclass

from lamplighter.app.account_rows import account_rows, accounts_by_id
from lamplighter.app.connector_file import FileLimits
from lamplighter.core import Deleted, Thing
from lamplighter.ports import Failure, ThingName


@dataclass(frozen=True)
class AccountReader:
    """Reads your accounts. One used only with a model on this Mac is kept here."""

    own_dir: str
    store_dir: str
    limits: FileLimits

    async def __call__(self, name: ThingName) -> Thing | Deleted | None | Failure:
        """Give the account, titled by what you call it."""
        rows = account_rows(self.own_dir, self.store_dir, self.limits)
        if isinstance(rows, str):
            return Failure("fatal", "none", rows, "accounts")
        row = next((row for row in rows if row.id == name.id), None)
        if row is None:
            return None
        kept_here = row.use == "private"
        if row.removed:
            return Deleted(name, kept_here=kept_here)
        account = accounts_by_id(rows, self.store_dir)[row.id]
        return Thing(name, account.name, kept_here, False, None)
