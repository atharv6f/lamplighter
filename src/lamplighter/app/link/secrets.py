"""The capability `secrets`: which secrets are set, a check of one, and a scan.

A secret's value never crosses the link. You put one in the Keychain with
`lamplighter secrets put <name>`, and then the app says so with
`secret.took`, so the service reads it again and uses it with no restart.
"""

import asyncio
import hashlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.app.accounts import account_of, is_account_name, read_accounts
from lamplighter.app.link.act_runner import (
    ActHandler,
    ActRow,
    Plan,
    Prepared,
    Started,
    Written,
)
from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.long_work import Progress
from lamplighter.app.link.wire_secrets import SecretsParts
from lamplighter.app.model_settings import PROVIDERS
from lamplighter.app.secret_change import SECRET_FORMS, SECRET_NAMES
from lamplighter.app.secrets import scan_places
from lamplighter.core.link import marked
from lamplighter.ports import Failure, Secret, SecretStore, canonical_json, utc_text
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    ScanResult,
    SecretListParams,
    SecretListReturns,
    SecretScanParams,
    SecretTookParams,
    SecretTookReturns,
)
from lamplighter.ports.owner_records import Secret as SecretRecord
from lamplighter.ports.owner_wire import to_wire

_log = logging.getLogger(__name__)
# The name is not shown back: a value pasted where the name goes would be.
_NOT_A_NAME = f"The name is not one of the secrets: {', '.join(SECRET_NAMES)}."


@dataclass(frozen=True, slots=True)
class Taken:
    """What the Keychain gave for one secret, and what a check said of it.

    `works` is None when nothing could tell. `address` is where the account
    is, for the key of one you added.
    """

    read: Secret | Failure
    works: bool | None = None
    address: str | None = None


async def secret_list(
    context: LinkContext, params: SecretListParams
) -> SecretListReturns | Failure:
    """Give each secret by name, whether it is set, and what its last check found.

    A link with no secrets' parts, the reader's, lists none: it holds no
    secret, and it is never told of a change.
    """
    del params
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    listed = _listed(context)
    return SecretListReturns(secrets=listed, rev=_secrets_mark(listed), at_pos=at_pos)


async def _read_again(
    context: LinkContext, params: SecretTookParams, client: str
) -> ActHandler | Refusal:
    # The Keychain is a program that may wait on you, and a provider may be
    # slow, so both are asked before the lock, and what they gave is taken
    # up under the lock.
    del client
    if params.name not in SECRET_NAMES and not is_account_name(params.name):
        return refusal("bad_request", _NOT_A_NAME)
    parts = context.own.get(SecretsParts)
    taken = await _read_and_checked(parts, params.name)

    async def take_up(
        context: LinkContext, params: SecretTookParams, client: str
    ) -> Plan:
        del client

        async def write() -> SecretTookReturns:
            at = utc_text(context.clock.now())
            now = take_secret(parts, params.name, taken, at)
            return SecretTookReturns(secret=now, at_pos=0)

        # The end state is what the Keychain holds, so a repeat after a
        # kill reads it again and takes it up again.
        return Plan(way=Written(write), state="")

    return take_up


async def _read_and_checked(parts: SecretsParts, name: str) -> Taken:
    """Read the Keychain's value and say whether it is good.

    A check may take seconds, and you may put another value meanwhile. So
    the Keychain is read again after it, and a new value is checked too:
    else a slow check of the old one would end with the old one in use.
    """
    read, address = await asyncio.to_thread(_from_keychain, parts.keychain, name)
    while not isinstance(read, Failure):
        works = await _works(parts, read, address)
        again, there = await asyncio.to_thread(_from_keychain, parts.keychain, name)
        same = not isinstance(again, Failure) and again.reveal() == read.reveal()
        if same and there == address:
            return Taken(read, works, address)
        read, address = again, there
    return Taken(read)


def _from_keychain(
    keychain: SecretStore, name: str
) -> tuple[Secret | Failure, str | None]:
    """Read a secret, and where its account is when it is the key of one."""
    if not is_account_name(name):
        return keychain.get(name), None
    address = read_accounts(keychain).get(name)
    if address is None:
        # Its key has nowhere to go, so it is no account.
        why = f"No account named {name} was added."
        return Failure("needs_user", "none", why, "SecretStore/accounts"), None
    return keychain.get(name), address


