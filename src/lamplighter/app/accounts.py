"""The model accounts you added beside those with a place of their own.

Each one's key is under its own name in the Keychain, as any provider's is.
One more item there says where each account is, so an address stands beside
the keys that go to it, and no change to the settings file can send a key
somewhere else. The settings name an account and never its address.
"""

import hashlib
import ipaddress
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast
from urllib.parse import SplitResult, urlsplit

from lamplighter.app.other_providers import other_providers
from lamplighter.ports import Failure, Secret, SecretStore, is_missing

_log = logging.getLogger(__name__)
# The Keychain item that says where each account is.
ACCOUNTS_NAME = "model_accounts"
# What the name of an account added by its address starts with. No provider's
# own name does.
_BY_ADDRESS = "at_"
_BY_ADDRESS_NAME = re.compile(r"at_[a-z0-9_]{1,61}")
_LONGEST_HOST_NAME = 48
_LONGEST_ADDRESS = 300
# The item reads `name=address|name=address`. The Keychain's program takes a
# value as one word, so it is not JSON, and an address may hold none of what
# that program or this form reads as something else.
_IS_AT = "="
_NEXT = "|"
_PLAIN = re.compile(r"[!#-&(-\[\]-{}~]+")
# What people copy from a provider's page with the address before it.
_AFTER_ADDRESS = ("/chat/completions", "/models")


@dataclass(frozen=True, slots=True)
class Account:
    """One account: its name in the settings and the Keychain, and where it is.

    `label` is the name a person knows it by: the provider's, or the host's
    for one added by its address.
    """

    name: str
    label: str
    address: str


def is_account_name(name: str) -> bool:
    """Say whether this could be the name of an account you add."""
    return name in other_providers() or _BY_ADDRESS_NAME.fullmatch(name) is not None


def is_by_address(name: str) -> bool:
    """Say whether an account of this name was added by its address."""
    return name.startswith(_BY_ADDRESS)


def account_of(name: str, address: str) -> Account:
    """Give the account of this name at this address."""
    known = other_providers().get(name)
    label = urlsplit(address).netloc if known is None else known.label
    return Account(name, label, address)


def account_at(typed: str) -> Account | str:
    """Give the account at an address you typed, or what is wrong with it.

    The address of a provider on the list gives that provider.
    """
    try:
        parts = urlsplit(typed.strip())
        port = parts.port
    except ValueError:
        return "That is not a web address."
    wrong = _wrong(parts)
    if wrong is not None:
        return wrong
    host = cast(str, parts.hostname)
    host = f"[{host}]" if ":" in host else host
    path = parts.path.rstrip("/")
    for ending in _AFTER_ADDRESS:
        path = path.removesuffix(ending)
    place = host if port is None else f"{host}:{port}"
    # Nearly every one of these is under /v1, and a person leaves it out.
    address = f"{parts.scheme}://{place}{path or '/v1'}"
    if len(address) > _LONGEST_ADDRESS or not _PLAIN.fullmatch(address):
        return "That is not a web address."
    for known in other_providers().values():
        if known.address in (address, f"{parts.scheme}://{place}{path}"):
            return Account(known.name, known.label, known.address)
    return Account(_name_at(place), place, address)


def _name_at(place: str) -> str:
    """Give the name of the account at a host and port, one for each such place."""
    # A `-` becomes two, so `a-b.com` and `a.b.com` do not share a key.
    plain = re.sub(r"[^a-z0-9_]", "_", place.replace("-", "__"))
    if len(plain) > _LONGEST_HOST_NAME:
        digest = hashlib.sha256(place.encode()).hexdigest()
        plain = f"{plain[: _LONGEST_HOST_NAME - 9]}_{digest[:8]}"
    return _BY_ADDRESS + plain


def _wrong(parts: SplitResult) -> str | None:
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "The address must start with https://."
    if parts.username or parts.password or parts.query or parts.fragment:
        return "The address must have no sign-in and nothing after a ? or a #."
    if parts.scheme == "http" and not _is_near(parts.hostname):
        return "The address must start with https://, or your key could be read."
    return None


def _is_near(host: str) -> bool:
    """Say whether a host is this Mac or on your own network."""
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def read_accounts(secrets: SecretStore) -> dict[str, str]:
    """Give the address of each account you added, by its name.

    A Keychain with no such item has none. One that cannot be read gives none
    either, and the log says why.
    """
    found = _kept(secrets)
    if isinstance(found, Failure):
        _log.warning("The accounts could not be read: %s", found.message)
        return {}
    return found


def save_account(account: Account, secrets: SecretStore) -> Failure | None:
    """Write where the account is, before its key is saved."""
    kept = _kept(secrets)
    if isinstance(kept, Failure):
        # What is there is not known, so writing would drop the others.
        return kept
    return _save({**kept, account.name: account.address}, secrets)


def forget_account(name: str, secrets: SecretStore) -> Failure | None:
    """Take out where the account is, after its key is gone."""
    kept = _kept(secrets)
    if isinstance(kept, Failure):
        return kept
    if name not in kept:
        return None
    return _save({at: kept[at] for at in kept if at != name}, secrets)


def _kept(secrets: SecretStore) -> dict[str, str] | Failure:
    found = secrets.get(ACCOUNTS_NAME)
    if isinstance(found, Failure):
        return {} if is_missing(found) else found
    pairs = [each.partition(_IS_AT) for each in found.reveal().split(_NEXT)]
    return {name: address for name, _, address in pairs if is_account_name(name)}


def _save(accounts: Mapping[str, str], secrets: SecretStore) -> Failure | None:
    if not accounts:
        return secrets.remove(ACCOUNTS_NAME)
    text = _NEXT.join(f"{name}{_IS_AT}{address}" for name, address in accounts.items())
    return secrets.put(ACCOUNTS_NAME, Secret(ACCOUNTS_NAME, text))