async def _works(
    parts: SecretsParts, secret: Secret, address: str | None
) -> bool | None:
    """Say whether a secret is good, or None when nothing here can tell.

    A model provider is asked whether it takes its key. It is None too
    when the provider could not be reached. Any other secret has its form
    checked, where the product knows one.
    """
    if address is None:
        check = parts.checks.by_provider.get(secret.name)
    else:
        check = parts.checks.at_account(account_of(secret.name, address))
    if check is None:
        form = SECRET_FORMS.get(secret.name)
        return None if form is None else form(secret)
    refused = await check.check(secret)
    if refused is None:
        return True
    _log.info("The secret %s was checked: %s", secret.name, refused.message)
    return False if refused.kind == "needs_user" else None


def take_secret(parts: SecretsParts, name: str, taken: Taken, at: str) -> SecretRecord:
    """Use what the Keychain gave for `name` from now on; give the secret as it stands.

    A value is told to the scrubber before it is held, so no store can
    save what a tool repeats of it unscrubbed. A failure to read it, a
    missing secret above all, holds none: you said you took it out, and
    the Keychain does not tell a missing secret from a locked one. A
    value the scrubber knew stays known, so an old one is still scrubbed.

    A key its provider refused is not held either: a run then goes to a
    model that can answer, and not to one that refuses it. An account you
    took out is no longer listed.
    """
    read, works = taken.read, taken.works
    is_key = name in PROVIDERS or is_account_name(name)
    holder = parts.keys[name] if is_key else parts.held.get(name)
    # Where a key goes is set before the key, so no call has one without the other.
    if taken.address is None:
        parts.keys.addresses.pop(name, None)
    else:
        parts.keys.addresses[name] = taken.address
    if isinstance(read, Failure):
        _log.info("The secret %s is not set: %s", name, read.message)
        if holder is not None:
            holder.put(None)
        now = SecretRecord(name=name, set=False, checked_at=at)
    else:
        parts.redaction.add(read)
        if holder is not None:
            holder.put(None if is_key and works is False else read)
        now = SecretRecord(name=name, set=True, works=works, checked_at=at)
    if now.set or name in SECRET_NAMES:
        parts.found[name] = now
    else:
        parts.found.pop(name, None)
    return now


async def secret_scan(
    context: LinkContext, params: SecretScanParams, client: str
) -> Plan:
    """Start a scan of every store for a form of a secret the service knows.

    The scan reads the store's file on a connection of its own that only
    reads, so it never holds up a run. Its places name where a form is,
    never the form.
    """
    del params, client
    parts = context.own.get(SecretsParts)

    async def scan(progress: Progress) -> JsonValue | Refusal:
        del progress
        found = await asyncio.to_thread(
            scan_places, parts.redaction.has_hit, parts.folder
        )
        if isinstance(found, str):
            return refusal("service_fault", found)
        return to_wire(scan_result(found))

    return Plan(way=Started(scan), state="")


def scan_result(found: Mapping[str, list[str]]) -> ScanResult:
    """Give what a scan found as a record: each place a line of its own."""
    lines = tuple(
        marked(f"{store}: {place}", "harness")
        for store, places in found.items()
        for place in places
    )
    return ScanResult(looked_in=tuple(found), hits=len(lines), lines=lines)


def _listed(context: LinkContext) -> tuple[SecretRecord, ...]:
    parts = context.own.find(SecretsParts)
    return () if parts is None else tuple(parts.found.values())


def _secrets_mark(listed: tuple[SecretRecord, ...]) -> str:
    # Each secret whole, so a check moves the mark as a put or a remove does.
    wire = [to_wire(secret) for secret in listed]
    return hashlib.sha256(canonical_json(wire).encode("utf-8")).hexdigest()


async def _secrets_rev(context: LinkContext) -> str:
    return _secrets_mark(_listed(context))


READS: Mapping[str, ReadHandler] = {"secret.list": secret_list}

ACTS: Mapping[str, ActRow] = {
    "secret.took": ActRow(handler=Prepared(_read_again)),
    "secret.scan": ActRow(handler=secret_scan),
}

MARKS: Mapping[CollectionName, MarkOf] = {"secrets": _secrets_rev}
